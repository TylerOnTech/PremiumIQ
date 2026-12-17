"""Commission reconciliation."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import SERIES, base_layout, dates_as_text, line_chart, show
from data import mart, money


def render() -> None:
    st.header("Commissions")
    st.caption(
        "Expected commission = written premium × the scheduled rate in force at the term "
        "effective date. Rates are synthetic modelling assumptions."
    )
    recon = mart("mart_commission_reconciliation")
    products = sorted(recon["product_code"].dropna().unique())
    product = st.selectbox("Product", ["All products", *products])
    if product != "All products":
        recon = recon[recon["product_code"] == product]

    cols = st.columns(2) + st.columns(2)
    cols[0].metric("Expected commission", money(recon["expected_commission_amount"].sum()))
    cols[1].metric("Recorded commission", money(recon["recorded_commission_amount"].sum()))
    cols[2].metric("Net variance", money(recon["commission_variance_amount"].sum()))
    cols[3].metric("Unreconciled transactions", f"{int((~recon['is_reconciled']).sum()):,}")

    monthly = (
        recon.groupby("accounting_period", as_index=False)[
            ["expected_commission_amount", "recorded_commission_amount"]
        ]
        .sum()
        .sort_values("accounting_period")
    )
    monthly["accounting_period"] = pd.to_datetime(monthly["accounting_period"])
    fig = line_chart(
        monthly,
        "accounting_period",
        {"expected_commission_amount": "Expected", "recorded_commission_amount": "Recorded"},
        "Expected vs recorded commission",
    )
    show(fig, monthly, "commission_trend")
    status = (
        recon[recon["reconciliation_status"] != "MATCHED"]
        .groupby("reconciliation_status", as_index=False)
        .agg(
            transactions=("policy_transaction_id", "count"),
            abs_variance=("absolute_commission_variance_amount", "sum"),
        )
        .sort_values("transactions")
    )
    fig = go.Figure(
        go.Bar(
            x=status["transactions"],
            y=status["reconciliation_status"],
            orientation="h",
            marker={"color": SERIES[0]},
            customdata=status["abs_variance"],
            hovertemplate=(
                "%{y}: %{x:,} transactions<br>|variance| $%{customdata:,.2f}<extra></extra>"
            ),
        )
    )
    base_layout(fig, "Transactions not matched, by reconciliation status", money=False, height=300)
    fig.update_xaxes(showgrid=True, gridcolor="#e6e9ef", title="transactions")
    fig.update_yaxes(showgrid=False, tickformat="")
    show(fig, status, "commission_status")

    st.subheader("Agencies with the largest unreconciled variance")
    agencies = (
        recon[~recon["is_reconciled"]]
        .groupby(["agency_id", "agency_name"], as_index=False)
        .agg(
            exceptions=("policy_transaction_id", "count"),
            net_variance=("commission_variance_amount", "sum"),
            abs_variance=("absolute_commission_variance_amount", "sum"),
        )
        .sort_values("abs_variance", ascending=False)
        .head(50)
    )
    st.dataframe(dates_as_text(agencies), width="stretch", hide_index=True)
    st.download_button(
        "Download CSV",
        agencies.to_csv(index=False).encode(),
        file_name="agency_commission_variance.csv",
        mime="text/csv",
        key="agency_csv",
    )
