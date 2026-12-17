"""SQL engine vs Python reference engine, run against a built DuckDB warehouse.

Requires `make build` (or the equivalent dbt build) first; skipped otherwise.
Works for either dataset variant: it compares only trusted transactions.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

import pytest

from premiumiq.config import WarehouseConfig
from premiumiq.money import to_cents
from premiumiq.premium import TermTransaction, build_components, monthly_earned

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def con():
    duckdb = pytest.importorskip("duckdb")
    path = WarehouseConfig.from_env().duckdb_path
    if not path.exists():
        pytest.skip(f"no DuckDB warehouse at {path}")
    connection = duckdb.connect(str(path), read_only=True)
    tables = {
        r[0]
        for r in connection.execute("select table_name from information_schema.tables").fetchall()
    }
    if "fct_policy_transactions" not in tables:
        connection.close()
        pytest.skip("dbt models have not been built")
    yield connection
    connection.close()


def test_sql_schedule_matches_python_reference(con):
    rows = con.execute("""
        select policy_term_id, transaction_id, transaction_type, transaction_effective_date,
               written_premium_amount, term_expiration_date
        from main_marts.fct_policy_transactions
        where is_trusted
    """).fetchall()
    by_term: dict[str, list] = defaultdict(list)
    expiration = {}
    for term, txn, kind, eff, amount, exp in rows:
        by_term[term].append(TermTransaction(txn, kind, eff, to_cents(Decimal(amount))))
        expiration[term] = exp
    python = {}
    for term, txns in by_term.items():
        for month, cents in monthly_earned(build_components(txns, expiration[term])).items():
            python[(term, month)] = cents

    sql = {
        (term, month): int(cents)
        for term, month, cents in con.execute("""
            select policy_term_id, allocation_month, sum(allocated_cents)
            from main_intermediate.int_premium_recognition_schedule
            group by 1, 2
            having sum(allocated_cents) <> 0
        """).fetchall()
    }
    assert len(python) > 1000
    mismatches = {
        k: (python.get(k), sql.get(k))
        for k in python.keys() | sql.keys()
        if python.get(k, 0) != sql.get(k, 0)
    }
    assert not mismatches, list(mismatches.items())[:10]


def test_trusted_written_premium_reconciles_to_marts(con):
    fact_sql = """
        select sum(trusted_written_premium_amount)
        from main_marts.fct_policy_transactions
        where accounting_period <= (select max(accounting_period)
                                    from main_marts.mart_month_end_close)
    """
    mart_sql = "select sum(net_written_premium) from main_marts.mart_month_end_close"
    assert con.execute(fact_sql).fetchone()[0] == con.execute(mart_sql).fetchone()[0]
