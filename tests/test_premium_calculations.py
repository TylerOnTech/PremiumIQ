"""Reference earned-premium engine: worked examples computed by hand."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

import pytest

from premiumiq.money import (
    commission_cents,
    from_cents,
    round_half_away,
    split_cents,
    to_cents,
)
from premiumiq.premium import (
    PremiumLayer,
    TermTransaction,
    accounting_period,
    add_months,
    build_components,
    cancellation_return_premium_cents,
    earned_cents,
    first_open_period,
    monthly_earned,
    reinstatement_premium_cents,
)

ANNUAL = PremiumLayer("N1", 120_000, date(2025, 1, 1), date(2026, 1, 1))


def test_round_half_away_from_zero():
    assert round_half_away(5, 10) == 1
    assert round_half_away(-5, 10) == -1
    assert round_half_away(4, 10) == 0
    assert round_half_away(15, 10) == 2
    assert round_half_away(-15, 10) == -2
    with pytest.raises(ValueError):
        round_half_away(1, 0)


def test_cents_round_trip_is_exact():
    assert to_cents("595.07") == 59_507
    assert str(from_cents(59_507)) == "595.07"
    assert to_cents("0.005") == 1  # half rounds up
    assert to_cents("-0.005") == -1  # half away from zero


def test_split_cents_sums_exactly():
    parts = split_cents(100_000, 12)
    assert sum(parts) == 100_000
    assert max(parts) - min(parts) <= 1
    assert sum(split_cents(-1, 3)) == -1


def test_required_worked_example_july_cutoff():
    """$1,200 annual policy at 2025-07-01: 181 of 365 days earned."""
    earned = ANNUAL.cumulative_cents(date(2025, 7, 1))
    expected = Fraction(120_000 * 181, 365)
    assert earned == round(expected)  # 59506.85 -> 59507
    assert from_cents(earned) == from_cents(59_507)
    assert from_cents(ANNUAL.amount_cents - earned) == from_cents(60_493)


def test_annual_policy_monthly_slices_follow_actual_days():
    months = monthly_earned(
        build_components(
            [TermTransaction("N1", "NEW_BUSINESS", date(2025, 1, 1), 120_000)], date(2026, 1, 1)
        )
    )
    assert months[date(2025, 1, 1)] == 10_192  # 31/365 of 1,200
    assert months[date(2025, 2, 1)] == 9_205  # 28/365
    assert sum(months.values()) == 120_000
    assert len(months) == 12


def test_leap_year_february_has_29_days():
    layer = PremiumLayer("N1", 120_000, date(2024, 1, 1), date(2025, 1, 1))
    assert layer.total_days == 366
    assert layer.allocated_cents(date(2024, 2, 1), date(2024, 3, 1)) == 9_508


def test_six_month_mid_month_term():
    layer = PremiumLayer("N1", 60_000, date(2025, 3, 15), add_months(date(2025, 3, 15), 6))
    assert layer.end == date(2025, 9, 15)
    assert layer.allocated_cents(date(2025, 3, 15), date(2025, 4, 1)) == 5_543
    assert layer.allocated_cents(date(2025, 9, 1), date(2025, 9, 15)) == 4_565
    assert layer.cumulative_cents(layer.end) == 60_000


def test_add_months_clamps_to_month_end():
    assert add_months(date(2025, 8, 31), 6) == date(2026, 2, 28)
    assert add_months(date(2023, 8, 31), 6) == date(2024, 2, 29)


def test_endorsement_earns_only_from_its_effective_date():
    txns = [
        TermTransaction("N1", "NEW_BUSINESS", date(2025, 1, 1), 120_000),
        TermTransaction("E1", "ENDORSEMENT", date(2025, 7, 1), 24_658),
    ]
    components = build_components(txns, date(2026, 1, 1))
    before = earned_cents(components, date(2025, 1, 1), date(2025, 7, 1))
    assert before == ANNUAL.cumulative_cents(date(2025, 7, 1))
    assert earned_cents(components, date(2025, 1, 1), date(2026, 1, 1)) == 144_658


def test_premium_decrease_creates_negative_earned():
    layer = PremiumLayer("E2", -7_300, date(2025, 10, 20), date(2026, 1, 1))
    assert layer.allocated_cents(date(2025, 11, 1), date(2025, 12, 1)) == -3_000


def test_zero_premium_layer_earns_nothing():
    layer = PremiumLayer("N1", 0, date(2025, 1, 1), date(2026, 1, 1))
    assert layer.cumulative_cents(date(2025, 7, 1)) == 0


def test_empty_interval_is_rejected():
    with pytest.raises(ValueError):
        PremiumLayer("X", 100, date(2025, 1, 1), date(2025, 1, 1)).cumulative_cents(
            date(2025, 2, 1)
        )


def test_pro_rata_cancellation_return_premium():
    cancel = date(2025, 4, 16)  # 105 days earned
    assert cancellation_return_premium_cents([ANNUAL], cancel) == -(120_000 - 34_521)
    txns = [
        TermTransaction("N1", "NEW_BUSINESS", date(2025, 1, 1), 120_000),
        TermTransaction("C1", "CANCELLATION", cancel, -85_479),
    ]
    components = build_components(txns, date(2026, 1, 1))
    total = earned_cents(components, date(2025, 1, 1), date(2026, 1, 1))
    assert total == 34_521
    assert earned_cents(components, cancel, date(2026, 1, 1)) == 0  # nothing after cancellation


def test_cancellation_ignores_layers_effective_after_cancel_date():
    later = PremiumLayer("E9", 5_000, date(2025, 6, 1), date(2026, 1, 1))
    assert cancellation_return_premium_cents([ANNUAL, later], date(2025, 4, 16)) == -85_479


def test_reinstatement_restores_coverage_after_gap():
    cancel, reinstate = date(2025, 10, 1), date(2025, 10, 21)
    restored = reinstatement_premium_cents([ANNUAL], cancel, reinstate)
    returned = cancellation_return_premium_cents([ANNUAL], cancel)
    txns = [
        TermTransaction("N1", "NEW_BUSINESS", date(2025, 1, 1), 120_000),
        TermTransaction("C1", "CANCELLATION", cancel, returned),
        TermTransaction("R1", "REINSTATEMENT", reinstate, restored),
    ]
    components = build_components(txns, date(2026, 1, 1))
    assert earned_cents(components, cancel, reinstate) == 0  # gap earns nothing
    total_written = 120_000 + returned + restored
    assert earned_cents(components, date(2025, 1, 1), date(2026, 1, 1)) == total_written


def test_reversal_offsets_original_layer():
    txns = [
        TermTransaction("N1", "NEW_BUSINESS", date(2025, 1, 1), 120_000),
        TermTransaction("E1", "ENDORSEMENT", date(2025, 3, 1), 5_000),
        TermTransaction("V1", "REVERSAL", date(2025, 3, 1), -5_000),
    ]
    months = monthly_earned(build_components(txns, date(2026, 1, 1)))
    baseline = monthly_earned(build_components(txns[:1], date(2026, 1, 1)))
    assert months == baseline


@pytest.mark.parametrize(
    "posting, processing, expected",
    [
        (date(2025, 3, 15), date(2025, 3, 20), date(2025, 3, 1)),  # normal
        (date(2025, 3, 15), date(2025, 4, 5), date(2025, 3, 1)),  # on close day: still open
        (date(2025, 3, 15), date(2025, 4, 6), date(2025, 4, 1)),  # after close: next open period
        (date(2025, 1, 10), date(2025, 6, 2), date(2025, 5, 1)),  # back-posted months later
        (date(2025, 7, 1), date(2025, 6, 28), date(2025, 7, 1)),  # future-dated posting
    ],
)
def test_accounting_period_assignment(posting, processing, expected):
    assert accounting_period(posting, processing, close_day=5) == expected


def test_first_open_period():
    assert first_open_period(date(2025, 4, 5), 5) == date(2025, 3, 1)
    assert first_open_period(date(2025, 4, 6), 5) == date(2025, 4, 1)


def test_commission_rounding_and_chargeback():
    assert commission_cents(100_000, "0.1400") == 14_000
    assert commission_cents(-33_335, "0.1000") == -3_334  # -3333.5 -> half away from zero
    assert commission_cents(12_345, "0.1500") == 1_852  # 1851.75
