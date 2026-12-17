"""Independent control totals computed from the clean baseline."""

from __future__ import annotations

from collections import Counter, defaultdict

from premiumiq.premium import month_start, next_month


def _by(controls, category):
    out = defaultdict(int)
    for c in controls:
        if c["control_category"] == category:
            out[c["accounting_period"]] += c["control_amount"]
    return out


def test_control_ids_unique_and_sources_set(controls):
    assert len({c["control_id"] for c in controls}) == len(controls)
    assert all(c["control_source"] for c in controls)


def test_full_grid_of_cells_every_period(controls, clean_tables):
    products = {p["product_code"] for p in clean_tables["raw_policies"]}
    states = {p["state"] for p in clean_tables["raw_policies"]}
    per_period = Counter(c["accounting_period"] for c in controls)
    expected = len(products) * len(states) * 4 + len(products) + 1
    assert set(per_period.values()) == {expected}
    periods = sorted(per_period)
    m = periods[0]
    for p in periods:
        assert p == m
        m = next_month(m)


def test_written_control_equals_transaction_total(controls, clean_tables, small_config):
    total = sum(t["written_premium_amount"] for t in clean_tables["raw_policy_transactions"])
    assert sum(_by(controls, "WRITTEN_PREMIUM").values()) == total


def test_written_equals_earned_plus_closing_unearned(controls, small_config):
    last = month_start(small_config.data_as_of)
    written = sum(_by(controls, "WRITTEN_PREMIUM").values())
    earned = sum(v for p, v in _by(controls, "EARNED_PREMIUM").items() if p <= last)
    unearned = _by(controls, "UNEARNED_PREMIUM_RESERVE")[last]
    assert written == earned + unearned


def test_unearned_rollforward_holds_each_period(controls):
    written = _by(controls, "WRITTEN_PREMIUM")
    earned = _by(controls, "EARNED_PREMIUM")
    unearned = _by(controls, "UNEARNED_PREMIUM_RESERVE")
    opening = 0
    for period in sorted(unearned):
        assert opening + written[period] - earned[period] == unearned[period], period
        opening = unearned[period]


def test_net_cash_matches_settled_payments(controls, clean_tables):
    settled = sum(
        p["payment_amount"]
        for p in clean_tables["raw_payments"]
        if p["payment_status"] == "SETTLED"
    )
    assert sum(_by(controls, "NET_CASH_RECEIPTS").values()) == settled


def test_posting_status_final_only_after_close(controls, small_config):
    for c in controls:
        if c["posting_status"] == "FINAL":
            assert c["accounting_period"] < month_start(small_config.data_as_of)
    assert {c["posting_status"] for c in controls} == {"FINAL", "PRELIMINARY"}
