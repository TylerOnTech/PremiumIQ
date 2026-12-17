"""Chart conventions shared by every page.

Series colours are the validated reference categorical slots, used in fixed order
(slot 1 blue, slot 2 orange, slot 3 aqua). Interface chrome uses the navy/slate/teal
brand colours. Status colours are reserved for PASS / EXPLAINED / FAIL style states
and always appear with a text label.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

NAVY = "#1b2a41"
SLATE = "#5b6b82"
TEAL = "#0f766e"
GRID = "#e6e9ef"
SURFACE = "#ffffff"

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
# Sequential blue ramp (ordinal use starts at step 250).
BLUE_ORDINAL = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
STATUS_ICON = {"good": "✓", "warning": "!", "serious": "!!", "critical": "✕"}

CHECK_STATUS = {"PASS": "good", "EXPLAINED": "warning", "FAIL": "critical"}
SEVERITY_STATUS = {"LOW": "good", "MEDIUM": "warning", "HIGH": "serious", "CRITICAL": "critical"}
PERIOD_STATUS = {
    "CLOSED": "good",
    "READY_FOR_REVIEW": "good",
    "OPEN": "warning",
    "EXCEPTIONS_OUTSTANDING": "critical",
}


def status_label(value: str, mapping: dict[str, str]) -> str:
    level = mapping.get(value, "warning")
    return f"{STATUS_ICON[level]} {value.replace('_', ' ').title()}"


def base_layout(
    fig: go.Figure, title: str, y_title: str = "", money: bool = True, height: int = 360
) -> go.Figure:
    fig.update_layout(
        title={
            "text": title,
            "font": {"size": 15, "color": NAVY},
            "x": 0,
            "xanchor": "left",
            "y": 0.98,
            "yanchor": "top",
            "yref": "container",
        },
        height=height,
        margin={"l": 8, "r": 8, "t": 84, "b": 8},
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"color": SLATE, "size": 12},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "left",
            "x": 0,
            "title": None,
        },
        hoverlabel={"bgcolor": "#ffffff", "font": {"color": NAVY}},
        barcornerradius=4,
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, ticks="outside", tickcolor=GRID)
    fig.update_yaxes(
        gridcolor=GRID,
        zerolinecolor="#c9ced8",
        title=y_title,
        tickprefix="$" if money else "",
        tickformat="~s" if money else ",",
    )
    return fig


def line_chart(
    df: pd.DataFrame,
    x: str,
    series: dict[str, str],
    title: str,
    money: bool = True,
    label_ends: bool = False,
) -> go.Figure:
    """One line per column in ``series`` ({column: display name}), slots in order."""
    fig = go.Figure()
    for i, (column, name) in enumerate(series.items()):
        fig.add_trace(
            go.Scatter(
                x=df[x],
                y=df[column],
                name=name,
                mode="lines",
                line={"width": 2, "color": SERIES[i]},
                hovertemplate=f"{name}: "
                + ("$%{y:,.2f}" if money else "%{y:,}")
                + "<extra></extra>",
            )
        )
        if label_ends and len(df):
            fig.add_annotation(
                x=df[x].iloc[-1],
                y=df[column].iloc[-1],
                text=name,
                showarrow=False,
                xanchor="left",
                xshift=6,
                font={"color": NAVY, "size": 11},
            )
    base_layout(fig, title, money=money)
    fig.update_layout(hovermode="x unified")
    if label_ends:
        fig.update_layout(margin={"r": 110})
    return fig


def show(fig: go.Figure, data: pd.DataFrame | None = None, key: str = "") -> None:
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
    if data is not None:
        data = dates_as_text(data)
        with st.expander("Table view"):
            st.dataframe(data, width="stretch", hide_index=True)
            st.download_button(
                "Download CSV",
                data.to_csv(index=False).encode(),
                file_name=f"{key or 'premiumiq'}.csv",
                mime="text/csv",
                key=key,
            )


def dates_as_text(df: pd.DataFrame) -> pd.DataFrame:
    """Show date columns as YYYY-MM-DD (or YYYY-MM for month columns) in tables."""
    out = df.copy()
    for column in out.columns:
        if column.endswith(("_month", "_period")) or column in {"period"}:
            converted = pd.to_datetime(out[column], errors="coerce")
            if converted.notna().any():
                out[column] = converted.dt.strftime("%Y-%m")
        elif pd.api.types.is_datetime64_any_dtype(out[column]):
            out[column] = out[column].dt.strftime("%Y-%m-%d")
    return out
