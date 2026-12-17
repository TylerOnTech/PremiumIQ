"""Fixed-precision money helpers.

All monetary arithmetic in the Python side of PremiumIQ is done in integer cents.
Amounts are converted to ``Decimal`` only for serialization. Rounding is
round-half-away-from-zero, which matches ``ROUND`` on NUMERIC in BigQuery and on
DECIMAL in DuckDB, and the integer rounding macro used by the dbt project.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def round_half_away(numerator: int, denominator: int) -> int:
    """Integer division of ``numerator / denominator`` rounded half away from zero."""
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    sign = -1 if numerator < 0 else 1
    return sign * ((2 * abs(numerator) + denominator) // (2 * denominator))


def to_cents(amount: Decimal | str | int) -> int:
    value = Decimal(str(amount)).quantize(CENT, rounding=ROUND_HALF_UP)
    return int(value * 100)


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(CENT)


def fmt_cents(cents: int | None) -> str:
    """Serialize cents as a plain decimal string (no float conversion)."""
    if cents is None:
        return ""
    return str(from_cents(cents))


def split_cents(total_cents: int, parts: int) -> list[int]:
    """Split an amount into ``parts`` pieces that sum exactly to the total.

    Uses cumulative rounding: piece k = round(total*k/n) - round(total*(k-1)/n).
    """
    if parts <= 0:
        raise ValueError("parts must be positive")
    cumulative = [round_half_away(total_cents * k, parts) for k in range(parts + 1)]
    return [cumulative[k + 1] - cumulative[k] for k in range(parts)]


def rate_to_basis_points(rate: Decimal | str) -> int:
    """Convert a rate such as 0.1500 to integer ten-thousandths (1500)."""
    return int((Decimal(str(rate)) * 10000).to_integral_value(rounding=ROUND_HALF_UP))


def commission_cents(basis_cents: int, rate: Decimal | str) -> int:
    """Commission = round(basis * rate, 2), half away from zero."""
    return round_half_away(basis_cents * rate_to_basis_points(rate), 10000)
