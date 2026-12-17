"""Independent accounting control totals.

Control totals simulate figures an accounting team would receive from systems
other than the analytics warehouse: a general-ledger premium subledger, the
billing subledger, the bank statement and the commission system. They are
computed in Python from the *clean* baseline extract, before any defects are
injected, and never from dbt output. Earned and unearned premium controls use
``premiumiq.premium``, an implementation that shares no code with the SQL.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from premiumiq.config import GeneratorConfig
from premiumiq.premium import (
    TermTransaction,
    accounting_period,
    build_components,
    month_start,
    next_month,
)
from premiumiq.tableio import Row, Tables

ALL = "ALL"


def _close_date(period: date, close_day: int) -> date:
    return next_month(period) + timedelta(days=close_day - 1)


def build_controls(tables: Tables, cfg: GeneratorConfig) -> list[Row]:
    close_day = cfg.period_close_day
    last_period = month_start(cfg.data_as_of)
    policies = {p["policy_id"]: p for p in tables["raw_policies"]}
    terms = {t["policy_term_id"]: t for t in tables["raw_policy_terms"]}

    def term_dims(term_id: str) -> tuple[str, str]:
        policy = policies[terms[term_id]["policy_id"]]
        return policy["product_code"], policy["state"]

    totals: dict[tuple[date, str, str, str], int] = defaultdict(int)

    # Written premium by accounting period (GL premium subledger).
    txns_by_term: dict[str, list[Row]] = defaultdict(list)
    txn_period: dict[str, date] = {}
    for t in tables["raw_policy_transactions"]:
        period = accounting_period(
            t["accounting_posting_date"], t["processed_at"].date(), close_day
        )
        txn_period[t["transaction_id"]] = period
        txns_by_term[t["policy_term_id"]].append(t)
        product, state = term_dims(t["policy_term_id"])
        totals[(period, product, state, "WRITTEN_PREMIUM")] += t["written_premium_amount"]

    # Earned premium (accounting as-of perspective) and closing unearned premium.
    for term_id, txns in txns_by_term.items():
        product, state = term_dims(term_id)
        components = build_components(
            [
                TermTransaction(
                    t["transaction_id"],
                    t["transaction_type"],
                    t["transaction_effective_date"],
                    t["written_premium_amount"],
                )
                for t in txns
            ],
            terms[term_id]["expiration_date"],
        )
        for component in components:
            known = txn_period[component.source_transaction_id]
            for alloc_month, cents in component.monthly_cents().items():
                recognized = max(known, alloc_month)
                totals[(recognized, product, state, "EARNED_PREMIUM")] += cents
                m = known
                while m < alloc_month:
                    totals[(m, product, state, "UNEARNED_PREMIUM_RESERVE")] += cents
                    m = next_month(m)

    # Billed premium (billing subledger) by billing month.
    for b in tables["raw_billing_transactions"]:
        product, state = term_dims(b["policy_term_id"])
        totals[(month_start(b["billing_date"]), product, state, "BILLED_PREMIUM")] += b[
            "billing_amount"
        ]

    # Net settled cash by posting month (bank statement; no product detail).
    for p in tables["raw_payments"]:
        if p["payment_status"] == "SETTLED":
            totals[(month_start(p["accounting_posting_date"]), ALL, ALL, "NET_CASH_RECEIPTS")] += p[
                "payment_amount"
            ]

    # Commission expense by posting month and product (commission system).
    for c in tables["raw_commission_transactions"]:
        product, _ = term_dims(c["policy_term_id"])
        totals[(month_start(c["posting_date"]), product, ALL, "COMMISSION_EXPENSE")] += c[
            "commission_amount"
        ]

    sources = {
        "WRITTEN_PREMIUM": "GL_PREMIUM_SUBLEDGER",
        "EARNED_PREMIUM": "GL_PREMIUM_SUBLEDGER",
        "UNEARNED_PREMIUM_RESERVE": "GL_PREMIUM_SUBLEDGER",
        "BILLED_PREMIUM": "BILLING_SUBLEDGER",
        "NET_CASH_RECEIPTS": "BANK_STATEMENT",
        "COMMISSION_EXPENSE": "COMMISSION_SYSTEM",
    }
    # Every period from the first activity through the as-of month receives a full
    # set of control cells (zero when there was no activity), as a ledger would.
    products = sorted({p["product_code"] for p in policies.values()})
    states = sorted({p["state"] for p in policies.values()})
    period = min(k[0] for k in totals)
    while period <= last_period:
        for product in products:
            for state in states:
                for category in (
                    "WRITTEN_PREMIUM",
                    "EARNED_PREMIUM",
                    "UNEARNED_PREMIUM_RESERVE",
                    "BILLED_PREMIUM",
                ):
                    totals.setdefault((period, product, state, category), 0)
            totals.setdefault((period, product, ALL, "COMMISSION_EXPENSE"), 0)
        totals.setdefault((period, ALL, ALL, "NET_CASH_RECEIPTS"), 0)
        period = next_month(period)

    rows: list[Row] = []
    for i, key in enumerate(sorted(k for k in totals if k[0] <= last_period), start=1):
        period, product, entity, category = key
        control_id = f"CTL-{i:06d}"
        rows.append(
            {
                "control_id": control_id,
                "accounting_period": period,
                "product_code": product,
                "reporting_entity": entity,
                "control_category": category,
                "control_amount": totals[key],
                "control_source": sources[category],
                "posting_status": "FINAL"
                if _close_date(period, close_day) <= cfg.data_as_of
                else "PRELIMINARY",
                "source_system": "GL",
                "source_record_id": f"GL:{control_id}",
                "batch_id": cfg.batch_id,
            }
        )
    return rows
