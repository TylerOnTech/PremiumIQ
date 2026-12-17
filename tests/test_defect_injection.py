"""Defect injection: deterministic, documented in a manifest, non-destructive."""

from __future__ import annotations

import copy
from collections import Counter

from premiumiq.config import DefectConfig
from premiumiq.defects import EXPECTED_RULE, MANIFEST_COLUMNS, inject


def test_injection_does_not_mutate_inputs(clean_tables, controls):
    before = copy.deepcopy(clean_tables)
    inject(clean_tables, controls, DefectConfig())
    assert clean_tables == before


def test_injection_is_deterministic(clean_tables, controls, injected):
    tables, manifest = inject(clean_tables, controls, DefectConfig())
    assert manifest == injected[1]
    assert tables == injected[0]


def test_manifest_shape(injected):
    _, manifest = injected
    assert manifest
    ids = [m["defect_id"] for m in manifest]
    assert len(set(ids)) == len(ids)
    for m in manifest:
        assert list(m) == MANIFEST_COLUMNS
        assert m["expected_rule_id"] == EXPECTED_RULE[m["defect_category"]]


def test_every_category_injected(injected):
    _, manifest = injected
    categories = Counter(m["defect_category"] for m in manifest)
    assert set(categories) == set(EXPECTED_RULE)
    assert categories["CONTROL_TOTAL_MISMATCH"] == DefectConfig().control_total_defects


def test_manifest_records_are_traceable(injected):
    tables, manifest = injected
    for m in manifest:
        ids = {r["source_record_id"] for r in tables[m["source_table"]]}
        assert m["source_record_id"] in ids, m


def test_missing_commission_has_no_commission_row(injected):
    tables, manifest = injected
    by_source = {
        r["source_record_id"]: r["transaction_id"] for r in tables["raw_policy_transactions"]
    }
    commissioned = {c["policy_transaction_id"] for c in tables["raw_commission_transactions"]}
    missing = [m for m in manifest if m["defect_category"] == "MISSING_COMMISSION"]
    assert missing
    for m in missing:
        assert m["source_table"] == "raw_policy_transactions"
        assert by_source[m["source_record_id"]] not in commissioned


def test_duplicates_get_distinct_source_record_ids(injected):
    tables, manifest = injected
    for m in manifest:
        if m["defect_category"].startswith("DUPLICATE_"):
            assert m["source_record_id"].endswith("#R2")


def test_control_defect_changes_amount(controls, injected):
    tables, manifest = injected
    original = {c["control_id"]: c["control_amount"] for c in controls}
    for m in manifest:
        if m["defect_category"] == "CONTROL_TOTAL_MISMATCH":
            row = next(
                r
                for r in tables["raw_accounting_control_totals"]
                if r["source_record_id"] == m["source_record_id"]
            )
            assert row["control_amount"] != original[row["control_id"]]


def test_different_seed_changes_defects(clean_tables, controls, injected):
    _, other = inject(clean_tables, controls, DefectConfig(seed=8))
    assert [m["source_record_id"] for m in other] != [m["source_record_id"] for m in injected[1]]


def test_at_most_one_term_level_defect_per_policy(injected):
    tables, manifest = injected
    policy_of = {t["policy_term_id"]: t["policy_id"] for t in tables["raw_policy_terms"]}
    term_defects = [m for m in manifest if m["source_table"] == "raw_policy_terms"]
    policies = [policy_of[m["business_key"]] for m in term_defects]
    assert len(policies) == len(set(policies))
