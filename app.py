"""Personal Expense Analytics and Spending Insights Platform — Main Dashboard.

Connects to MySQL via `modules.database` and delegates all analytical
aggregations directly to SQL queries in `modules.analytics`.
"""

from __future__ import annotations

from datetime import date
import html
from typing import Dict, List, Optional, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from modules.analytics import (
    AnalyticsQueryError,
    get_category_wise_spending,
    get_essential_vs_discretionary,
    get_monthly_spending,
    get_overall_summary,
    get_payment_method_analysis,
    get_top_expenses,
)
from modules.auth import init_auth_session, logout_user
from modules.auth_ui import render_fintech_auth_portal
from modules.database import DatabaseConnectionError, db_connection
from modules.ui_theme import inject_finsight_theme

PAGE_TITLE = "Personal Expense Analytics and Spending Insights Platform"

PALETTE_PRIMARY = [
    "#26B8A5",
    "#101C2C",
    "#4ED6C4",
    "#F5F7FA",
    "#1A7F73",
]

CATEGORY_TYPE_COLORS: Dict[str, str] = {
    "Essential": "#26B8A5",
    "Discretionary": "#F5F7FA",
}

PAYMENT_METHOD_COLORS: Dict[str, str] = {
    "UPI": "#26B8A5",
    "Credit Card": "#101C2C",
    "Debit Card": "#4ED6C4",
    "Cash": "#F5F7FA",
}


def format_inr(amount: float) -> str:
    """Format a numeric value in Indian Rupee (INR) comma notation."""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "₹0.00"

    negative = value < 0
    value = abs(value)
    integer_part, decimal_part = f"{value:.2f}".split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        remaining = integer_part[:-3]
        groups: List[str] = []
        while len(remaining) > 2:
            groups.append(remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.append(remaining)
        formatted_int = ",".join(reversed(groups)) + "," + last_three
    else:
        formatted_int = integer_part

    prefix = "-₹" if negative else "₹"
    return f"{prefix}{formatted_int}.{decimal_part}"


def _inject_custom_css() -> None:
    """Apply clean FinTech SaaS styling compatible with light and dark themes."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1400px;
        }
        .dashboard-header {
            padding: 1.25rem 1.5rem;
            border-radius: 14px;
            background: linear-gradient(135deg, rgba(38, 184, 165, 0.16), rgba(16, 28, 44, 0.96));
            border: 1px solid rgba(38, 184, 165, 0.28);
            margin-bottom: 1.25rem;
        }
        .dashboard-title {
            font-size: 1.85rem;
            font-weight: 700;
            margin: 0 0 0.25rem 0;
            letter-spacing: -0.02em;
        }
        .dashboard-subtitle {
            font-size: 0.95rem;
            opacity: 0.82;
            margin: 0;
        }
        .kpi-card {
            padding: 1.1rem 1.25rem;
            border-radius: 12px;
            background-color: var(--secondary-background-color);
            border: 1px solid rgba(38, 184, 165, 0.22);
            border-top: 3px solid var(--kpi-accent, #26B8A5);
            box-shadow: 0 2px 8px rgba(16, 28, 44, 0.16);
            height: 100%;
        }
        .kpi-label {
            font-size: 0.76rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            opacity: 0.72;
            margin-bottom: 0.4rem;
            word-break: normal;
        }
        .kpi-value {
            font-size: clamp(1.1rem, 1.7vw, 1.6rem);
            font-weight: 700;
            line-height: 1.25;
            margin-bottom: 0.25rem;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }
        .kpi-meta {
            font-size: 0.8rem;
            opacity: 0.72;
        }
        @media (max-width: 1100px) {
            [data-testid="stHorizontalBlock"] {
                flex-wrap: wrap !important;
            }
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                min-width: 220px !important;
                flex: 1 1 45% !important;
            }
        }
        .section-title {
            font-size: 1.05rem;
            font-weight: 600;
            margin-bottom: 0.15rem;
        }
        .section-caption {
            font-size: 0.82rem;
            opacity: 0.72;
            margin-bottom: 0.6rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _fetch_filter_metadata() -> Tuple[Optional[date], Optional[date], List[str], List[str]]:
    """Fetch date bounds, category names, and payment methods from MySQL."""
    with db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT MIN(date), MAX(date) FROM expenses")
            date_row = cursor.fetchone()
            min_date = date_row[0] if date_row and date_row[0] else None
            max_date = date_row[1] if date_row and date_row[1] else None

            cursor.execute("SELECT category_name FROM categories ORDER BY category_name ASC")
            categories = [str(row[0]) for row in cursor.fetchall()]

            cursor.execute("SELECT method_name FROM payment_methods ORDER BY method_name ASC")
            payment_methods = [str(row[0]) for row in cursor.fetchall()]
        finally:
            cursor.close()

    return min_date, max_date, categories, payment_methods


def _render_kpi_card(label: str, value: str, meta: str, accent: str) -> None:
    """Render a styled KPI metric card."""
    safe_label = html.escape(label)
    safe_value = html.escape(value)
    safe_meta = html.escape(meta)
    st.markdown(
        f"""
        <div class="kpi-card" style="--kpi-accent: {accent};">
            <div class="kpi-label">{safe_label}</div>
            <div class="kpi-value">{safe_value}</div>
            <div class="kpi-meta">{safe_meta}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _apply_common_chart_layout(fig: go.Figure, height: int = 360) -> go.Figure:
    """Apply consistent spacing, typography, and transparent background to charts."""
    fig.update_layout(
        height=height,
        margin=dict(l=16, r=16, t=24, b=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=12),
        hoverlabel=dict(font_size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.22,
            xanchor="center",
            x=0.5,
        ),
    )
    return fig


def _build_category_bar_chart(df: pd.DataFrame) -> go.Figure:
    """Build interactive category-wise spending bar chart."""
    ordered = df.sort_values("total_amount", ascending=True)
    max_total = float(ordered["total_amount"].max()) if not ordered.empty else 0.0
    x_upper = max_total * 1.28 if max_total > 0 else None
    fig = px.bar(
        ordered,
        x="total_amount",
        y="category",
        orientation="h",
        color="category",
        color_discrete_sequence=PALETTE_PRIMARY,
        text=[format_inr(v) for v in ordered["total_amount"]],
        custom_data=["transaction_count", "average_amount", "share_pct", "category_type"],
    )
    fig.update_traces(
        textposition="outside",
        cliponaxis=False,
        hovertemplate=(
            "<b>%{y}</b> (%{customdata[3]})<br>"
            "Total Spend: ₹%{x:,.2f}<br>"
            "Transactions: %{customdata[0]:,}<br>"
            "Avg Transaction: ₹%{customdata[1]:,.2f}<br>"
            "Share: %{customdata[2]:.2f}%<extra></extra>"
        ),
    )
    fig.update_layout(
        showlegend=False,
        xaxis_title="Total Spending (INR)",
        yaxis_title="",
        xaxis=dict(
            tickprefix="₹",
            range=[0, x_upper] if x_upper else None,
            gridcolor="rgba(38, 184, 165, 0.16)",
        ),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return _apply_common_chart_layout(fig, height=370)


def _build_monthly_trend_chart(df: pd.DataFrame) -> go.Figure:
    """Build interactive monthly spending trend line chart."""
    fig = px.line(
        df,
        x="month_label",
        y="total_amount",
        markers=True,
        custom_data=["transaction_count", "average_amount"],
    )
    fig.update_traces(
        line=dict(color="#26B8A5", width=3),
        marker=dict(size=8, color="#26B8A5", line=dict(width=2, color="#F5F7FA")),
        fill="tozeroy",
        fillcolor="rgba(38, 184, 165, 0.12)",
        hovertemplate=(
            "<b>%{x}</b><br>"
            "Total Spend: ₹%{y:,.2f}<br>"
            "Transactions: %{customdata[0]:,}<br>"
            "Avg Transaction: ₹%{customdata[1]:,.2f}<extra></extra>"
        ),
    )
    fig.update_layout(
        xaxis_title="Month",
        yaxis_title="Total Spending (INR)",
        xaxis=dict(showgrid=False),
        yaxis=dict(tickprefix="₹", gridcolor="rgba(38, 184, 165, 0.16)", rangemode="tozero"),
    )
    return _apply_common_chart_layout(fig, height=370)


def _build_payment_donut_chart(df: pd.DataFrame) -> go.Figure:
    """Build interactive payment-method distribution donut chart."""
    fig = px.pie(
        df,
        names="payment_method",
        values="total_amount",
        hole=0.56,
        color="payment_method",
        color_discrete_map=PAYMENT_METHOD_COLORS,
        custom_data=["transaction_count", "average_amount"],
    )
    fig.update_traces(
        textposition="inside",
        textinfo="percent",
        insidetextorientation="horizontal",
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Total Spend: ₹%{value:,.2f}<br>"
            "Share: %{percent}<br>"
            "Transactions: %{customdata[0]:,}<br>"
            "Avg Transaction: ₹%{customdata[1]:,.2f}<extra></extra>"
        ),
    )
    total_txns = int(df["transaction_count"].sum())
    fig.add_annotation(
        text=f"<b>{total_txns:,}</b><br>Txns",
        x=0.5,
        y=0.5,
        font_size=14,
        showarrow=False,
    )
    return _apply_common_chart_layout(fig, height=360)


def _build_essential_discretionary_pie(df: pd.DataFrame) -> go.Figure:
    """Build interactive Essential vs Discretionary spending pie chart."""
    fig = px.pie(
        df,
        names="category_type",
        values="total_amount",
        color="category_type",
        color_discrete_map=CATEGORY_TYPE_COLORS,
        custom_data=["transaction_count", "average_amount"],
    )
    fig.update_traces(
        textposition="inside",
        textinfo="percent+label",
        pull=[0.02] * len(df),
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Total Spend: ₹%{value:,.2f}<br>"
            "Share: %{percent}<br>"
            "Transactions: %{customdata[0]:,}<br>"
            "Avg Transaction: ₹%{customdata[1]:,.2f}<extra></extra>"
        ),
    )
    return _apply_common_chart_layout(fig, height=360)


def _handle_logout() -> None:
    """Clear auth state, sensitive input keys, and cached filter selections on logout."""
    for key in (
        "filter_date_range",
        "filter_categories",
        "filter_payment_methods",
        "login_password",
        "reg_password",
        "reg_confirm",
    ):
        st.session_state.pop(key, None)
    logout_user()


def _render_sidebar(
    current_user: Dict[str, object],
    min_date: Optional[date],
    max_date: Optional[date],
    all_categories: List[str],
    all_payment_methods: List[str],
) -> Tuple[Optional[date], Optional[date], List[str], List[str]]:
    """Render user account controls, sidebar filters, and return selected values."""
    with st.sidebar:
        st.markdown("## FinSight Analytics")
        st.caption("Connected to MySQL 8.4 • `expense_analytics`")

        with st.container(border=True):
            st.markdown(f"**{current_user.get('name', 'User')}**")
            st.caption(str(current_user.get("email", "")))
            if st.button("Logout", key="logout_button", width="stretch"):
                _handle_logout()
                st.rerun()

        st.divider()
        st.markdown("### Filter Transactions")

        if min_date and max_date:
            default_dates = (min_date, max_date)
        else:
            today = date.today()
            default_dates = (today, today)

        def _reset_filters() -> None:
            st.session_state["filter_date_range"] = default_dates
            st.session_state["filter_categories"] = list(all_categories)
            st.session_state["filter_payment_methods"] = list(all_payment_methods)

        if "filter_date_range" not in st.session_state:
            st.session_state["filter_date_range"] = default_dates
        if "filter_categories" not in st.session_state:
            st.session_state["filter_categories"] = list(all_categories)
        if "filter_payment_methods" not in st.session_state:
            st.session_state["filter_payment_methods"] = list(all_payment_methods)

        selected_dates = st.date_input(
            "Date Range",
            min_value=min_date,
            max_value=max_date,
            key="filter_date_range",
        )

        if isinstance(selected_dates, (tuple, list)):
            if len(selected_dates) == 2:
                start_date, end_date = selected_dates[0], selected_dates[1]
            elif len(selected_dates) == 1:
                start_date = end_date = selected_dates[0]
            else:
                start_date, end_date = min_date, max_date
        else:
            start_date = end_date = selected_dates

        selected_categories = st.multiselect(
            "Categories",
            options=all_categories,
            key="filter_categories",
            placeholder="Select one or more categories",
        )

        selected_payments = st.multiselect(
            "Payment Methods",
            options=all_payment_methods,
            key="filter_payment_methods",
            placeholder="Select one or more payment methods",
        )

        st.button(
            "Reset Filters",
            on_click=_reset_filters,
            width="stretch",
        )

        st.divider()
        st.caption(
            "Note: Dataset is synthetic INR transaction data created for educational purposes."
        )

    return start_date, end_date, selected_categories, selected_payments


def main() -> None:
    """Configure page, enforce authentication, query SQL analytics, and render dashboard."""
    st.set_page_config(
        page_title=PAGE_TITLE,
        page_icon="💳",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    init_auth_session()

    if not st.session_state.get("authenticated") or not st.session_state.get("current_user"):
        render_fintech_auth_portal()
        return

    _inject_custom_css()
    inject_finsight_theme()

    st.markdown(
        f"""
        <div class="dashboard-header">
            <div class="dashboard-title">{PAGE_TITLE}</div>
            <p class="dashboard-subtitle">
                Real-time SQL-powered expense insights, category breakdowns, payment behavior, and spending trends in INR (₹)
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    current_user = st.session_state["current_user"]

    try:
        min_date, max_date, all_categories, all_payment_methods = _fetch_filter_metadata()
    except DatabaseConnectionError as exc:
        st.error(
            f"Unable to connect to the MySQL database. {exc}\n\n"
            "Verify that MySQL 8.4 is running and environment variables "
            "(`DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`) are configured."
        )
        st.stop()
        return

    if min_date is None or max_date is None:
        st.warning("No expense records were found in the `expenses` table. Load data first to view analytics.")
        st.stop()
        return

    start_date, end_date, selected_categories, selected_payments = _render_sidebar(
        current_user,
        min_date,
        max_date,
        all_categories,
        all_payment_methods,
    )

    try:
        summary = get_overall_summary(
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
        category_df = get_category_wise_spending(
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
        monthly_df = get_monthly_spending(
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
        payment_df = get_payment_method_analysis(
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
        essential_df = get_essential_vs_discretionary(
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
        top_df = get_top_expenses(
            limit=10,
            start_date=start_date,
            end_date=end_date,
            categories=selected_categories,
            payment_methods=selected_payments,
        )
    except (DatabaseConnectionError, AnalyticsQueryError) as exc:
        st.error(f"Failed to load analytical metrics from MySQL: {exc}")
        st.stop()
        return

    # KPI Cards Section
    kpi_cols = st.columns(4, gap="medium")
    with kpi_cols[0]:
        _render_kpi_card(
            "Total Expenses",
            format_inr(summary["total_expenses"]),
            f"From {start_date} to {end_date}",
            "#2563EB",
        )
    with kpi_cols[1]:
        _render_kpi_card(
            "Total Transactions",
            f"{summary['total_transactions']:,}",
            f"{len(selected_categories)} categories • {len(selected_payments)} methods",
            "#10B981",
        )
    with kpi_cols[2]:
        _render_kpi_card(
            "Average Transaction",
            format_inr(summary["average_expense"]),
            "Mean spend per transaction",
            "#0EA5E9",
        )
    with kpi_cols[3]:
        _render_kpi_card(
            "Highest Transaction",
            format_inr(summary["highest_expense"]),
            "Maximum single-expense value",
            "#F59E0B",
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)

    if summary["total_transactions"] == 0:
        st.info(
            "No transactions match the currently selected filters. "
            "Adjust the date range, categories, or payment methods—or click **Reset Filters** in the sidebar."
        )
        return

    # Interactive Plotly Charts Grid — Row 1
    row1_col1, row1_col2 = st.columns(2, gap="medium")
    with row1_col1:
        with st.container(border=True):
            st.markdown('<div class="section-title">Category-wise Spending</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="section-caption">Total INR expenditure ranked across selected categories</div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(_build_category_bar_chart(category_df), width="stretch")

    with row1_col2:
        with st.container(border=True):
            st.markdown('<div class="section-title">Monthly Spending Trend</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="section-caption">Chronological monthly expenditure trajectory</div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(_build_monthly_trend_chart(monthly_df), width="stretch")

    # Interactive Plotly Charts Grid — Row 2
    row2_col1, row2_col2 = st.columns(2, gap="medium")
    with row2_col1:
        with st.container(border=True):
            st.markdown(
                '<div class="section-title">Payment Method Distribution</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div class="section-caption">Spend share across UPI, Cards, and Cash</div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(_build_payment_donut_chart(payment_df), width="stretch")

    with row2_col2:
        with st.container(border=True):
            st.markdown(
                '<div class="section-title">Essential vs Discretionary Spending</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div class="section-caption">Needs vs. lifestyle spend split from category classifications</div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(_build_essential_discretionary_pie(essential_df), width="stretch")

    # Top 10 Highest Transactions Table
    with st.container(border=True):
        st.markdown('<div class="section-title">Top 10 Highest Expenses</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-caption">Highest-value individual transactions matching active filters</div>',
            unsafe_allow_html=True,
        )
        display_df = top_df.rename(
            columns={
                "transaction_id": "Transaction ID",
                "date": "Date",
                "category": "Category",
                "description": "Description",
                "payment_method": "Payment Method",
                "amount": "Amount (₹)",
                "merchant": "Merchant",
            }
        )
        st.dataframe(
            display_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Amount (₹)": st.column_config.NumberColumn(
                    "Amount (₹)",
                    format="₹%.2f",
                ),
            },
        )


if __name__ == "__main__":
    main()
