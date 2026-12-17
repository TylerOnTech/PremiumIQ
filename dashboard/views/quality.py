"""Data quality and reconciliation exceptions."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import (
    CHECK_STATUS,
    SERIES,
    SEVERITY_STATUS,
    STATUS,
    base_layout,
    dates_as_text,
    show,
    status_label,
)
from data import mart, money, query

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


def render() -> None:
    st.header("Data quality and reconciliation")
    summary = mart("mart_financial_quality_summary")
    checks = summary.groupby("check_family", as_index=False)[
        [
            "total_checks",
            "passed_checks",
            "explained_checks",
            "failed_checks",
            "total_absolute_variance",
            "total_absolute_unexplained_variance",
        ]
    ].sum()
    checks["pass_rate"] = (checks["passed_checks"] / checks["total_checks"]).round(4)

    exceptions = query("""
        select rule_id, rule_name, severity, exception_class, blocks_trusted_reporting,
               source_system, source_table, source_record_id, business_key, policy_term_id,
               billing_account_id, agency_id, accounting_period, exception_description,
               observed_value, expected_condition, signed_variance, financial_impact,
               recommended_action, check_status, resolution_status
        from main_marts.mart_financial_quality_exceptions
    """)

    cols = st.columns(2) + st.columns(2)
    for col, severity in zip(cols, SEVERITIES, strict=True):
        count = int((exceptions["severity"] == severity).sum())
        col.metric(status_label(severity, SEVERITY_STATUS), f"{count:,}")

    by_rule = (
        exceptions.groupby(["rule_id", "rule_name", "severity"], as_index=False)
        .size()
        .rename(columns={"size": "exceptions"})
        .sort_values("exceptions")
    )
    fig = go.Figure()
    for severity in SEVERITIES:
        part = by_rule[by_rule["severity"] == severity]
        if part.empty:
            continue
        fig.add_trace(
            go.Bar(
                x=part["exceptions"],
                y=part["rule_id"],
                orientation="h",
                name=status_label(severity, SEVERITY_STATUS),
                marker={"color": STATUS[SEVERITY_STATUS[severity]]},
                customdata=part["rule_name"],
                hovertemplate="%{y} %{customdata}: %{x:,}<extra></extra>",
            )
        )
    base_layout(fig, "Exceptions by rule", money=False, height=max(360, 22 * len(by_rule)))
    fig.update_yaxes(showgrid=False, tickformat="", categoryorder="total ascending")
    fig.update_xaxes(showgrid=True, gridcolor="#e6e9ef")
    show(fig, by_rule, "exceptions_by_rule")
    left, right = st.columns([3, 2])
    with left:
        st.markdown("**Reconciliation checks**")
        table = checks.copy()
        table["result"] = [
            status_label("FAIL" if f else ("EXPLAINED" if e else "PASS"), CHECK_STATUS)
            for f, e in zip(table["failed_checks"], table["explained_checks"], strict=True)
        ]
        st.dataframe(
            table[
                [
                    "check_family",
                    "result",
                    "total_checks",
                    "passed_checks",
                    "explained_checks",
                    "failed_checks",
                    "pass_rate",
                    "total_absolute_unexplained_variance",
                ]
            ],
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "EXPLAINED: the variance is attributed to records already flagged. For earned "
            "and unearned premium controls the attribution is not quantified; see "
            "docs/reconciliation_rules.md."
        )
    with right:
        per_period = (
            summary.groupby("accounting_period", as_index=False)["failed_checks"]
            .sum()
            .sort_values("accounting_period")
        )
        per_period["accounting_period"] = pd.to_datetime(per_period["accounting_period"])
        fig = go.Figure(
            go.Bar(
                x=per_period["accounting_period"],
                y=per_period["failed_checks"],
                marker={"color": SERIES[0]},
                hovertemplate="%{x|%b %Y}: %{y:,} failed<extra></extra>",
            )
        )
        base_layout(fig, "Failed checks by accounting period", money=False, height=280)
        show(fig, per_period, "failed_by_period")

    st.subheader("Exception explorer")
    f = st.columns(4)
    sev = f[0].multiselect("Severity", SEVERITIES, placeholder="All")
    systems = f[1].multiselect(
        "Source system", sorted(exceptions["source_system"].dropna().unique()), placeholder="All"
    )
    rules = f[2].multiselect("Rule", sorted(exceptions["rule_id"].unique()), placeholder="All")
    search = f[3].text_input("Search key or record id")
    view = exceptions
    if sev:
        view = view[view["severity"].isin(sev)]
    if systems:
        view = view[view["source_system"].isin(systems)]
    if rules:
        view = view[view["rule_id"].isin(rules)]
    if search:
        mask = view["business_key"].fillna("").str.contains(search, case=False, regex=False) | view[
            "source_record_id"
        ].fillna("").str.contains(search, case=False, regex=False)
        view = view[mask]
    st.caption(
        f"{len(view):,} exceptions · financial impact {money(view['financial_impact'].sum())}"
    )
    st.dataframe(dates_as_text(view.head(5000)), width="stretch", hide_index=True)
    st.download_button(
        "Download filtered exceptions (CSV)",
        view.to_csv(index=False).encode(),
        file_name="financial_quality_exceptions.csv",
        mime="text/csv",
        key="exc_csv",
    )
