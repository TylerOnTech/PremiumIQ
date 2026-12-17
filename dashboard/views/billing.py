"""Billing, cash and receivables."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import BLUE_ORDINAL, base_layout, dates_as_text, line_chart, show
from data import mart, money

BUCKETS = ["CURRENT", "1-30", "31-60", "61-90", "90+"]


def render() -> None:
    st.header("Billing, cash and receivables")
    receivables = mart("mart_premium_receivables")
    close = mart("mart_month_end_close", order="accounting_period")
    st.caption(
        "Receivable balances and aging at the data as-of date. Aging applies net cash to "
        "billings first-in first-out by due date."
    )

    cols = st.columns(2) + st.columns(2)
    cols[0].metric(
        "Outstanding receivables", money(receivables["outstanding_receivable_amount"].sum())
    )
    cols[1].metric("Past due", money(receivables["past_due_amount"].sum()))
    cols[2].metric("Customer credit balances", money(receivables["credit_balance_amount"].sum()))
    cols[3].metric(
        "Accounts with a balance due",
        f"{int((receivables['balance_status'] == 'RECEIVABLE').sum()):,}",
    )

    left, right = st.columns(2)
    with left:
        aging = (
            receivables[receivables["outstanding_receivable_amount"] > 0]
            .groupby("aging_bucket", as_index=False)
            .agg(
                accounts=("billing_account_id", "count"),
                receivable=("outstanding_receivable_amount", "sum"),
                past_due=("past_due_amount", "sum"),
            )
        )
        aging["aging_bucket"] = pd.Categorical(aging["aging_bucket"], BUCKETS, ordered=True)
        aging = aging.sort_values("aging_bucket")
        fig = go.Figure(
            go.Bar(
                x=aging["aging_bucket"].astype(str),
                y=aging["receivable"],
                marker={"color": BLUE_ORDINAL[: len(aging)]},
                customdata=aging["accounts"],
                hovertemplate="%{x} days: $%{y:,.2f}<br>%{customdata:,} accounts<extra></extra>",
            )
        )
        base_layout(fig, "Receivables by days past due")
        show(fig, aging, "receivables_aging")
    with right:
        close["period"] = pd.to_datetime(close["accounting_period"])
        fig = line_chart(
            close,
            "period",
            {"billed_premium": "Billed", "net_cash_received": "Net cash"},
            "Billed vs net cash",
        )
        show(
            fig,
            close[
                [
                    "accounting_period",
                    "billed_premium",
                    "gross_cash_receipts",
                    "refunds_paid",
                    "net_cash_received",
                    "unallocated_cash",
                ]
            ],
            "billing_cash",
        )

    st.subheader("Largest past-due accounts")
    top = (
        receivables[receivables["past_due_amount"] > 0]
        .sort_values("past_due_amount", ascending=False)[
            [
                "billing_account_id",
                "policy_id",
                "product_code",
                "state_code",
                "policy_status",
                "outstanding_receivable_amount",
                "past_due_amount",
                "days_past_due",
                "aging_bucket",
            ]
        ]
        .head(200)
    )
    st.dataframe(dates_as_text(top), width="stretch", hide_index=True)
    st.download_button(
        "Download CSV",
        top.to_csv(index=False).encode(),
        file_name="past_due_accounts.csv",
        mime="text/csv",
        key="past_due_csv",
    )

    st.subheader("Policy term billing reconciliation")
    recon = mart("mart_billing_reconciliation")
    counts = (
        recon["reconciliation_status"]
        .value_counts()
        .rename_axis("status")
        .reset_index(name="terms")
    )
    st.dataframe(dates_as_text(counts), hide_index=True)
