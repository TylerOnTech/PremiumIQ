"""Controlled defect injection.

Defects are applied to a deep copy of the clean baseline. Every corrupted record
is listed in a defect manifest used only by ``scripts/evaluate_reconciliation.py``
to measure detection precision and recall. The dbt project never reads it.

To keep detection measurable, each policy term (and each billing account) is
corrupted by at most one policy-level defect, and policy-transaction defects
avoid terms with cancellations so a single defect does not cascade into a
second, different exception.
"""

from __future__ import annotations

import copy
import random
from datetime import date, timedelta
from decimal import Decimal

from premiumiq.config import DefectConfig
from premiumiq.money import commission_cents
from premiumiq.tableio import Row, Tables

EXPECTED_RULE = {
    "DUPLICATE_POLICY_TRANSACTION": "DQ001",
    "DUPLICATE_PAYMENT": "DQ002",
    "MISSING_POLICY_REFERENCE": "DQ003",
    "NONEXISTENT_POLICY_TERM": "DQ004",
    "INVALID_TERM_EFFECTIVE_DATE": "DQ005",
    "EXPIRATION_BEFORE_EFFECTIVE": "DQ006",
    "ENDORSEMENT_OUTSIDE_TERM": "DQ007",
    "INCORRECT_CANCELLATION_DATE": "DQ008",
    "MISSING_REVERSAL_REFERENCE": "DQ009",
    "INVALID_REVERSAL_AMOUNT": "DQ010",
    "DUPLICATE_BILLING_TRANSACTION": "DQ011",
    "MISSING_BILLING_ACCOUNT": "DQ012",
    "UNMATCHED_PAYMENT": "DQ013",
    "INCORRECT_COMMISSION_RATE": "DQ014",
    "INCORRECT_COMMISSION_AMOUNT": "DQ015",
    "MISSING_COMMISSION": "DQ016",
    "DUPLICATE_COMMISSION": "DQ017",
    "ORPHANED_COMMISSION": "DQ018",
    "INVALID_PAYMENT_STATUS": "DQ019",
    "CONTROL_TOTAL_MISMATCH": "DQ020",
    "INVALID_MONETARY_VALUE": "DQ021",
    "INCORRECT_TRANSACTION_CLASSIFICATION": "DQ022",
}

MANIFEST_COLUMNS = [
    "defect_id",
    "defect_category",
    "source_table",
    "source_record_id",
    "business_key",
    "batch_id",
    "expected_rule_id",
    "description",
]


class DefectInjector:
    def __init__(self, tables: Tables, controls: list[Row], cfg: DefectConfig):
        cfg.validate()
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.t: Tables = copy.deepcopy(tables)
        self.t["raw_accounting_control_totals"] = copy.deepcopy(controls)
        self.manifest: list[dict] = []
        self.touched_terms: set[str] = set()
        self.touched_accounts: set[str] = set()
        self.touched_commissions: set[str] = set()
        txns = self.t["raw_policy_transactions"]
        self.valid_terms = {r["policy_term_id"] for r in self.t["raw_policy_terms"]}
        self.cancelled_terms = {
            r["policy_term_id"] for r in txns if r["transaction_type"] == "CANCELLATION"
        }
        self.reversal_terms = {
            r["policy_term_id"] for r in txns if r["transaction_type"] == "REVERSAL"
        }
        self.reinstated_terms = {
            r["policy_term_id"] for r in txns if r["transaction_type"] == "REINSTATEMENT"
        }

    # ------------------------------------------------------------------ utils
    def _record(self, category: str, table: str, row: Row, business_key: str, note: str) -> None:
        self.manifest.append(
            {
                "defect_id": f"DEF-{len(self.manifest) + 1:05d}",
                "defect_category": category,
                "source_table": table,
                "source_record_id": row["source_record_id"],
                "business_key": business_key,
                "batch_id": row["batch_id"],
                "expected_rule_id": EXPECTED_RULE[category],
                "description": note,
            }
        )

    def _count(self, category: str, eligible: int) -> int:
        if eligible == 0:
            return 0
        return max(1, round(eligible * self.cfg.rates[category]))

    def _sample(self, rows: list[Row], category: str) -> list[Row]:
        k = min(self._count(category, len(rows)), len(rows))
        return self.rng.sample(rows, k)

    def _clean_term_txns(self, types: set[str]) -> list[Row]:
        """Policy transactions on terms that are untouched and have no cancellation."""
        return [
            r
            for r in self.t["raw_policy_transactions"]
            if r["transaction_type"] in types
            and r["policy_term_id"] in self.valid_terms
            and r["policy_term_id"] not in self.touched_terms
            and r["policy_term_id"] not in self.cancelled_terms
            and r["policy_term_id"] not in self.reversal_terms
        ]

    def _take_terms(
        self, rows: list[Row], category: str, one_per_policy: set[str] | None = None
    ) -> list[Row]:
        """Sample rows on untouched terms; with ``one_per_policy``, also skip (and
        record) policies that already carry a term-level defect."""
        chosen: list[Row] = []
        for row in self._sample(rows, category):
            term = row["policy_term_id"]
            if term in self.touched_terms:
                continue
            if one_per_policy is not None:
                if row["policy_id"] in one_per_policy:
                    continue
                one_per_policy.add(row["policy_id"])
            self.touched_terms.add(term)
            chosen.append(row)
        return chosen

    def _duplicate(self, table: str, category: str, key: str, eligible: list[Row]) -> None:
        rows = self.t[table]
        for row in self._sample(eligible, category):
            dup = dict(row)
            dup["source_record_id"] = row["source_record_id"] + "#R2"
            rows.append(dup)
            self._record(category, table, dup, row[key], f"re-delivered copy of {row[key]}")

    # ------------------------------------------------------------------ run
    def run(self) -> tuple[Tables, list[dict]]:
        rng = self.rng
        txn_table = "raw_policy_transactions"
        txns = self.t[txn_table]

        # Term-level defects (cascade: all transactions on the term are quarantined).
        # At most one term-level defect per policy: renewal-continuity checks compare
        # a term with its neighbours, so two corrupted terms on one policy would make
        # the expected rule ambiguous.
        terms = [
            r for r in self.t["raw_policy_terms"] if r["policy_term_id"] not in self.cancelled_terms
        ]
        corrupted_policies: set[str] = set()
        for row in self._take_terms(terms, "INVALID_TERM_EFFECTIVE_DATE", corrupted_policies):
            row["effective_date"] = (
                date(1900, 1, 1)
                if rng.random() < 0.5
                else row["effective_date"] - timedelta(days=rng.randint(400, 900))
            )
            self._record(
                "INVALID_TERM_EFFECTIVE_DATE",
                "raw_policy_terms",
                row,
                row["policy_term_id"],
                "term effective date before policy issue date",
            )
        terms = [
            r
            for r in terms
            if r["policy_term_id"] not in self.touched_terms
            and r["policy_id"] not in corrupted_policies
        ]
        for row in self._take_terms(terms, "EXPIRATION_BEFORE_EFFECTIVE", corrupted_policies):
            row["expiration_date"] = row["effective_date"] - timedelta(days=rng.randint(1, 30))
            self._record(
                "EXPIRATION_BEFORE_EFFECTIVE",
                "raw_policy_terms",
                row,
                row["policy_term_id"],
                "expiration date before effective date",
            )

        # Policy transaction defects.
        base_types = {"NEW_BUSINESS", "RENEWAL", "ENDORSEMENT"}
        for row in self._take_terms(self._clean_term_txns(base_types), "MISSING_POLICY_REFERENCE"):
            row["policy_id"] = None
            self._record(
                "MISSING_POLICY_REFERENCE",
                txn_table,
                row,
                row["transaction_id"],
                "policy_id removed",
            )
        for row in self._take_terms(self._clean_term_txns(base_types), "NONEXISTENT_POLICY_TERM"):
            self.touched_terms.add(row["policy_term_id"])
            row["policy_term_id"] = f"TRM-9{rng.randint(0, 999999):06d}"
            self._record(
                "NONEXISTENT_POLICY_TERM",
                txn_table,
                row,
                row["transaction_id"],
                "policy_term_id points to a term that does not exist",
            )
        term_exp = {r["policy_term_id"]: r["expiration_date"] for r in self.t["raw_policy_terms"]}
        for row in self._take_terms(
            self._clean_term_txns({"ENDORSEMENT"}), "ENDORSEMENT_OUTSIDE_TERM"
        ):
            row["transaction_effective_date"] = term_exp[row["policy_term_id"]] + timedelta(
                days=rng.randint(1, 60)
            )
            self._record(
                "ENDORSEMENT_OUTSIDE_TERM",
                txn_table,
                row,
                row["transaction_id"],
                "endorsement effective date after term expiration",
            )
        for row in self._take_terms(self._clean_term_txns(base_types), "INVALID_MONETARY_VALUE"):
            row["written_premium_amount"] = None if rng.random() < 0.5 else 999_999_999
            self._record(
                "INVALID_MONETARY_VALUE",
                txn_table,
                row,
                row["transaction_id"],
                "written premium null or implausible",
            )
        for row in self._take_terms(
            self._clean_term_txns({"NEW_BUSINESS", "RENEWAL"}),
            "INCORRECT_TRANSACTION_CLASSIFICATION",
        ):
            row["transaction_type"] = (
                "RENEWAL" if row["transaction_type"] == "NEW_BUSINESS" else "NEW_BUSINESS"
            )
            self._record(
                "INCORRECT_TRANSACTION_CLASSIFICATION",
                txn_table,
                row,
                row["transaction_id"],
                "new business / renewal label swapped",
            )

        cancels = [
            r
            for r in txns
            if r["transaction_type"] == "CANCELLATION"
            and r["policy_term_id"] not in self.reinstated_terms
            and r["policy_term_id"] not in self.reversal_terms
            and r["written_premium_amount"] != 0
        ]
        term_eff = {r["policy_term_id"]: r["effective_date"] for r in self.t["raw_policy_terms"]}
        for row in self._take_terms(cancels, "INCORRECT_CANCELLATION_DATE"):
            term = row["policy_term_id"]
            shift = rng.choice([-1, 1]) * rng.randint(5, 30)
            new_date = row["transaction_effective_date"] + timedelta(days=shift)
            new_date = min(
                max(new_date, term_eff[term] + timedelta(days=1)),
                term_exp[term] - timedelta(days=1),
            )
            if new_date == row["transaction_effective_date"]:
                continue
            row["transaction_effective_date"] = new_date
            self._record(
                "INCORRECT_CANCELLATION_DATE",
                txn_table,
                row,
                row["transaction_id"],
                f"cancellation effective date shifted {shift} days, amount unchanged",
            )

        reversals = [
            r
            for r in txns
            if r["transaction_type"] == "REVERSAL"
            and r["policy_term_id"] not in self.cancelled_terms
        ]
        for row in self._take_terms(reversals, "MISSING_REVERSAL_REFERENCE"):
            row["reversal_of_transaction_id"] = None
            self._record(
                "MISSING_REVERSAL_REFERENCE",
                txn_table,
                row,
                row["transaction_id"],
                "reversal reference removed",
            )
        reversals = [r for r in reversals if r["policy_term_id"] not in self.touched_terms]
        for row in self._take_terms(reversals, "INVALID_REVERSAL_AMOUNT"):
            original = row["written_premium_amount"]
            corrupted = int(original * rng.uniform(0.5, 0.9))
            if corrupted == original:
                continue
            row["written_premium_amount"] = corrupted
            self._record(
                "INVALID_REVERSAL_AMOUNT",
                txn_table,
                row,
                row["transaction_id"],
                "reversal amount does not offset the original",
            )

        self._duplicate(
            txn_table,
            "DUPLICATE_POLICY_TRANSACTION",
            "transaction_id",
            [r for r in txns if r["policy_term_id"] not in self.touched_terms],
        )

        # Billing and payment defects.
        bills = self.t["raw_billing_transactions"]
        self._duplicate(
            "raw_billing_transactions",
            "DUPLICATE_BILLING_TRANSACTION",
            "billing_transaction_id",
            list(bills),
        )
        eligible = [
            b
            for b in bills
            if b["billing_account_id"] not in self.touched_accounts
            and not b["source_record_id"].endswith("#R2")
        ]
        for row in self._sample(eligible, "MISSING_BILLING_ACCOUNT"):
            if row["billing_account_id"] in self.touched_accounts:
                continue
            self.touched_accounts.add(row["billing_account_id"])
            row["billing_account_id"] = None
            self._record(
                "MISSING_BILLING_ACCOUNT",
                "raw_billing_transactions",
                row,
                row["billing_transaction_id"],
                "billing account reference removed",
            )

        payments = self.t["raw_payments"]
        settled = [
            p
            for p in payments
            if p["payment_status"] == "SETTLED" and p["payment_transaction_type"] == "PAYMENT"
        ]
        self._duplicate("raw_payments", "DUPLICATE_PAYMENT", "payment_id", settled)
        settled = [p for p in settled if not p["source_record_id"].endswith("#R2")]
        for row in self._sample(settled, "UNMATCHED_PAYMENT"):
            row["billing_account_id"] = f"BA-9{rng.randint(0, 999999):06d}"
            row["policy_term_id"] = None
            self._record(
                "UNMATCHED_PAYMENT",
                "raw_payments",
                row,
                row["payment_id"],
                "payment received for an unknown billing account",
            )
        settled = [p for p in settled if p["billing_account_id"].startswith("BA-0")]
        for row in self._sample(settled, "INVALID_PAYMENT_STATUS"):
            row["payment_status"] = rng.choice(["SETLED", "UNKNOWN", "S"])
            self._record(
                "INVALID_PAYMENT_STATUS",
                "raw_payments",
                row,
                row["payment_id"],
                "payment status outside the allowed domain",
            )

        self._commission_defects()
        self._control_defects()
        return self.t, self.manifest

    def _commission_defects(self) -> None:
        rng = self.rng
        table = "raw_commission_transactions"
        coms = self.t[table]
        txn_by_id = {
            t["transaction_id"]: t
            for t in self.t["raw_policy_transactions"]
            if not t["source_record_id"].endswith("#R2")
        }

        def eligible() -> list[Row]:
            return [
                c
                for c in coms
                if c["policy_term_id"] not in self.touched_terms
                and c["commission_transaction_id"] not in self.touched_commissions
                and c["commission_basis_amount"] != 0
                and c["policy_transaction_id"] in txn_by_id
            ]

        for row in self._sample(eligible(), "INCORRECT_COMMISSION_RATE"):
            self.touched_commissions.add(row["commission_transaction_id"])
            wrong = {
                "0.1000": "0.1200",
                "0.0900": "0.1000",
                "0.1500": "0.1700",
                "0.1400": "0.1500",
            }[row["commission_rate"]]
            row["commission_rate"] = wrong
            row["commission_amount"] = commission_cents(
                row["commission_basis_amount"], Decimal(wrong)
            )
            self._record(
                "INCORRECT_COMMISSION_RATE",
                table,
                row,
                row["commission_transaction_id"],
                "commission rate differs from schedule",
            )
        for row in self._sample(eligible(), "INCORRECT_COMMISSION_AMOUNT"):
            self.touched_commissions.add(row["commission_transaction_id"])
            row["commission_amount"] += rng.choice([-1, 1]) * rng.randint(100, 5000)
            self._record(
                "INCORRECT_COMMISSION_AMOUNT",
                table,
                row,
                row["commission_transaction_id"],
                "commission amount != basis x rate",
            )
        for row in self._sample(eligible(), "MISSING_COMMISSION"):
            self.touched_commissions.add(row["commission_transaction_id"])
            coms.remove(row)
            txn = txn_by_id[row["policy_transaction_id"]]
            self._record(
                "MISSING_COMMISSION",
                "raw_policy_transactions",
                txn,
                txn["transaction_id"],
                "commission record not delivered",
            )
        self._duplicate(table, "DUPLICATE_COMMISSION", "commission_transaction_id", eligible())
        for i, row in enumerate(self._sample(eligible(), "ORPHANED_COMMISSION"), start=1):
            orphan = dict(row)
            orphan["commission_transaction_id"] = f"COM-9{i:07d}"
            orphan["policy_transaction_id"] = f"TXN-9{rng.randint(0, 9999999):07d}"
            orphan["source_record_id"] = f"CMS:{orphan['commission_transaction_id']}"
            coms.append(orphan)
            self._record(
                "ORPHANED_COMMISSION",
                table,
                orphan,
                orphan["commission_transaction_id"],
                "commission references a policy transaction that does not exist",
            )

    def _control_defects(self) -> None:
        rng = self.rng
        table = "raw_accounting_control_totals"
        eligible = [
            c
            for c in self.t[table]
            if c["posting_status"] == "FINAL"
            and c["control_category"]
            in {"WRITTEN_PREMIUM", "BILLED_PREMIUM", "NET_CASH_RECEIPTS", "COMMISSION_EXPENSE"}
        ]
        for row in rng.sample(eligible, min(self.cfg.control_total_defects, len(eligible))):
            delta = rng.choice([-1, 1]) * rng.randint(500, 5000) * 100
            row["control_amount"] += delta
            self._record(
                "CONTROL_TOTAL_MISMATCH",
                table,
                row,
                row["control_id"],
                f"control amount misstated by {delta / 100:+.2f}",
            )


def inject(tables: Tables, controls: list[Row], cfg: DefectConfig) -> tuple[Tables, list[dict]]:
    return DefectInjector(tables, controls, cfg).run()
