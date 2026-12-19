"""User-scoped personal expense CRUD and search management backed by MySQL.

Enforces strict per-user ownership (`user_id`), input validation, parameterized
SQL queries, and atomic transaction handling for adding, viewing, editing,
searching, and deleting expense records.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Sequence
import uuid

from mysql.connector import Error as MySQLError
import pandas as pd

from modules.database import DatabaseConnectionError, db_connection


class ExpenseManagerError(RuntimeError):
    """Base error for expense management operations."""


class ExpenseValidationError(ExpenseManagerError):
    """Raised when an expense input or filter fails validation."""


class ExpenseNotFoundError(ExpenseManagerError):
    """Raised when an expense does not exist for the authenticated user."""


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
        raise ExpenseValidationError("user_id must be a positive integer.")
    return user_id


def _validate_transaction_id(transaction_id: str) -> str:
    """Validate and clean a transaction ID string."""
    clean = str(transaction_id or "").strip()
    if not clean:
        raise ExpenseValidationError("Transaction ID is required.")
    if len(clean) > 32:
        raise ExpenseValidationError("Transaction ID must be 32 characters or fewer.")
    return clean


def _validate_date(expense_date: date | str, field_name: str = "date") -> str:
    """Validate an expense date and return YYYY-MM-DD string."""
    if isinstance(expense_date, date):
        return expense_date.strftime("%Y-%m-%d")
    raw = str(expense_date or "").strip()
    if not raw:
        raise ExpenseValidationError(f"{field_name} is required.")
    try:
        parsed = pd.to_datetime(raw, format="%Y-%m-%d", errors="raise")
        return parsed.strftime("%Y-%m-%d")
    except (ValueError, TypeError) as exc:
        raise ExpenseValidationError(
            f"Invalid {field_name} '{expense_date}': expected YYYY-MM-DD format."
        ) from exc


def _validate_amount(amount: float | int | Decimal | str) -> Decimal:
    """Validate and normalize expense amount to a positive 2-decimal Decimal."""
    if isinstance(amount, bool):
        raise ExpenseValidationError("Amount must be a positive number, not a boolean.")
    try:
        dec = Decimal(str(amount).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ExpenseValidationError(
            f"Invalid amount '{amount}': must be a valid numeric value."
        ) from exc

    if not dec.is_finite() or dec <= 0:
        raise ExpenseValidationError(
            f"Invalid amount '{amount}': amount must be greater than ₹0.00."
        )

    rounded = dec.quantize(Decimal("0.01"))
    if rounded <= 0:
        raise ExpenseValidationError("Amount must be at least ₹0.01.")
    return rounded


def _validate_text(value: str, field_name: str, max_length: int) -> str:
    """Validate a required non-empty text field within max length."""
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ExpenseValidationError(f"{field_name} cannot be empty.")
    if len(cleaned) > max_length:
        raise ExpenseValidationError(
            f"{field_name} must be {max_length} characters or fewer."
        )
    return cleaned


def _verify_user_exists(cursor: Any, user_id: int) -> None:
    """Verify the target user exists in the `users` table."""
    cursor.execute("SELECT user_id FROM users WHERE user_id = %s LIMIT 1", (user_id,))
    if cursor.fetchone() is None:
        raise ExpenseValidationError(f"User with user_id={user_id} does not exist.")


def _resolve_category(cursor: Any, category: str) -> str:
    """Validate category against `categories` and return canonical name."""
    clean = str(category or "").strip()
    if not clean:
        raise ExpenseValidationError("Category is required.")
    cursor.execute(
        "SELECT category_name FROM categories WHERE LOWER(category_name) = LOWER(%s) LIMIT 1",
        (clean,),
    )
    row = cursor.fetchone()
    if row is None:
        raise ExpenseValidationError(
            f"Invalid category '{clean}': not found in reference categories."
        )
    return str(row[0])


def _resolve_payment_method(cursor: Any, payment_method: str) -> str:
    """Validate payment_method against `payment_methods` and return canonical name."""
    clean = str(payment_method or "").strip()
    if not clean:
        raise ExpenseValidationError("Payment method is required.")
    cursor.execute(
        "SELECT method_name FROM payment_methods WHERE LOWER(method_name) = LOWER(%s) LIMIT 1",
        (clean,),
    )
    row = cursor.fetchone()
    if row is None:
        raise ExpenseValidationError(
            f"Invalid payment method '{clean}': not found in reference payment methods."
        )
    return str(row[0])


def _generate_transaction_id(date_str: str) -> str:
    """Generate a unique transaction ID such as TXN-2026-A1B2C3D4."""
    year = date_str[:4]
    suffix = uuid.uuid4().hex[:8].upper()
    return f"TXN-{year}-{suffix}"


def _row_to_dict(row: Any) -> Dict[str, Any]:
    """Convert a fetched expense tuple into a structured dictionary."""
    return {
        "transaction_id": str(row[0]),
        "user_id": int(row[1]),
        "date": str(row[2]),
        "category": str(row[3]),
        "description": str(row[4]),
        "payment_method": str(row[5]),
        "amount": _to_float(row[6]),
        "merchant": str(row[7]),
        "created_at": str(row[8]),
        "updated_at": str(row[9]),
    }


def add_expense(
    user_id: int,
    expense_date: date | str,
    category: str,
    description: str,
    payment_method: str,
    amount: float | int | Decimal | str,
    merchant: str,
    transaction_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Add a new personal expense owned strictly by `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_date = _validate_date(expense_date)
    valid_desc = _validate_text(description, "Description", 255)
    valid_merchant = _validate_text(merchant, "Merchant", 120)
    valid_amount = _validate_amount(amount)
    txn_id = (
        _validate_transaction_id(transaction_id)
        if transaction_id is not None
        else _generate_transaction_id(valid_date)
    )

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                _verify_user_exists(cursor, valid_uid)
                canonical_cat = _resolve_category(cursor, category)
                canonical_pay = _resolve_payment_method(cursor, payment_method)

                cursor.execute(
                    """
                    INSERT INTO expenses (
                        transaction_id,
                        user_id,
                        date,
                        category,
                        description,
                        payment_method,
                        amount,
                        merchant
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        txn_id,
                        valid_uid,
                        valid_date,
                        canonical_cat,
                        valid_desc,
                        canonical_pay,
                        valid_amount,
                        valid_merchant,
                    ),
                )
                conn.commit()

                cursor.execute(
                    """
                    SELECT
                        transaction_id,
                        user_id,
                        DATE_FORMAT(date, '%Y-%m-%d'),
                        category,
                        description,
                        payment_method,
                        ROUND(amount, 2),
                        merchant,
                        created_at,
                        updated_at
                    FROM expenses
                    WHERE transaction_id = %s AND user_id = %s
                    """,
                    (txn_id, valid_uid),
                )
                saved = cursor.fetchone()
            except MySQLError as exc:
                conn.rollback()
                if getattr(exc, "errno", None) == 1062:
                    raise ExpenseValidationError(
                        f"Transaction ID '{txn_id}' already exists."
                    ) from exc
                raise ExpenseManagerError(f"Failed to add expense: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (ExpenseManagerError, DatabaseConnectionError):
        raise

    return _row_to_dict(saved)


def get_expense_by_id(user_id: int, transaction_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a single expense only if it belongs to `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_txn_id = _validate_transaction_id(transaction_id)

    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT
                        transaction_id,
                        user_id,
                        DATE_FORMAT(date, '%Y-%m-%d'),
                        category,
                        description,
                        payment_method,
                        ROUND(amount, 2),
                        merchant,
                        created_at,
                        updated_at
                    FROM expenses
                    WHERE transaction_id = %s AND user_id = %s
                    LIMIT 1
                    """,
                    (valid_txn_id, valid_uid),
                )
                row = cursor.fetchone()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise ExpenseManagerError(f"Failed to retrieve expense: {exc.msg}") from exc

    return _row_to_dict(row) if row is not None else None


def get_expenses(
    user_id: int,
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
    search_query: Optional[str] = None,
    limit: Optional[int] = None,
) -> pd.DataFrame:
    """View and filter expenses strictly belonging to `user_id`."""
    valid_uid = _validate_user_id(user_id)
    columns = [
        "transaction_id",
        "user_id",
        "date",
        "category",
        "description",
        "payment_method",
        "amount",
        "merchant",
        "created_at",
        "updated_at",
    ]

    clauses: List[str] = ["user_id = %s"]
    params: List[Any] = [valid_uid]

    norm_start = _validate_date(start_date, "start_date") if start_date else None
    norm_end = _validate_date(end_date, "end_date") if end_date else None
    if norm_start and norm_end and norm_start > norm_end:
        raise ExpenseValidationError(
            f"Invalid date range: start_date ({norm_start}) cannot be after end_date ({norm_end})."
        )

    if norm_start is not None:
        clauses.append("date >= %s")
        params.append(norm_start)
    if norm_end is not None:
        clauses.append("date <= %s")
        params.append(norm_end)

    if categories is not None:
        clean_cats = [str(c).strip() for c in categories if str(c).strip()]
        if not clean_cats:
            return pd.DataFrame(columns=columns)
        placeholders = ", ".join(["%s"] * len(clean_cats))
        clauses.append(f"category IN ({placeholders})")
        params.extend(clean_cats)

    if payment_methods is not None:
        clean_pays = [str(p).strip() for p in payment_methods if str(p).strip()]
        if not clean_pays:
            return pd.DataFrame(columns=columns)
        placeholders = ", ".join(["%s"] * len(clean_pays))
        clauses.append(f"payment_method IN ({placeholders})")
        params.extend(clean_pays)

    if search_query is not None and str(search_query).strip():
        like_term = f"%{str(search_query).strip()}%"
        clauses.append(
            "(transaction_id LIKE %s OR description LIKE %s OR merchant LIKE %s OR category LIKE %s)"
        )
        params.extend([like_term, like_term, like_term, like_term])

    limit_sql = ""
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ExpenseValidationError("limit must be a positive integer.")
        limit_sql = "LIMIT %s"
        params.append(limit)

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT
            transaction_id,
            user_id,
            DATE_FORMAT(date, '%Y-%m-%d') AS date,
            category,
            description,
            payment_method,
            ROUND(amount, 2) AS amount,
            merchant,
            created_at,
            updated_at
        FROM expenses
        WHERE {where_sql}
        ORDER BY date DESC, created_at DESC, transaction_id DESC
        {limit_sql}
    """
    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise ExpenseManagerError(f"Failed to query expenses: {exc.msg}") from exc

    if not rows:
        return pd.DataFrame(columns=columns)

    return pd.DataFrame(
        [
            (
                str(r[0]),
                int(r[1]),
                str(r[2]),
                str(r[3]),
                str(r[4]),
                str(r[5]),
                _to_float(r[6]),
                str(r[7]),
                str(r[8]),
                str(r[9]),
            )
            for r in rows
        ],
        columns=columns,
    )


def update_expense(
    user_id: int,
    transaction_id: str,
    expense_date: date | str,
    category: str,
    description: str,
    payment_method: str,
    amount: float | int | Decimal | str,
    merchant: str,
) -> Dict[str, Any]:
    """Update an existing expense only if it belongs to `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_txn_id = _validate_transaction_id(transaction_id)
    valid_date = _validate_date(expense_date)
    valid_desc = _validate_text(description, "Description", 255)
    valid_merchant = _validate_text(merchant, "Merchant", 120)
    valid_amount = _validate_amount(amount)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                canonical_cat = _resolve_category(cursor, category)
                canonical_pay = _resolve_payment_method(cursor, payment_method)

                # Lock and verify ownership before applying update
                cursor.execute(
                    """
                    SELECT transaction_id
                    FROM expenses
                    WHERE transaction_id = %s AND user_id = %s
                    FOR UPDATE
                    """,
                    (valid_txn_id, valid_uid),
                )
                if cursor.fetchone() is None:
                    raise ExpenseNotFoundError(
                        f"Expense '{valid_txn_id}' was not found for user_id={valid_uid}."
                    )

                cursor.execute(
                    """
                    UPDATE expenses
                    SET
                        date = %s,
                        category = %s,
                        description = %s,
                        payment_method = %s,
                        amount = %s,
                        merchant = %s
                    WHERE transaction_id = %s AND user_id = %s
                    """,
                    (
                        valid_date,
                        canonical_cat,
                        valid_desc,
                        canonical_pay,
                        valid_amount,
                        valid_merchant,
                        valid_txn_id,
                        valid_uid,
                    ),
                )
                conn.commit()

                cursor.execute(
                    """
                    SELECT
                        transaction_id,
                        user_id,
                        DATE_FORMAT(date, '%Y-%m-%d'),
                        category,
                        description,
                        payment_method,
                        ROUND(amount, 2),
                        merchant,
                        created_at,
                        updated_at
                    FROM expenses
                    WHERE transaction_id = %s AND user_id = %s
                    """,
                    (valid_txn_id, valid_uid),
                )
                updated = cursor.fetchone()
            except MySQLError as exc:
                conn.rollback()
                raise ExpenseManagerError(f"Failed to update expense: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (ExpenseManagerError, DatabaseConnectionError):
        raise

    return _row_to_dict(updated)


def delete_expense(user_id: int, transaction_id: str) -> bool:
    """Delete an expense only if it belongs to `user_id`."""
    valid_uid = _validate_user_id(user_id)
    valid_txn_id = _validate_transaction_id(transaction_id)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    DELETE FROM expenses
                    WHERE transaction_id = %s AND user_id = %s
                    """,
                    (valid_txn_id, valid_uid),
                )
                if cursor.rowcount == 0:
                    conn.rollback()
                    raise ExpenseNotFoundError(
                        f"Expense '{valid_txn_id}' was not found for user_id={valid_uid}."
                    )
                conn.commit()
                return True
            except MySQLError as exc:
                conn.rollback()
                raise ExpenseManagerError(f"Failed to delete expense: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (ExpenseManagerError, DatabaseConnectionError):
        raise
