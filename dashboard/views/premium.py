"""Written, earned and unearned premium."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import SERIES, base_layout, dates_as_text, line_chart, show
from data import mart, money

COMPONENTS = {
    "new_business_written_premium": "New business",
    "renewal_written_premium": "Renewal",
    "endorsement_premium_adjustments": "Endorsements",
    "cancellation_return_premium": "Cancellations",
    "reinstatement_written_premium": "Reinstatements",
}


def render() -> None:
    st.header("Premium")
    premium = mart("mart_premium_monthly")
    filters = st.columns([2, 2, 3])
    perspective = filters[0].radio(
        "Perspective",
        ["ACCOUNTING_AS_OF", "EFFECTIVE_DATE"],
        horizontal=True,
        format_func=lambda p: "Accounting as-of" if p == "ACCOUNTING_AS_OF" else "Effective date",
        help="As-of: transactions count in the period they were booked; late items catch up "
        "in the next open period. Effective date: restated to the coverage month.",
    )
    products = sorted(premium["product_code"].unique())
    product = filters[1].selectbox("Product", ["All products", *products])
    states = sorted(premium["state_code"].unique())
    chosen_states = filters[2].multiselect("States", states, placeholder="All states")

    df = premium[premium["reporting_perspective"] == perspective]
    if product != "All products":
        df = df[df["product_code"] == product]
    if chosen_states:
        df = df[df["state_code"].isin(chosen_states)]
    monthly = (
        df.groupby("reporting_month", as_index=False)[
            ["net_written_premium", "earned_premium", "unearned_premium_reserve", *COMPONENTS]
        ]
        .sum()
        .sort_values("reporting_month")
    )
    monthly["reporting_month"] = pd.to_datetime(monthly["reporting_month"])

    last = monthly.iloc[-1] if len(monthly) else None
    cols = st.columns(3)
    cols[0].metric("Written, all periods", money(monthly["net_written_premium"].sum()))
    cols[1].metric("Earned, all periods", money(monthly["earned_premium"].sum()))
    cols[2].metric(
        "Unearned, latest month",
        money(last["unearned_premium_reserve"] if last is not None else None),
    )

    fig = line_chart(
        monthly,
        "reporting_month",
        {"net_written_premium": "Written", "earned_premium": "Earned"},
        "Written vs earned premium",
    )
    show(
        fig, monthly[["reporting_month", "net_written_premium", "earned_premium"]], "premium_trend"
    )

    fig = go.Figure()
    for i, (column, name) in enumerate(COMPONENTS.items()):
        fig.add_trace(
            go.Bar(
                x=monthly["reporting_month"],
                y=monthly[column],
                name=name,
                marker={"color": SERIES[i], "line": {"color": "#ffffff", "width": 1}},
                hovertemplate=f"{name}: $%{{y:,.2f}}<extra></extra>",
            )
        )
    base_layout(fig, "Written premium by transaction type")
    fig.update_layout(barmode="relative", hovermode="x unified")
    show(fig, monthly[["reporting_month", *COMPONENTS]], "premium_components")
    by_state = (
        df[df["reporting_month"] == df["reporting_month"].max()]
        .groupby("state_code", as_index=False)["unearned_premium_reserve"]
        .sum()
        .sort_values("unearned_premium_reserve")
    )
    fig = go.Figure(
        go.Bar(
            x=by_state["unearned_premium_reserve"],
            y=by_state["state_code"],
            orientation="h",
            marker={"color": SERIES[0]},
            hovertemplate="%{y}: $%{x:,.2f}<extra></extra>",
        )
    )
    base_layout(fig, "Unearned premium by state")
    fig.update_xaxes(tickprefix="$", tickformat="~s", showgrid=True, gridcolor="#e6e9ef")
    fig.update_yaxes(tickprefix="", tickformat="", showgrid=False)
    show(fig, by_state, "premium_upr_state")

    st.subheader("Unearned premium rollforward")
    roll = mart("mart_unearned_premium", where=f"reporting_perspective = '{perspective}'")
    if product != "All products":
        roll = roll[roll["product_code"] == product]
    if chosen_states:
        roll = roll[roll["state_code"].isin(chosen_states)]
    roll = (
        roll.groupby("reporting_month", as_index=False)[
            [
                "opening_unearned_premium",
                "net_written_premium",
                "earned_premium",
                "closing_unearned_premium",
                "rollforward_variance",
            ]
        ]
        .sum()
        .sort_values("reporting_month", ascending=False)
    )
    st.dataframe(dates_as_text(roll), width="stretch", hide_index=True)
    st.download_button(
        "Download CSV",
        roll.to_csv(index=False).encode(),
        file_name="unearned_rollforward.csv",
        mime="text/csv",
        key="roll_csv",
    )
