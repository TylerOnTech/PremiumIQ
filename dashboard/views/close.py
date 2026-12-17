"""Month-end close overview."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import PERIOD_STATUS, SERIES, base_layout, dates_as_text, line_chart, show, status_label
from data import mart, money


def render() -> None:
    st.header("Month-end close")
    st.caption("Accounting as-of perspective, all products and states. Close status is simulated.")
    close = mart("mart_month_end_close", order="accounting_period")
    if close.empty:
        st.info("No accounting periods in the warehouse.")
        return
    close["period"] = pd.to_datetime(close["accounting_period"])
    labels = close["period"].dt.strftime("%b %Y").tolist()
    choice = st.selectbox("Accounting period", labels, index=len(labels) - 1)
    row = close.iloc[labels.index(choice)]

    cols = st.columns(3)
    cols[0].metric("Net written", money(row["net_written_premium"]))
    cols[1].metric("Earned", money(row["earned_premium"]))
    cols[2].metric("Unearned (closing)", money(row["closing_unearned_premium"]))
    cols = st.columns(3)
    cols[0].metric("Net cash received", money(row["net_cash_received"]))
    cols[1].metric("Receivables", money(row["outstanding_receivables"]))
    cols[2].metric("Billed", money(row["billed_premium"]))

    cols = st.columns(4)
    cols[0].markdown(f"**Status**  \n{status_label(row['period_status'], PERIOD_STATUS)}")
    cols[1].markdown(
        f"**Failed reconciliation checks**  \n{int(row['failed_reconciliation_checks']):,}"
    )
    cols[2].markdown(
        f"**Unresolved critical exceptions**  \n{int(row['unresolved_critical_exceptions']):,}"
    )
    cols[3].markdown(
        f"**Quarantined written premium**  \n{money(row['quarantined_written_premium'])}"
    )

    st.divider()
    left, right = st.columns(2)
    with left:
        fig = line_chart(
            close,
            "period",
            {"net_written_premium": "Written", "earned_premium": "Earned"},
            "Written vs earned premium",
        )
        show(
            fig,
            close[["accounting_period", "net_written_premium", "earned_premium"]],
            "close_premium",
        )
    with right:
        fig = go.Figure(
            go.Scatter(
                x=close["period"],
                y=close["closing_unearned_premium"],
                mode="lines",
                line={"width": 2, "color": SERIES[0]},
                name="Unearned premium reserve",
                hovertemplate="UPR: $%{y:,.2f}<extra></extra>",
            )
        )
        base_layout(fig, "Unearned premium reserve")
        fig.update_layout(hovermode="x unified", showlegend=False)
        show(
            fig,
            close[
                [
                    "accounting_period",
                    "opening_unearned_premium",
                    "net_written_premium",
                    "earned_premium",
                    "closing_unearned_premium",
                    "unearned_rollforward_variance",
                ]
            ],
            "close_upr",
        )

    st.subheader("Close checklist by period")
    table = close.assign(
        status=close["period_status"].map(lambda s: status_label(s, PERIOD_STATUS)),
        period=close["period"].dt.strftime("%Y-%m"),
    )[
        [
            "period",
            "status",
            "data_completeness_status",
            "reconciliation_checks",
            "failed_reconciliation_checks",
            "unresolved_critical_exceptions",
            "unresolved_exceptions",
            "net_written_premium",
            "earned_premium",
            "closing_unearned_premium",
            "unearned_rollforward_variance",
            "billed_premium",
            "net_cash_received",
            "expected_commissions",
            "recorded_commissions",
        ]
    ].iloc[::-1]
    st.dataframe(dates_as_text(table), width="stretch", hide_index=True)
    st.download_button(
        "Download CSV",
        table.to_csv(index=False).encode(),
        file_name="month_end_close.csv",
        mime="text/csv",
        key="close_csv",
    )
