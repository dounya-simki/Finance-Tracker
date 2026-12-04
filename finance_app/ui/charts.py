"""Interactive Plotly charts styled for the light dashboard."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from finance_app.config import CATEGORY_COLORS

BASE_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Segoe UI, sans-serif", color="#526176", size=14),
    margin=dict(l=12, r=12, t=28, b=12),
    hovermode="x unified",
    hoverlabel=dict(
        bgcolor="#FFFFFF",
        bordercolor="rgba(148,163,184,0.3)",
        font=dict(color="#17243B", size=14),
    ),
)


def cashflow_bar_line_chart(monthly_df: pd.DataFrame, currency: str = "$") -> go.Figure:
    """Grouped Income vs Expense bars with Net Cashflow spline overlay."""
    fig = go.Figure()
    if monthly_df.empty:
        fig.update_layout(**BASE_LAYOUT, height=340)
        return fig

    fig.add_trace(
        go.Bar(
            x=monthly_df["month"],
            y=monthly_df["income"],
            name="Income",
            marker_color="#10B981",
            marker_line_width=0,
            opacity=0.92,
            hovertemplate=f"Income: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            x=monthly_df["month"],
            y=monthly_df["expenses"],
            name="Expenses",
            marker_color="#F43F5E",
            marker_line_width=0,
            opacity=0.9,
            hovertemplate=f"Expenses: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=monthly_df["month"],
            y=monthly_df["net"],
            name="Net Cashflow",
            mode="lines+markers",
            line=dict(color="#38BDF8", width=3, shape="spline"),
            marker=dict(size=7, color="#0284C7", line=dict(width=1.5, color="#FFFFFF")),
            hovertemplate=f"Net: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )

    fig.update_layout(
        **BASE_LAYOUT,
        height=350,
        barmode="group",
        bargap=0.25,
        bargroupgap=0.08,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            bgcolor="rgba(0,0,0,0)",
        ),
        xaxis=dict(showgrid=False, linecolor="rgba(148,163,184,0.2)"),
        yaxis=dict(
            showgrid=True,
            gridcolor="rgba(148,163,184,0.1)",
            zerolinecolor="rgba(148,163,184,0.25)",
            tickprefix=currency,
        ),
    )
    return fig


def category_donut_chart(
    breakdown_df: pd.DataFrame, currency: str = "$"
) -> go.Figure:
    """Hollow donut chart of spending by category with total center annotation."""
    fig = go.Figure()
    if breakdown_df.empty:
        fig.update_layout(**BASE_LAYOUT, height=350)
        return fig

    colors = [CATEGORY_COLORS.get(cat, "#64748B") for cat in breakdown_df["category"]]
    total_val = float(breakdown_df["total"].sum())

    fig.add_trace(
        go.Pie(
            labels=breakdown_df["category"],
            values=breakdown_df["total"],
            hole=0.62,
            marker=dict(colors=colors, line=dict(color="#FFFFFF", width=2)),
            textinfo="percent",
            textposition="inside",
            insidetextorientation="horizontal",
            hovertemplate=(
                f"<b>%{{label}}</b><br>{currency}%{{value:,.2f}} (%{{percent}})<extra></extra>"
            ),
        )
    )

    layout_args = {k: v for k, v in BASE_LAYOUT.items() if k != "hovermode"}
    fig.update_layout(
        **layout_args,
        height=350,
        showlegend=True,
        legend=dict(
            orientation="v",
            yanchor="middle",
            y=0.5,
            xanchor="left",
            x=1.02,
            font=dict(size=14),
        ),
        annotations=[
            dict(
                text=f"<span style='font-size:14px;color:#526176'>Total</span><br><b>{currency}{total_val:,.0f}</b>",
                x=0.5,
                y=0.5,
                font=dict(size=16, color="#17243B"),
                showarrow=False,
            )
        ],
    )
    return fig


def daily_spend_area_chart(daily_df: pd.DataFrame, currency: str = "$") -> go.Figure:
    """Daily expenses area chart with 7-day rolling average trendline."""
    fig = go.Figure()
    if daily_df.empty:
        fig.update_layout(**BASE_LAYOUT, height=300)
        return fig

    fig.add_trace(
        go.Scatter(
            x=daily_df["tx_date"],
            y=daily_df["amount"],
            name="Daily Spend",
            mode="lines",
            line=dict(color="#F43F5E", width=1.6),
            fill="tozeroy",
            fillcolor="rgba(244, 63, 94, 0.14)",
            hovertemplate=f"Daily: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=daily_df["tx_date"],
            y=daily_df["rolling_avg"],
            name="7-Day Avg",
            mode="lines",
            line=dict(color="#A78BFA", width=2.5, shape="spline"),
            hovertemplate=f"7-Day Avg: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.update_layout(
        **BASE_LAYOUT,
        height=300,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
        xaxis=dict(showgrid=False, linecolor="rgba(148,163,184,0.2)"),
        yaxis=dict(
            showgrid=True,
            gridcolor="rgba(148,163,184,0.1)",
            tickprefix=currency,
        ),
    )
    return fig


def cumulative_net_chart(monthly_df: pd.DataFrame, currency: str = "$") -> go.Figure:
    """Area chart showing cumulative net savings progression across months."""
    fig = go.Figure()
    if monthly_df.empty:
        fig.update_layout(**BASE_LAYOUT, height=300)
        return fig

    fig.add_trace(
        go.Scatter(
            x=monthly_df["month"],
            y=monthly_df["cumulative_net"],
            name="Cumulative Net",
            mode="lines+markers",
            line=dict(color="#10B981", width=3, shape="spline"),
            marker=dict(size=7, color="#10B981"),
            fill="tozeroy",
            fillcolor="rgba(16, 185, 129, 0.14)",
            hovertemplate=f"Cumulative Net: {currency}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.update_layout(
        **BASE_LAYOUT,
        height=300,
        showlegend=False,
        xaxis=dict(showgrid=False, linecolor="rgba(148,163,184,0.2)"),
        yaxis=dict(
            showgrid=True,
            gridcolor="rgba(148,163,184,0.1)",
            tickprefix=currency,
        ),
    )
    return fig


def budget_comparison_chart(bva_df: pd.DataFrame, currency: str = "$") -> go.Figure:
    """Horizontal bar comparison of Budget Limit vs Actual Spend."""
    fig = go.Figure()
    if bva_df.empty:
        fig.update_layout(**BASE_LAYOUT, height=320)
        return fig

    ordered = bva_df.sort_values("spent", ascending=True)
    bar_colors = [
        "#F43F5E" if s == "Over Budget" else ("#F59E0B" if s == "Near Limit" else "#10B981")
        for s in ordered["status"]
    ]

    fig.add_trace(
        go.Bar(
            y=ordered["category"],
            x=ordered["monthly_limit"],
            name="Budget Limit",
            orientation="h",
            marker_color="rgba(148, 163, 184, 0.25)",
            hovertemplate=f"Limit: {currency}%{{x:,.2f}}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            y=ordered["category"],
            x=ordered["spent"],
            name="Actual Spent",
            orientation="h",
            marker_color=bar_colors,
            hovertemplate=f"Spent: {currency}%{{x:,.2f}}<extra></extra>",
        )
    )

    layout_args = {k: v for k, v in BASE_LAYOUT.items() if k != "hovermode"}
    fig.update_layout(
        **layout_args,
        hovermode="y unified",
        height=max(280, len(ordered) * 42 + 60),
        barmode="overlay",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
        xaxis=dict(
            showgrid=True,
            gridcolor="rgba(148,163,184,0.1)",
            tickprefix=currency,
        ),
        yaxis=dict(showgrid=False),
    )
    return fig
