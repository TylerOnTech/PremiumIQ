"""Regression test for the simulated code review in docs/code_review.md.

Runs the defective query and the corrected query against the same fixture and
asserts that each defect found in review is real and fixed.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")

REVIEW = Path(__file__).resolve().parents[1] / "docs" / "code_review"


@pytest.fixture()
def con():
    connection = duckdb.connect()
    connection.execute("""
        create table policy_transactions as
        select 'T1' as transaction_id, 'A1' as agency_id,
               date '2025-01-01' as effective_date, date '2026-01-01' as expiration_date,
               cast(1200.00 as decimal(18, 2)) as written_premium_amount
    """)
    # the original commission and a later adjustment: two rows for one transaction
    connection.execute("""
        create table commissions as
        select * from (values ('C1', 'T1', cast(150.00 as decimal(18, 2))),
                              ('C2', 'T1', cast(-6.00 as decimal(18, 2))))
            as c(commission_transaction_id, policy_transaction_id, commission_amount)
    """)
    connection.execute("""
        create table months as
        select cast(range as date) as month_start
        from range(date '2024-12-01', date '2026-03-01', interval 1 month)
    """)
    yield connection
    connection.close()


def run(con, name):
    sql = (REVIEW / name).read_text()
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def test_defective_query_shows_review_findings(con):
    rows = run(con, "defective_agency_earned_premium.sql")
    # Finding 1: inclusive expiration -> 13 months instead of 12
    assert len(rows) == 13
    # Finding 2: commission rows fan out the premium (two commission rows -> double)
    total = sum(Decimal(str(r["earned_premium"])) for r in rows)
    assert total == Decimal("2600")
    # Finding 3: commission is repeated in every month
    assert sum(r["commission"] for r in rows) == Decimal("144.00") * 13
    # Finding 4: 1/12 per month ignores days: 31-day January earns the same as 28-day February
    assert str(rows[0]["report_month"])[:7] == "2025-01"
    assert rows[0]["earned_premium"] == rows[1]["earned_premium"]


def test_corrected_query_matches_methodology(con):
    rows = run(con, "corrected_agency_earned_premium.sql")
    by_month = {str(r["report_month"])[:7]: r for r in rows}
    assert len(rows) == 12
    assert sum(r["earned_premium"] for r in rows) == Decimal("1200.00")
    assert by_month["2025-01"]["earned_premium"] == Decimal("101.92")
    first_half = sum(by_month[f"2025-0{m}"]["earned_premium"] for m in range(1, 7))
    assert first_half == Decimal("595.07")  # docs/financial_methodology.md section 3
    assert sum(r["commission"] for r in rows) == Decimal("144.00")
