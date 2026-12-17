"""PremiumIQ dashboard: month-end close, premium, billing, commissions, data quality.

Run with `make dashboard` (reads the local DuckDB warehouse, read-only).
All data shown is synthetic.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="PremiumIQ", layout="wide")

from charts import NAVY, SLATE  # noqa: E402
from data import WarehouseUnavailable, data_source  # noqa: E402
from views import billing, close, commissions, premium, quality  # noqa: E402

st.markdown(
    f"""<style>
    h1, h2, h3 {{ color: {NAVY}; }}
    [data-testid="stMetricLabel"] {{ color: {SLATE}; }}
    </style>""",
    unsafe_allow_html=True,
)

pages = [
    st.Page(close.render, title="Month-end close", default=True),
    st.Page(premium.render, title="Premium", url_path="premium"),
    st.Page(billing.render, title="Billing & receivables", url_path="billing"),
    st.Page(commissions.render, title="Commissions", url_path="commissions"),
    st.Page(quality.render, title="Data quality", url_path="quality"),
]
navigation = st.navigation(pages)

with st.sidebar:
    st.markdown(f"<h2 style='color:{NAVY};margin-bottom:0'>PremiumIQ</h2>", unsafe_allow_html=True)
    st.caption("Premium recognition & financial reconciliation")
    try:
        source = data_source()
        variant = {"clean": "Clean baseline", "defects": "Defects-injected"}.get(
            source["variant"], "Unknown dataset"
        )
        st.markdown(
            f"**Data source:** DuckDB (local)  \n**Dataset:** {variant}  \n"
            f"**Batch:** {source['batch_id']}  \n"
            f"**Latest period:** {str(source.get('last_period'))[:7]}"
        )
    except WarehouseUnavailable as exc:
        st.error(str(exc))
        st.stop()
    st.caption("All policies, customers, agencies and amounts are synthetic.")

try:
    navigation.run()
except WarehouseUnavailable as exc:
    st.error(str(exc))
