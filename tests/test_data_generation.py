"""Properties the synthetic clean baseline must satisfy before any defect is injected."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from premiumiq.config import GeneratorConfig
from premiumiq.generator import generate, load_commission_schedule, lookup_rate
from premiumiq.money import commission_cents
from premiumiq.premium import PremiumLayer, cancellation_return_premium_cents
from premiumiq.schemas import RAW_TABLES

PRIMARY_KEYS = {
    "raw_agencies": "agency_id",
    "raw_customers": "customer_id",
    "raw_policies": "policy_id",
    "raw_policy_terms": "policy_term_id",
    "raw_policy_coverages": "coverage_id",
    "raw_policy_transactions": "transaction_id",
    "raw_billing_transactions": "billing_transaction_id",
    "raw_payments": "payment_id",
    "raw_commission_transactions": "commission_transaction_id",
}


def test_generation_is_deterministic(small_config, clean_tables):
    again = generate(small_config)
    assert again == clean_tables


def test_different_seed_changes_output(small_config, clean_tables):
    other = generate(GeneratorConfig.for_profile("small", seed=small_config.seed + 1))
    assert other["raw_policy_transactions"] != clean_tables["raw_policy_transactions"]


def test_all_raw_tables_present_with_schema_columns(clean_tables):
    for name in PRIMARY_KEYS:
        assert clean_tables[name], f"{name} is empty"
        expected = set(RAW_TABLES[name].column_names)
        assert set(clean_tables[name][0]) == expected, name


def test_primary_and_source_keys_unique(clean_tables):
    for name, key in PRIMARY_KEYS.items():
        rows = clean_tables[name]
        assert len({r[key] for r in rows}) == len(rows), name
        assert len({r["source_record_id"] for r in rows}) == len(rows), name


def test_requested_volumes(small_config, clean_tables):
    assert len(clean_tables["raw_customers"]) == small_config.n_customers
    assert len(clean_tables["raw_policies"]) == small_config.n_policies
    assert len(clean_tables["raw_agencies"]) == small_config.n_agencies


def test_referential_integrity(clean_tables):
    customers = {r["customer_id"] for r in clean_tables["raw_customers"]}
    agencies = {r["agency_id"] for r in clean_tables["raw_agencies"]}
    policies = {r["policy_id"]: r for r in clean_tables["raw_policies"]}
    terms = {r["policy_term_id"]: r for r in clean_tables["raw_policy_terms"]}
    txns = {r["transaction_id"] for r in clean_tables["raw_policy_transactions"]}
    accounts = {p["billing_account_id"] for p in policies.values()}
    for p in policies.values():
        assert p["customer_id"] in customers and p["agency_id"] in agencies
    for t in terms.values():
        assert t["policy_id"] in policies
    for t in clean_tables["raw_policy_transactions"]:
        assert t["policy_term_id"] in terms
        assert terms[t["policy_term_id"]]["policy_id"] == t["policy_id"]
    for b in clean_tables["raw_billing_transactions"]:
        assert b["policy_term_id"] in terms and b["billing_account_id"] in accounts
    for p in clean_tables["raw_payments"]:
        assert p["billing_account_id"] in accounts
    for c in clean_tables["raw_commission_transactions"]:
        assert c["policy_transaction_id"] in txns and c["agency_id"] in agencies


def test_term_intervals_and_renewal_continuity(clean_tables):
    by_policy = defaultdict(list)
    for t in clean_tables["raw_policy_terms"]:
        assert t["expiration_date"] > t["effective_date"]
        by_policy[t["policy_id"]].append(t)
    for terms in by_policy.values():
        terms.sort(key=lambda t: t["term_number"])
        assert terms[0]["term_number"] == 1
        for prev, cur in zip(terms, terms[1:], strict=False):
            assert cur["effective_date"] == prev["expiration_date"]


def test_coverage_premium_sums_to_term_premium(clean_tables):
    by_term = Counter()
    for c in clean_tables["raw_policy_coverages"]:
        by_term[c["policy_term_id"]] += c["coverage_premium"]
    for t in clean_tables["raw_policy_terms"]:
        assert by_term[t["policy_term_id"]] == t["original_term_premium"]


def test_transaction_sign_conventions(clean_tables):
    for t in clean_tables["raw_policy_transactions"]:
        kind, amount = t["transaction_type"], t["written_premium_amount"]
        if kind in {"NEW_BUSINESS", "RENEWAL", "REINSTATEMENT"}:
            assert amount >= 0, t
        elif kind == "CANCELLATION":
            assert amount <= 0, t


def test_lifecycle_variety(clean_tables):
    kinds = Counter(t["transaction_type"] for t in clean_tables["raw_policy_transactions"])
    for kind in ("NEW_BUSINESS", "RENEWAL", "ENDORSEMENT", "CANCELLATION", "REINSTATEMENT"):
        assert kinds[kind] > 0, kind
    statuses = Counter(p["payment_status"] for p in clean_tables["raw_payments"])
    assert statuses["SETTLED"] and statuses["FAILED"]


def test_cancellation_premium_matches_pro_rata(clean_tables):
    txns = defaultdict(list)
    terms = {t["policy_term_id"]: t for t in clean_tables["raw_policy_terms"]}
    for t in clean_tables["raw_policy_transactions"]:
        txns[t["policy_term_id"]].append(t)
    checked = 0
    for term_id, rows in txns.items():
        cancels = [r for r in rows if r["transaction_type"] == "CANCELLATION"]
        if not cancels:
            continue
        cancel = cancels[0]
        layers = [
            PremiumLayer(
                r["transaction_id"],
                r["written_premium_amount"],
                r["transaction_effective_date"],
                terms[term_id]["expiration_date"],
            )
            for r in rows
            if r["transaction_type"] in {"NEW_BUSINESS", "RENEWAL", "ENDORSEMENT", "REVERSAL"}
        ]
        expected = cancellation_return_premium_cents(layers, cancel["transaction_effective_date"])
        assert cancel["written_premium_amount"] == expected
        checked += 1
    assert checked > 0


def test_nothing_processed_after_as_of(small_config, clean_tables):
    for t in clean_tables["raw_policy_transactions"]:
        assert t["processed_at"].date() <= small_config.data_as_of
    for p in clean_tables["raw_payments"]:
        assert p["payment_date"] <= small_config.data_as_of
        if p["payment_status"] == "SETTLED":  # pending items may settle after the cut-off
            assert p["accounting_posting_date"] <= small_config.data_as_of


def test_commission_follows_rate_schedule(clean_tables):
    schedule = load_commission_schedule()
    terms = {t["policy_term_id"]: t for t in clean_tables["raw_policy_terms"]}
    policies = {p["policy_id"]: p for p in clean_tables["raw_policies"]}
    for c in clean_tables["raw_commission_transactions"]:
        term = terms[c["policy_term_id"]]
        business = "NEW_BUSINESS" if term["term_number"] == 1 else "RENEWAL"
        rate = lookup_rate(
            schedule, policies[term["policy_id"]]["product_code"], business, term["effective_date"]
        )
        assert str(c["commission_rate"]) == str(rate)
        assert c["commission_amount"] == commission_cents(c["commission_basis_amount"], rate)


def test_commission_rate_history_has_a_change():
    schedule = load_commission_schedule()
    assert lookup_rate(schedule, "HOMEOWNERS", "RENEWAL", date(2024, 12, 31)) != lookup_rate(
        schedule, "HOMEOWNERS", "RENEWAL", date(2025, 1, 1)
    )
