"""Read-only access to the PremiumIQ marts in the local DuckDB warehouse."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("PREMIUMIQ_DUCKDB_PATH", REPO_ROOT / "data" / "premiumiq.duckdb"))
MARTS = "main_marts"


class WarehouseUnavailable(RuntimeError):
    pass


@st.cache_data(ttl=300, show_spinner=False)
def query(sql: str) -> pd.DataFrame:
    if not DB_PATH.exists():
        raise WarehouseUnavailable(f"No DuckDB warehouse at {DB_PATH}. Run `make demo` first.")
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        return con.execute(sql).df()
    except duckdb.CatalogException as exc:
        raise WarehouseUnavailable("The dbt models have not been built. Run `make build`.") from exc
    finally:
        con.close()


def mart(name: str, where: str = "", order: str = "") -> pd.DataFrame:
    sql = f"select * from {MARTS}.{name}"
    if where:
        sql += f" where {where}"
    if order:
        sql += f" order by {order}"
    return query(sql)


@st.cache_data(ttl=300, show_spinner=False)
def data_source() -> dict:
    """Describe what is loaded: dataset variant (from the load audit), batch and as-of."""
    info = {"path": str(DB_PATH), "variant": "unknown", "batch_id": None, "loaded_at": None}
    try:
        audit = query("""
            select source_path, batch_id, loaded_at from raw._load_audit
            where table_name = 'raw_policy_transactions' and status = 'LOADED'
            order by loaded_at desc limit 1
        """)
    except (WarehouseUnavailable, duckdb.Error):
        return info
    if not audit.empty:
        row = audit.iloc[0]
        parts = Path(row["source_path"]).parts
        info["variant"] = next((p for p in parts if p in {"clean", "defects"}), "unknown")
        info["batch_id"] = row["batch_id"]
        info["loaded_at"] = row["loaded_at"]
    periods = query(
        f"select max(accounting_period) as last_period from {MARTS}.mart_month_end_close"
    )
    info["last_period"] = periods.iloc[0]["last_period"]
    return info


def money(value: float | None, digits: int = 0) -> str:
    if value is None or pd.isna(value):
        return "-"
    value = float(value)
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1_000_000:
        return f"{sign}${value / 1_000_000:,.{max(digits, 2)}f}M"
    if value >= 10_000:
        return f"{sign}${value / 1_000:,.{max(digits, 1)}f}K"
    return f"{sign}${value:,.{digits if digits else 2}f}"
