"""Streamlit page for user-scoped expense management."""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Tuple

import pandas as pd
import streamlit as st

from modules.auth import init_auth_session
from modules.auth_ui import render_fintech_auth_portal
from modules.database import DatabaseConnectionError, db_connection
from modules.expense_manager import (
    ExpenseManagerError,
    ExpenseValidationError,
    add_expense,
    delete_expense,
    get_expense_by_id,
    get_expenses,
    update_expense,
)
from modules.ui_theme import inject_finsight_theme


PAGE_TITLE = "Expense Management"


def _fetch_reference_options() -> Tuple[List[str], List[str]]:
    """Fetch category and payment-method choices from MySQL."""
    with db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT category_name FROM categories ORDER BY category_name")
            categories = [str(row[0]) for row in cursor.fetchall()]
            cursor.execute("SELECT method_name FROM payment_methods ORDER BY method_name")
            payment_methods = [str(row[0]) for row in cursor.fetchall()]
        finally:
            cursor.close()
    return categories, payment_methods


def _render_add_expense(user_id: int, categories: List[str], payment_methods: List[str]) -> None:
    """Render the add-expense form and call the existing CRUD module."""
    st.subheader("Add Expense")

    if not categories or not payment_methods:
        st.warning("Category and payment-method reference data is unavailable.")
        return

    with st.form("add_expense_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            expense_date = st.date_input("Date", value=date.today(), key="add_expense_date")
            category = st.selectbox("Category", categories, key="add_expense_category")
            amount = st.number_input(
                "Amount (₹)", min_value=0.01, value=100.0, step=50.0,
                format="%.2f", key="add_expense_amount",
            )
        with col2:
            payment_method = st.selectbox(
                "Payment Method", payment_methods, key="add_expense_payment_method"
            )
            merchant = st.text_input("Merchant", max_chars=120, key="add_expense_merchant")
            description = st.text_input(
                "Description", max_chars=255, key="add_expense_description"
            )

        submitted = st.form_submit_button("Add Expense", width="stretch")

    if submitted:
        try:
            saved = add_expense(
                user_id=user_id,
                expense_date=expense_date,
                category=category,
                description=description,
                payment_method=payment_method,
                amount=amount,
                merchant=merchant,
            )
        except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
            st.error(str(exc))
            return

        st.success(f"Expense {saved['transaction_id']} added successfully.")
        st.rerun()


def _format_history(df: pd.DataFrame) -> pd.DataFrame:
    """Prepare a readable copy of expense history for display."""
    if df.empty:
        return df
    return df.rename(
        columns={
            "date": "Date",
            "category": "Category",
            "description": "Description",
            "payment_method": "Payment Method",
            "amount": "Amount (₹)",
            "merchant": "Merchant",
        }
    ).loc[:, [
        "Date", "Category", "Description", "Merchant",
        "Payment Method", "Amount (₹)",
    ]]


def _render_history(
    user_id: int,
    categories: List[str],
    payment_methods: List[str],
) -> None:
    """Render search, filters, history, edit, and delete controls."""
    st.subheader("Expense History")

    filter_col1, filter_col2 = st.columns([2, 1])
    with filter_col1:
        search_query = st.text_input(
            "Search", placeholder="Transaction ID, description, merchant, or category"
        )
    with filter_col2:
        selected_categories = st.multiselect(
            "Filter by category", options=categories
        )

    try:
        history = get_expenses(
            user_id=user_id,
            categories=selected_categories or None,
            search_query=search_query or None,
        )
    except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
        st.error(str(exc))
        return

    if history.empty:
        st.info("No expenses match the selected filters.")
        return

    display_history = _format_history(history)
    st.table(display_history.style.format({"Amount (₹)": "₹{:,.2f}"}))

    transaction_ids = history["transaction_id"].tolist()
    selected_id = st.selectbox("Select an expense to manage", transaction_ids)

    expense = get_expense_by_id(user_id, selected_id)
    if expense is None:
        st.warning("The selected expense is no longer available.")
        return

    edit_tab, delete_tab = st.tabs(["Edit", "Delete"])

    with edit_tab:
        expense_date_value = date.fromisoformat(str(expense["date"]))
        category_index = categories.index(expense["category"])
        payment_index = payment_methods.index(expense["payment_method"])

        with st.form("edit_expense_form"):
            edit_col1, edit_col2 = st.columns(2)
            with edit_col1:
                edited_date = st.date_input(
                    "Date", value=expense_date_value, key=f"edit_date_{selected_id}"
                )
                edited_category = st.selectbox(
                    "Category", categories, index=category_index,
                    key=f"edit_category_{selected_id}",
                )
                edited_amount = st.number_input(
                    "Amount (₹)", min_value=0.01,
                    value=float(expense["amount"]), step=50.0,
                    format="%.2f", key=f"edit_amount_{selected_id}",
                )
            with edit_col2:
                edited_payment = st.selectbox(
                    "Payment Method", payment_methods, index=payment_index,
                    key=f"edit_payment_{selected_id}",
                )
                edited_merchant = st.text_input(
                    "Merchant", value=str(expense["merchant"]), max_chars=120,
                    key=f"edit_merchant_{selected_id}",
                )
                edited_description = st.text_input(
                    "Description", value=str(expense["description"]), max_chars=255,
                    key=f"edit_description_{selected_id}",
                )

            edit_submitted = st.form_submit_button("Save Changes", width="stretch")

        if edit_submitted:
            try:
                updated = update_expense(
                    user_id=user_id,
                    transaction_id=selected_id,
                    expense_date=edited_date,
                    category=edited_category,
                    description=edited_description,
                    payment_method=edited_payment,
                    amount=edited_amount,
                    merchant=edited_merchant,
                )
            except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
                st.error(str(exc))
            else:
                st.success(f"Expense {updated['transaction_id']} updated successfully.")
                st.rerun()

    with delete_tab:
        st.caption(f"Delete expense **{selected_id}** for the logged-in account.")
        confirmed = st.checkbox("I confirm that I want to delete this expense", key=f"delete_confirm_{selected_id}")
        if st.button("Delete Expense", type="secondary", disabled=not confirmed):
            try:
                delete_expense(user_id=user_id, transaction_id=selected_id)
            except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
                st.error(str(exc))
            else:
                st.success("Expense deleted successfully.")
                st.rerun()


def main() -> None:
    """Configure and render the expense-management page."""
    st.set_page_config(page_title=f"{PAGE_TITLE} • FinSight", page_icon="💳", layout="wide")
    init_auth_session()
    inject_finsight_theme()

    if not st.session_state.get("authenticated") or not st.session_state.get("current_user"):
        render_fintech_auth_portal()
        st.stop()

    st.title(PAGE_TITLE)
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] h1 { font-size: 2rem !important; }
        [data-testid="stAppViewContainer"] h2 { font-size: 1.45rem !important; }
        [data-testid="stWidgetLabel"] p,
        [data-testid="stAppViewContainer"] label { font-size: 1rem !important; }
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-baseweb="select"] > div { min-height: 2.8rem; font-size: 1rem !important; }
        [data-testid="stButton"] button { min-height: 2.8rem; font-size: .98rem !important; }
        [data-testid="stTable"] { border: 1px solid rgba(184, 92, 131, .2); border-radius: 12px; overflow: hidden; }
        [data-testid="stTable"] table { width: 100%; }
        [data-testid="stTable"] thead th { font-size: .95rem !important; font-weight: 750 !important; }
        [data-testid="stTable"] tbody td { font-size: .95rem !important; padding-top: .8rem !important; padding-bottom: .8rem !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    current_user: Dict[str, object] = st.session_state["current_user"]
    user_id = int(current_user["user_id"])

    try:
        categories, payment_methods = _fetch_reference_options()
    except DatabaseConnectionError as exc:
        st.error(f"Unable to load expense reference data: {exc}")
        st.stop()

    add_tab, history_tab = st.tabs(["Add Expense", "View / Edit / Delete"])
    with add_tab:
        _render_add_expense(user_id, categories, payment_methods)
    with history_tab:
        _render_history(user_id, categories, payment_methods)


if __name__ == "__main__":
    main()
