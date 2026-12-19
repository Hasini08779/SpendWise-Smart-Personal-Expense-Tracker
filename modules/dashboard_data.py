"""User-scoped data queries for the Flask FinSight dashboard."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from mysql.connector import Error as MySQLError

from modules.database import DatabaseConnectionError, db_connection


def _amount(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def get_user_dashboard_data(
    user_id: int,
    selected_month_start: date | None = None,
) -> Dict[str, Any]:
    """Fetch user-scoped dashboard aggregates for the selected month."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise ValueError("A valid authenticated user is required.")
    if selected_month_start is not None and not isinstance(selected_month_start, date):
        raise ValueError("selected_month_start must be a date.")

    today = date.today()
    month_start = (selected_month_start or today).replace(day=1)
    next_month_start = _next_month(month_start)
    if month_start.month == 1:
        previous_month_start = month_start.replace(year=month_start.year - 1, month=12)
    else:
        previous_month_start = month_start.replace(month=month_start.month - 1)
    previous_month_end = month_start
    six_month_start = month_start
    for _ in range(5):
        six_month_start = (
            six_month_start.replace(year=six_month_start.year - 1, month=12)
            if six_month_start.month == 1
            else six_month_start.replace(month=six_month_start.month - 1)
        )

    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT ROUND(COALESCE(SUM(amount), 0), 2), COUNT(*)
                    FROM expenses
                    WHERE user_id = %s
                    """,
                    (user_id,),
                )
                total_row = cursor.fetchone() or (0, 0)

                cursor.execute(
                    """
                    SELECT ROUND(COALESCE(SUM(amount), 0), 2), COUNT(*)
                    FROM expenses
                    WHERE user_id = %s AND date >= %s AND date < %s
                    """,
                    (user_id, month_start, next_month_start),
                )
                month_row = cursor.fetchone() or (0, 0)

                cursor.execute(
                    """
                    SELECT ROUND(COALESCE(SUM(amount), 0), 2)
                    FROM expenses
                    WHERE user_id = %s AND date >= %s AND date < %s
                    """,
                    (user_id, previous_month_start, previous_month_end),
                )
                previous_row = cursor.fetchone() or (0,)

                cursor.execute(
                    """
                    SELECT DATE_FORMAT(date, '%Y-%m') AS month_key,
                           ROUND(SUM(amount), 2) AS total_amount,
                           COUNT(*) AS transaction_count
                    FROM expenses
                    WHERE user_id = %s AND date >= %s AND date < %s
                    GROUP BY DATE_FORMAT(date, '%Y-%m')
                    ORDER BY month_key
                    """,
                    (user_id, six_month_start, next_month_start),
                )
                monthly_rows = cursor.fetchall()

                cursor.execute(
                    """
                    SELECT category, ROUND(SUM(amount), 2) AS total_amount, COUNT(*) AS tx_count
                    FROM expenses
                    WHERE user_id = %s AND date >= %s AND date < %s
                    GROUP BY category
                    ORDER BY total_amount DESC, category ASC
                    """,
                    (user_id, month_start, next_month_start),
                )
                category_rows = cursor.fetchall()

                cursor.execute(
                    """
                    SELECT e.payment_method, ROUND(SUM(e.amount), 2) AS total_amount,
                           COUNT(*) AS tx_count, pm.is_digital
                    FROM expenses e
                    LEFT JOIN payment_methods pm ON pm.method_name = e.payment_method
                    WHERE e.user_id = %s AND e.date >= %s AND e.date < %s
                    GROUP BY e.payment_method, pm.is_digital
                    ORDER BY total_amount DESC, e.payment_method ASC
                    """,
                    (user_id, month_start, next_month_start),
                )
                payment_rows = cursor.fetchall()

                weekly_rows = []
                if selected_month_start is not None:
                    cursor.execute(
                        """
                        SELECT DATE_FORMAT(date, '%Y-%m') AS month_key,
                               LEAST(3, FLOOR((DAYOFMONTH(date) - 1) / 7)) AS week_index,
                               ROUND(SUM(amount), 2) AS total_amount
                        FROM expenses
                        WHERE user_id = %s AND date >= %s AND date < %s
                        GROUP BY DATE_FORMAT(date, '%Y-%m'),
                                 LEAST(3, FLOOR((DAYOFMONTH(date) - 1) / 7))
                        ORDER BY month_key, week_index
                        """,
                        (user_id, previous_month_start, next_month_start),
                    )
                    weekly_rows = cursor.fetchall()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise RuntimeError(f"Unable to load dashboard data: {exc.msg}") from exc

    monthly_by_key = {
        str(row[0]): {"total": _amount(row[1]), "count": int(row[2])}
        for row in monthly_rows
    }
    month_keys = _six_month_keys(month_start)
    monthly = [
        {
            "key": key,
            "label": date.fromisoformat(f"{key}-01").strftime("%b"),
            "total": monthly_by_key.get(key, {}).get("total", 0.0),
            "count": monthly_by_key.get(key, {}).get("count", 0),
        }
        for key in month_keys
    ]

    categories: List[Dict[str, Any]] = [
        {"name": str(row[0]), "total": _amount(row[1]), "count": int(row[2])}
        for row in category_rows
    ]
    payments: List[Dict[str, Any]] = [
        {
            "name": str(row[0]),
            "total": _amount(row[1]),
            "count": int(row[2]),
            "digital": bool(row[3]) if row[3] is not None else False,
        }
        for row in payment_rows
    ]
    weekly_by_month = {
        (str(row[0]), int(row[1])): _amount(row[2])
        for row in weekly_rows
    }
    current_key = month_start.strftime("%Y-%m")
    previous_key = previous_month_start.strftime("%Y-%m")
    weekly_comparison = [
        {
            "label": f"Week {index + 1}",
            "this_month": weekly_by_month.get((current_key, index), 0.0),
            "last_month": weekly_by_month.get((previous_key, index), 0.0),
        }
        for index in range(4)
    ]

    return {
        "total_expenses": _amount(total_row[0]),
        "total_transactions": int(total_row[1] or 0),
        "month_expenses": _amount(month_row[0]),
        "month_transactions": int(month_row[1] or 0),
        "previous_month_expenses": _amount(previous_row[0]),
        "monthly": monthly,
        "weekly_comparison": weekly_comparison,
        "categories": categories,
        "payments": payments,
        "month_start": month_start,
        "next_month": next_month_start,
        "month_label": month_start.strftime("%B %Y"),
        "previous_month_label": previous_month_start.strftime("%B %Y"),
        "today": today,
    }


def _next_month(month_start: date) -> date:
    if month_start.month == 12:
        return date(month_start.year + 1, 1, 1)
    return date(month_start.year, month_start.month + 1, 1)


def _six_month_keys(month_start: date) -> List[str]:
    cursor = month_start
    keys = [cursor.strftime("%Y-%m")]
    for _ in range(5):
        cursor = (
            cursor.replace(year=cursor.year - 1, month=12)
            if cursor.month == 1
            else cursor.replace(month=cursor.month - 1)
        )
        keys.append(cursor.strftime("%Y-%m"))
    return list(reversed(keys))
