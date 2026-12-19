"""User-scoped monthly category budget management and SQL tracking.

Provides parameterized, transaction-safe operations against the MySQL
`budgets` table strictly isolated by `user_id`, and compares each user's
monthly category budgets against their own `expenses` via SQL aggregations.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Tuple

from mysql.connector import Error as MySQLError
import pandas as pd

from modules.database import DatabaseConnectionError, db_connection


class BudgetError(RuntimeError):
    """Base error for budget management operations."""


class BudgetValidationError(BudgetError):
    """Raised when budget input parameters fail validation."""


class DuplicateBudgetError(BudgetError):
    """Raised when attempting a strict insert for an existing user/category/month/year."""


class BudgetNotFoundError(BudgetError):
    """Raised when a budget record does not exist for the authenticated user."""


def _to_float(value: Any) -> float:
    """Safely convert MySQL numeric/Decimal values to float."""
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _validate_user_id(user_id: int) -> int:
    """Validate that user_id is a positive integer."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise BudgetValidationError("user_id must be a positive integer.")
    return user_id


def _validate_budget_id(budget_id: int) -> int:
    """Validate that budget_id is a positive integer."""
    if isinstance(budget_id, bool) or not isinstance(budget_id, int) or budget_id < 1:
        raise BudgetValidationError("budget_id must be a positive integer.")
    return budget_id


def _validate_month_year(month: int, year: int) -> Tuple[int, int]:
    """Validate integer month (1-12) and year (2000-2100)."""
    if isinstance(month, bool) or not isinstance(month, int) or not (1 <= month <= 12):
        raise BudgetValidationError(
            f"Invalid budget_month '{month}': expected an integer between 1 and 12."
        )
    if isinstance(year, bool) or not isinstance(year, int) or not (2000 <= year <= 2100):
        raise BudgetValidationError(
            f"Invalid budget_year '{year}': expected an integer between 2000 and 2100."
        )
    return month, year


def _validate_amount(amount: float | int | Decimal | str) -> Decimal:
    """Validate and normalize budget amount to a positive 2-decimal Decimal."""
    if isinstance(amount, bool):
        raise BudgetValidationError("Budget amount must be a positive number, not a boolean.")
    try:
        dec = Decimal(str(amount).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise BudgetValidationError(
            f"Invalid budget amount '{amount}': must be a valid numeric value."
        ) from exc

    if not dec.is_finite() or dec <= 0:
        raise BudgetValidationError(
            f"Invalid budget amount '{amount}': budget must be greater than ₹0.00."
        )

    rounded = dec.quantize(Decimal("0.01"))
    if rounded <= 0:
        raise BudgetValidationError("Budget amount must be at least ₹0.01.")
    return rounded


def _month_date_bounds(month: int, year: int) -> Tuple[str, str]:
    """Return inclusive start date and exclusive next-month start date (YYYY-MM-DD)."""
    start = date(year, month, 1)
    if month == 12:
        end_exclusive = date(year + 1, 1, 1)
    else:
        end_exclusive = date(year, month + 1, 1)
    return start.strftime("%Y-%m-%d"), end_exclusive.strftime("%Y-%m-%d")


def _verify_user_exists(cursor: Any, user_id: int) -> None:
    """Verify the target user exists in `users`."""
    cursor.execute("SELECT user_id FROM users WHERE user_id = %s LIMIT 1", (user_id,))
    if cursor.fetchone() is None:
        raise BudgetValidationError(f"User with user_id={user_id} does not exist.")


def _resolve_existing_category(cursor: Any, category: str) -> str:
    """Verify the category exists in `categories` and return its canonical name."""
    clean = str(category or "").strip()
    if not clean:
        raise BudgetValidationError("Category cannot be empty.")

    cursor.execute(
        "SELECT category_name FROM categories WHERE LOWER(category_name) = LOWER(%s) LIMIT 1",
        (clean,),
    )
    row = cursor.fetchone()
    if not row:
        raise BudgetValidationError(
            f"Category '{clean}' does not exist in the `categories` reference table."
        )
    return str(row[0])


def add_or_update_budget(
    user_id: int,
    category: str,
    month: int,
    year: int,
    amount: float | int | Decimal | str,
) -> Dict[str, Any]:
    """Add or update a monthly category budget strictly for `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_month, valid_year = _validate_month_year(month, year)
    valid_amount = _validate_amount(amount)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                _verify_user_exists(cursor, valid_uid)
                canonical_category = _resolve_existing_category(cursor, category)

                cursor.execute(
                    """
                    SELECT budget_id
                    FROM budgets
                    WHERE user_id = %s
                      AND category = %s
                      AND budget_month = %s
                      AND budget_year = %s
                    """,
                    (valid_uid, canonical_category, valid_month, valid_year),
                )
                existing = cursor.fetchone()
                action = "updated" if existing else "created"

                cursor.execute(
                    """
                    INSERT INTO budgets (user_id, category, budget_month, budget_year, budget_amount)
                    VALUES (%s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        budget_amount = VALUES(budget_amount),
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (valid_uid, canonical_category, valid_month, valid_year, valid_amount),
                )
                conn.commit()

                cursor.execute(
                    """
                    SELECT budget_id, user_id, category, budget_month, budget_year, budget_amount, created_at
                    FROM budgets
                    WHERE user_id = %s
                      AND category = %s
                      AND budget_month = %s
                      AND budget_year = %s
                    """,
                    (valid_uid, canonical_category, valid_month, valid_year),
                )
                saved = cursor.fetchone()
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (BudgetError, DatabaseConnectionError):
        raise
    except MySQLError as exc:
        raise BudgetError(f"Failed to save budget: {exc.msg}") from exc

    return {
        "action": action,
        "budget_id": int(saved[0]),
        "user_id": int(saved[1]),
        "category": str(saved[2]),
        "budget_month": int(saved[3]),
        "budget_year": int(saved[4]),
        "budget_amount": _to_float(saved[5]),
        "created_at": str(saved[6]),
    }


def create_budget(
    user_id: int,
    category: str,
    month: int,
    year: int,
    amount: float | int | Decimal | str,
) -> Dict[str, Any]:
    """Insert a new monthly category budget for `user_id`, rejecting duplicates."""
    valid_uid = _validate_user_id(user_id)
    valid_month, valid_year = _validate_month_year(month, year)
    valid_amount = _validate_amount(amount)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                _verify_user_exists(cursor, valid_uid)
                canonical_category = _resolve_existing_category(cursor, category)
                cursor.execute(
                    """
                    INSERT INTO budgets (user_id, category, budget_month, budget_year, budget_amount)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (valid_uid, canonical_category, valid_month, valid_year, valid_amount),
                )
                budget_id = int(cursor.lastrowid)
                conn.commit()

                cursor.execute(
                    """
                    SELECT budget_id, user_id, category, budget_month, budget_year, budget_amount, created_at
                    FROM budgets
                    WHERE budget_id = %s AND user_id = %s
                    """,
                    (budget_id, valid_uid),
                )
                saved = cursor.fetchone()
            except MySQLError as exc:
                conn.rollback()
                if getattr(exc, "errno", None) == 1062:
                    raise DuplicateBudgetError(
                        f"A budget already exists for user_id={valid_uid}, "
                        f"category '{category}' in {valid_month:02d}/{valid_year}."
                    ) from exc
                raise BudgetError(f"Failed to create budget: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (BudgetError, DatabaseConnectionError):
        raise

    return {
        "action": "created",
        "budget_id": int(saved[0]),
        "user_id": int(saved[1]),
        "category": str(saved[2]),
        "budget_month": int(saved[3]),
        "budget_year": int(saved[4]),
        "budget_amount": _to_float(saved[5]),
        "created_at": str(saved[6]),
    }


def delete_budget(user_id: int, budget_id: int) -> bool:
    """Delete a budget record only if it belongs to `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_bid = _validate_budget_id(budget_id)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    DELETE FROM budgets
                    WHERE budget_id = %s AND user_id = %s
                    """,
                    (valid_bid, valid_uid),
                )
                if cursor.rowcount == 0:
                    conn.rollback()
                    raise BudgetNotFoundError(
                        f"Budget budget_id={valid_bid} was not found for user_id={valid_uid}."
                    )
                conn.commit()
                return True
            except MySQLError as exc:
                conn.rollback()
                raise BudgetError(f"Failed to delete budget: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (BudgetError, DatabaseConnectionError):
        raise


def get_budgets(user_id: int, month: int, year: int) -> pd.DataFrame:
    """Retrieve all configured category budgets for `user_id` in the given month/year."""
    valid_uid = _validate_user_id(user_id)
    valid_month, valid_year = _validate_month_year(month, year)
    columns = [
        "budget_id",
        "user_id",
        "category",
        "category_type",
        "budget_month",
        "budget_year",
        "budget_amount",
        "created_at",
    ]
    sql = """
        SELECT
            b.budget_id,
            b.user_id,
            b.category,
            c.category_type,
            b.budget_month,
            b.budget_year,
            ROUND(b.budget_amount, 2) AS budget_amount,
            b.created_at
        FROM budgets b
        INNER JOIN categories c ON b.category = c.category_name
        WHERE b.user_id = %s AND b.budget_month = %s AND b.budget_year = %s
        ORDER BY b.budget_amount DESC, b.category ASC
    """
    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(sql, (valid_uid, valid_month, valid_year))
                rows = cursor.fetchall()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise BudgetError(f"Failed to retrieve budgets: {exc.msg}") from exc

    if not rows:
        return pd.DataFrame(columns=columns)

    return pd.DataFrame(
        [
            (
                int(r[0]),
                int(r[1]),
                str(r[2]),
                str(r[3]),
                int(r[4]),
                int(r[5]),
                _to_float(r[6]),
                str(r[7]),
            )
            for r in rows
        ],
        columns=columns,
    )


def get_budget_tracking(
    user_id: int,
    month: int,
    year: int,
    warning_threshold_pct: float = 80.0,
) -> pd.DataFrame:
    """Compare `user_id`'s monthly category budgets against `user_id`'s own expenses."""
    valid_uid = _validate_user_id(user_id)
    valid_month, valid_year = _validate_month_year(month, year)
    if warning_threshold_pct <= 0 or warning_threshold_pct >= 100:
        raise BudgetValidationError(
            "warning_threshold_pct must be strictly between 0 and 100."
        )

    start_date, end_date_exclusive = _month_date_bounds(valid_month, valid_year)
    columns = [
        "budget_id",
        "user_id",
        "category",
        "category_type",
        "budget_month",
        "budget_year",
        "budget_amount",
        "actual_spent",
        "remaining_budget",
        "utilization_pct",
        "transaction_count",
        "status",
    ]
    sql = """
        SELECT
            b.budget_id,
            b.user_id,
            b.category,
            c.category_type,
            b.budget_month,
            b.budget_year,
            ROUND(b.budget_amount, 2) AS budget_amount,
            ROUND(COALESCE(SUM(e.amount), 0), 2) AS actual_spent,
            ROUND(b.budget_amount - COALESCE(SUM(e.amount), 0), 2) AS remaining_budget,
            ROUND(COALESCE(SUM(e.amount), 0) * 100.0 / b.budget_amount, 2) AS utilization_pct,
            COUNT(e.transaction_id) AS transaction_count,
            CASE
                WHEN (COALESCE(SUM(e.amount), 0) * 100.0 / b.budget_amount) > 100.0
                    THEN 'Exceeded (>100%)'
                WHEN (COALESCE(SUM(e.amount), 0) * 100.0 / b.budget_amount) >= %s
                    THEN 'Warning (>=80%)'
                ELSE 'On Track'
            END AS status
        FROM budgets b
        INNER JOIN categories c ON b.category = c.category_name
        LEFT JOIN expenses e
            ON e.user_id = b.user_id
            AND e.category = b.category
            AND e.date >= %s
            AND e.date < %s
        WHERE b.user_id = %s AND b.budget_month = %s AND b.budget_year = %s
        GROUP BY
            b.budget_id,
            b.user_id,
            b.category,
            c.category_type,
            b.budget_month,
            b.budget_year,
            b.budget_amount
        ORDER BY utilization_pct DESC, b.category ASC
    """
    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    sql,
                    (
                        float(warning_threshold_pct),
                        start_date,
                        end_date_exclusive,
                        valid_uid,
                        valid_month,
                        valid_year,
                    ),
                )
                rows = cursor.fetchall()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise BudgetError(f"Failed to calculate budget tracking: {exc.msg}") from exc

    if not rows:
        return pd.DataFrame(columns=columns)

    return pd.DataFrame(
        [
            (
                int(r[0]),
                int(r[1]),
                str(r[2]),
                str(r[3]),
                int(r[4]),
                int(r[5]),
                _to_float(r[6]),
                _to_float(r[7]),
                _to_float(r[8]),
                _to_float(r[9]),
                int(r[10]),
                str(r[11]),
            )
            for r in rows
        ],
        columns=columns,
    )


def get_budget_alerts(
    user_id: int,
    month: int,
    year: int,
    warning_threshold_pct: float = 80.0,
) -> List[Dict[str, Any]]:
    """Generate alerts for `user_id`'s budgets approaching >=80% or exceeding 100%."""
    tracking_df = get_budget_tracking(
        user_id=user_id,
        month=month,
        year=year,
        warning_threshold_pct=warning_threshold_pct,
    )
    if tracking_df.empty:
        return []

    alerts: List[Dict[str, Any]] = []
    for row in tracking_df.itertuples(index=False):
        util = float(row.utilization_pct)
        budget_amt = float(row.budget_amount)
        actual_amt = float(row.actual_spent)
        remaining = float(row.remaining_budget)

        if util > 100.0:
            overspend = round(actual_amt - budget_amt, 2)
            alerts.append(
                {
                    "severity": "critical",
                    "status": "Exceeded (>100%)",
                    "user_id": int(row.user_id),
                    "category": str(row.category),
                    "budget_month": int(row.budget_month),
                    "budget_year": int(row.budget_year),
                    "budget_amount": budget_amt,
                    "actual_spent": actual_amt,
                    "remaining_budget": remaining,
                    "utilization_pct": util,
                    "message": (
                        f"Budget exceeded for {row.category} ({int(row.budget_month):02d}/{int(row.budget_year)}): "
                        f"spent ₹{actual_amt:,.2f} of ₹{budget_amt:,.2f} ({util:.1f}%), "
                        f"overspent by ₹{overspend:,.2f}."
                    ),
                }
            )
        elif util >= warning_threshold_pct:
            alerts.append(
                {
                    "severity": "warning",
                    "status": f"Warning (>={int(warning_threshold_pct)}%)",
                    "user_id": int(row.user_id),
                    "category": str(row.category),
                    "budget_month": int(row.budget_month),
                    "budget_year": int(row.budget_year),
                    "budget_amount": budget_amt,
                    "actual_spent": actual_amt,
                    "remaining_budget": remaining,
                    "utilization_pct": util,
                    "message": (
                        f"Approaching limit for {row.category} ({int(row.budget_month):02d}/{int(row.budget_year)}): "
                        f"used {util:.1f}% (₹{actual_amt:,.2f} of ₹{budget_amt:,.2f}); "
                        f"₹{remaining:,.2f} remaining."
                    ),
                }
            )

    return alerts


def get_monthly_budget_overview(
    user_id: int,
    month: int,
    year: int,
    warning_threshold_pct: float = 80.0,
) -> Dict[str, Any]:
    """Summarize total monthly budgeted vs. actual spend for `user_id`."""
    valid_uid = _validate_user_id(user_id)
    tracking_df = get_budget_tracking(valid_uid, month, year, warning_threshold_pct)
    if tracking_df.empty:
        return {
            "has_budgets": False,
            "user_id": valid_uid,
            "budget_month": month,
            "budget_year": year,
            "categories_budgeted": 0,
            "total_budgeted": 0.0,
            "total_actual_spent": 0.0,
            "total_remaining": 0.0,
            "overall_utilization_pct": 0.0,
            "warning_count": 0,
            "exceeded_count": 0,
        }

    total_budgeted = round(float(tracking_df["budget_amount"].sum()), 2)
    total_actual = round(float(tracking_df["actual_spent"].sum()), 2)
    total_remaining = round(total_budgeted - total_actual, 2)
    overall_util = round((total_actual / total_budgeted * 100.0), 2) if total_budgeted > 0 else 0.0
    exceeded_count = int((tracking_df["utilization_pct"] > 100.0).sum())
    warning_count = int(
        (
            (tracking_df["utilization_pct"] >= warning_threshold_pct)
            & (tracking_df["utilization_pct"] <= 100.0)
        ).sum()
    )

    return {
        "has_budgets": True,
        "user_id": valid_uid,
        "budget_month": month,
        "budget_year": year,
        "categories_budgeted": int(len(tracking_df)),
        "total_budgeted": total_budgeted,
        "total_actual_spent": total_actual,
        "total_remaining": total_remaining,
        "overall_utilization_pct": overall_util,
        "warning_count": warning_count,
        "exceeded_count": exceeded_count,
    }
