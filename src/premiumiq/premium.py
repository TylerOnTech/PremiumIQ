"""Independent Python reference implementation of the premium recognition model.

This module is deliberately separate from the dbt SQL. It is used to

* compute cancellation and reinstatement premiums inside the synthetic policy
  administration system,
* produce the independent EARNED_PREMIUM accounting control totals, and
* validate selected SQL outputs in the test suite.

Conventions (see docs/financial_methodology.md):

* Coverage intervals are ``[start, end)``: start inclusive, end exclusive.
* Each premium-bearing transaction (new business, renewal, endorsement and the
  reversal of an endorsement) is a *layer* earned daily pro-rata from its
  effective date to the term expiration date.
* A layer's cumulative earned amount at date ``d`` is
  ``round_half_away(amount_cents * elapsed_days / total_days)``. Monthly earned
  premium is the difference of two cumulative values, so a fully elapsed layer
  always earns exactly its premium and no per-day rounding drift accumulates.
* A cancellation effective ``c`` removes, from every layer that started before
  ``c``, the allocation for ``[c, layer_end)``. A reinstatement effective ``r``
  restores the allocation for ``[r, layer_end)``. Days in ``[c, r)`` are a coverage
  gap and earn nothing.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from premiumiq.money import round_half_away

LAYER_TYPES = {"NEW_BUSINESS", "RENEWAL", "ENDORSEMENT", "REVERSAL"}


def month_start(d: date) -> date:
    return d.replace(day=1)


def next_month(d: date) -> date:
    return date(d.year + (d.month // 12), d.month % 12 + 1, 1)


def add_months(d: date, months: int) -> date:
    """Calendar month arithmetic with end-of-month clamping (Jan 31 + 1 = Feb 28/29)."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    # last day of the target month
    last_day = (date(year + (month // 12), month % 12 + 1, 1) - date(year, month, 1)).days
    return date(year, month, min(d.day, last_day))


@dataclass(frozen=True)
class PremiumLayer:
    transaction_id: str
    amount_cents: int
    start: date
    end: date

    @property
    def total_days(self) -> int:
        return (self.end - self.start).days

    def cumulative_cents(self, as_of: date) -> int:
        """Premium allocated to days in ``[start, as_of)``."""
        total = self.total_days
        if total <= 0:
            raise ValueError(f"layer {self.transaction_id} has an empty coverage interval")
        elapsed = min(max((as_of - self.start).days, 0), total)
        return round_half_away(self.amount_cents * elapsed, total)

    def allocated_cents(self, from_date: date, to_date: date) -> int:
        """Premium allocated to days in ``[from_date, to_date)`` (0 if empty)."""
        if to_date <= from_date:
            return 0
        return self.cumulative_cents(to_date) - self.cumulative_cents(from_date)


@dataclass(frozen=True)
class AllocationComponent:
    """A signed slice of one layer's allocation, booked by ``source_transaction_id``."""

    source_transaction_id: str
    layer: PremiumLayer
    sign: int
    start: date
    end: date

    def allocated_cents(self, from_date: date, to_date: date) -> int:
        lo = max(from_date, self.start)
        hi = min(to_date, self.end)
        if hi <= lo:
            return 0
        return self.sign * self.layer.allocated_cents(lo, hi)

    def total_cents(self) -> int:
        return self.allocated_cents(self.start, self.end)

    def monthly_cents(self) -> dict[date, int]:
        out: dict[date, int] = {}
        m = month_start(self.start)
        while m < self.end:
            value = self.allocated_cents(m, next_month(m))
            if value:
                out[m] = value
            m = next_month(m)
        return out


def cancellation_return_premium_cents(layers: Iterable[PremiumLayer], cancel_date: date) -> int:
    """Signed (negative) return premium for a pro-rata cancellation effective ``cancel_date``."""
    return -sum(
        layer.amount_cents - layer.cumulative_cents(cancel_date)
        for layer in layers
        if layer.start < cancel_date
    )


def reinstatement_premium_cents(
    layers: Iterable[PremiumLayer], cancel_date: date, reinstate_date: date
) -> int:
    """Premium restored by a reinstatement effective ``reinstate_date``."""
    return sum(
        layer.amount_cents - layer.cumulative_cents(reinstate_date)
        for layer in layers
        if layer.start < cancel_date
    )


@dataclass(frozen=True)
class TermTransaction:
    transaction_id: str
    transaction_type: str
    effective_date: date
    amount_cents: int


def build_components(
    transactions: Iterable[TermTransaction], term_expiration: date
) -> list[AllocationComponent]:
    """Build allocation components for one policy term.

    Assumes at most one cancellation and at most one reinstatement per term (the
    scope of the synthetic data and of the SQL model).
    """
    txns = list(transactions)
    layers = [
        PremiumLayer(t.transaction_id, t.amount_cents, t.effective_date, term_expiration)
        for t in txns
        if t.transaction_type in LAYER_TYPES
    ]
    components = [
        AllocationComponent(layer.transaction_id, layer, 1, layer.start, layer.end)
        for layer in layers
    ]
    cancels = [t for t in txns if t.transaction_type == "CANCELLATION"]
    reinstatements = [t for t in txns if t.transaction_type == "REINSTATEMENT"]
    for cancel in cancels:
        for layer in layers:
            if layer.start < cancel.effective_date:
                components.append(
                    AllocationComponent(
                        cancel.transaction_id, layer, -1, cancel.effective_date, layer.end
                    )
                )
    if cancels:
        cancel_date = cancels[0].effective_date
        for reinstatement in reinstatements:
            for layer in layers:
                if layer.start < cancel_date:
                    components.append(
                        AllocationComponent(
                            reinstatement.transaction_id,
                            layer,
                            1,
                            reinstatement.effective_date,
                            layer.end,
                        )
                    )
    return components


def earned_cents(components: Iterable[AllocationComponent], from_date: date, to_date: date) -> int:
    return sum(c.allocated_cents(from_date, to_date) for c in components)


def monthly_earned(components: Iterable[AllocationComponent]) -> dict[date, int]:
    totals: dict[date, int] = defaultdict(int)
    for component in components:
        for month, cents in component.monthly_cents().items():
            totals[month] += cents
    return dict(totals)


def first_open_period(processing_date: date, close_day: int) -> date:
    """Earliest accounting month still open on ``processing_date``.

    Month M closes at the end of day ``close_day`` of month M+1.
    """
    from datetime import timedelta

    return month_start(processing_date - timedelta(days=close_day))


def accounting_period(posting_date: date, processing_date: date, close_day: int) -> date:
    """Posting month, moved forward to the first open period if it was already closed."""
    return max(month_start(posting_date), first_open_period(processing_date, close_day))
