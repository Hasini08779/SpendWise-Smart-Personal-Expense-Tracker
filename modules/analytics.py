"""SQL-based expense analytics module querying MySQL directly.

Provides reusable analytical functions backed by parameterized MySQL 8.4
queries (no Pandas aggregations) returning structured dicts and DataFrames
ready for Streamlit and Plotly consumption.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from mysql.connector import Error as MySQLError
import pandas as pd

from modules.database import DatabaseConnectionError, db_connection


class AnalyticsQueryError(RuntimeError):
    """Raised when an analytical SQL query or its input parameters fail."""


def _to_float(value: Any) -> float:
    """Convert MySQL numeric/Decimal values safely to Python float."""
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _normalize_date_param(value: Optional[date | str], param_name: str) -> Optional[str]:
    """Validate and format an optional date filter as YYYY-MM-DD."""
    if value is None:
        return None
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text:
        return None
    try:
        return pd.to_datetime(text, format="%Y-%m-%d", errors="raise").strftime("%Y-%m-%d")
    except (ValueError, TypeError) as exc:
        raise AnalyticsQueryError(
            f"Invalid {param_name} '{value}': expected YYYY-MM-DD format."
        ) from exc


def _build_where_clause(
    table_alias: str = "",
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Tuple[str, List[Any]]:
    """Construct a parameterized SQL WHERE clause and parameter list."""
    prefix = f"{table_alias}." if table_alias else ""
    clauses: List[str] = []
    params: List[Any] = []

    norm_start = _normalize_date_param(start_date, "start_date")
    norm_end = _normalize_date_param(end_date, "end_date")
    if norm_start and norm_end and norm_start > norm_end:
        raise AnalyticsQueryError(
            f"Invalid date range: start_date ({norm_start}) cannot be after end_date ({norm_end})."
        )

    if norm_start is not None:
        clauses.append(f"{prefix}date >= %s")
        params.append(norm_start)

    if norm_end is not None:
        clauses.append(f"{prefix}date <= %s")
        params.append(norm_end)

    if categories is not None:
        clean_cats = [str(c).strip() for c in categories if str(c).strip()]
        if not clean_cats:
            clauses.append("1 = 0")
        else:
            placeholders = ", ".join(["%s"] * len(clean_cats))
            clauses.append(f"{prefix}category IN ({placeholders})")
            params.extend(clean_cats)

    if payment_methods is not None:
        clean_methods = [str(m).strip() for m in payment_methods if str(m).strip()]
        if not clean_methods:
            clauses.append("1 = 0")
        else:
            placeholders = ", ".join(["%s"] * len(clean_methods))
            clauses.append(f"{prefix}payment_method IN ({placeholders})")
            params.extend(clean_methods)

    if not clauses:
        return "", params
    return "WHERE " + " AND ".join(clauses), params


def _execute_query(sql: str, params: Sequence[Any] = ()) -> List[Tuple[Any, ...]]:
    """Execute a parameterized read-only SQL query and return fetched rows."""
    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(sql, tuple(params))
                return cursor.fetchall()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise AnalyticsQueryError(f"Analytical SQL query failed: {exc.msg}") from exc


def get_overall_summary(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Return total expenses, transaction count, average, and highest expense."""
    where_sql, params = _build_where_clause(
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            ROUND(COALESCE(SUM(amount), 0), 2) AS total_expenses,
            COUNT(*) AS total_transactions,
            ROUND(COALESCE(AVG(amount), 0), 2) AS average_expense,
            ROUND(COALESCE(MAX(amount), 0), 2) AS highest_expense
        FROM expenses
        {where_sql}
    """
    rows = _execute_query(sql, params)
    if not rows:
        return {
            "total_expenses": 0.0,
            "total_transactions": 0,
            "average_expense": 0.0,
            "highest_expense": 0.0,
        }

    total_exp, total_txns, avg_exp, max_exp = rows[0]
    return {
        "total_expenses": _to_float(total_exp),
        "total_transactions": int(total_txns or 0),
        "average_expense": _to_float(avg_exp),
        "highest_expense": _to_float(max_exp),
    }


def get_category_wise_spending(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return total amount, transaction count, average, and share per category."""
    columns = [
        "category",
        "category_type",
        "transaction_count",
        "total_amount",
        "average_amount",
        "share_pct",
    ]
    where_sql, params = _build_where_clause(
        table_alias="e",
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            e.category,
            c.category_type,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount,
            ROUND(AVG(e.amount), 2) AS average_amount,
            ROUND(SUM(e.amount) * 100.0 / SUM(SUM(e.amount)) OVER (), 2) AS share_pct
        FROM expenses e
        INNER JOIN categories c ON e.category = c.category_name
        {where_sql}
        GROUP BY e.category, c.category_type
        ORDER BY total_amount DESC, e.category ASC
    """
    rows = _execute_query(sql, params)
    if not rows:
        return pd.DataFrame(columns=columns)

    formatted = [
        (
            str(r[0]),
            str(r[1]),
            int(r[2]),
            _to_float(r[3]),
            _to_float(r[4]),
            _to_float(r[5]),
        )
        for r in rows
    ]
    return pd.DataFrame(formatted, columns=columns)


def get_monthly_spending(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return month-wise total expenses, transaction count, and average spend."""
    columns = [
        "month_key",
        "month_label",
        "transaction_count",
        "total_amount",
        "average_amount",
    ]
    where_sql, params = _build_where_clause(
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            DATE_FORMAT(date, '%Y-%m') AS month_key,
            MIN(DATE_FORMAT(date, '%b %Y')) AS month_label,
            COUNT(*) AS transaction_count,
            ROUND(SUM(amount), 2) AS total_amount,
            ROUND(AVG(amount), 2) AS average_amount
        FROM expenses
        {where_sql}
        GROUP BY DATE_FORMAT(date, '%Y-%m')
        ORDER BY month_key ASC
    """
    rows = _execute_query(sql, params)
    if not rows:
        return pd.DataFrame(columns=columns)

    formatted = [
        (
            str(r[0]),
            str(r[1]),
            int(r[2]),
            _to_float(r[3]),
            _to_float(r[4]),
        )
        for r in rows
    ]
    return pd.DataFrame(formatted, columns=columns)


def get_payment_method_analysis(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return spending, transaction count, average, and share per payment method."""
    columns = [
        "payment_method",
        "is_digital",
        "transaction_count",
        "total_amount",
        "average_amount",
        "share_pct",
    ]
    where_sql, params = _build_where_clause(
        table_alias="e",
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            e.payment_method,
            pm.is_digital,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount,
            ROUND(AVG(e.amount), 2) AS average_amount,
            ROUND(SUM(e.amount) * 100.0 / SUM(SUM(e.amount)) OVER (), 2) AS share_pct
        FROM expenses e
        INNER JOIN payment_methods pm ON e.payment_method = pm.method_name
        {where_sql}
        GROUP BY e.payment_method, pm.is_digital
        ORDER BY total_amount DESC, e.payment_method ASC
    """
    rows = _execute_query(sql, params)
    if not rows:
        return pd.DataFrame(columns=columns)

    formatted = [
        (
            str(r[0]),
            bool(r[1]),
            int(r[2]),
            _to_float(r[3]),
            _to_float(r[4]),
            _to_float(r[5]),
        )
        for r in rows
    ]
    return pd.DataFrame(formatted, columns=columns)


def get_top_expenses(
    limit: int = 10,
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return the top highest-value expense transactions ordered descending."""
    if not isinstance(limit, int) or limit < 1:
        raise AnalyticsQueryError(f"limit must be a positive integer, got {limit!r}.")

    columns = [
        "transaction_id",
        "date",
        "category",
        "description",
        "payment_method",
        "amount",
        "merchant",
    ]
    where_sql, params = _build_where_clause(
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            transaction_id,
            DATE_FORMAT(date, '%Y-%m-%d') AS date,
            category,
            description,
            payment_method,
            ROUND(amount, 2) AS amount,
            merchant
        FROM expenses
        {where_sql}
        ORDER BY amount DESC, date DESC, transaction_id ASC
        LIMIT %s
    """
    rows = _execute_query(sql, [*params, limit])
    if not rows:
        return pd.DataFrame(columns=columns)

    formatted = [
        (
            str(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            str(r[4]),
            _to_float(r[5]),
            str(r[6]),
        )
        for r in rows
    ]
    return pd.DataFrame(formatted, columns=columns)


def get_essential_vs_discretionary(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Return spending grouped by category_type (Essential vs. Discretionary)."""
    columns = [
        "category_type",
        "transaction_count",
        "total_amount",
        "average_amount",
        "share_pct",
    ]
    where_sql, params = _build_where_clause(
        table_alias="e",
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        SELECT
            c.category_type,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount,
            ROUND(AVG(e.amount), 2) AS average_amount,
            ROUND(SUM(e.amount) * 100.0 / SUM(SUM(e.amount)) OVER (), 2) AS share_pct
        FROM expenses e
        INNER JOIN categories c ON e.category = c.category_name
        {where_sql}
        GROUP BY c.category_type
        ORDER BY total_amount DESC, c.category_type ASC
    """
    rows = _execute_query(sql, params)
    if not rows:
        return pd.DataFrame(columns=columns)

    formatted = [
        (
            str(r[0]),
            int(r[1]),
            _to_float(r[2]),
            _to_float(r[3]),
            _to_float(r[4]),
        )
        for r in rows
    ]
    return pd.DataFrame(formatted, columns=columns)
