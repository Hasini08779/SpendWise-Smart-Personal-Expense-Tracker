"""CSV-to-MySQL data loader for cleaned personal expense transactions.

Imports records from data/cleaned_expenses.csv into the existing MySQL
`expenses` table using parameterized batch inserts, explicit transaction
management, and duplicate-safe filtering.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Set, Tuple

from mysql.connector import Error as MySQLError
import pandas as pd

from modules.data_cleaning import DEFAULT_CLEANED_PATH, REQUIRED_COLUMNS
from modules.database import DatabaseConnectionError, db_connection

DEFAULT_BATCH_SIZE = 500

INSERT_EXPENSE_SQL = """
INSERT INTO expenses (
    transaction_id,
    date,
    category,
    description,
    payment_method,
    amount,
    merchant
) VALUES (%s, %s, %s, %s, %s, %s, %s)
""".strip()

ExpenseRowTuple = Tuple[str, str, str, str, str, Decimal, str]


@dataclass(frozen=True)
class LoadReport:
    """Summary metrics produced after loading expenses into MySQL."""

    csv_path: str
    total_csv_records: int
    inserted_records: int
    skipped_duplicates: int
    final_db_count: int


def load_csv_for_db(csv_path: Path | str = DEFAULT_CLEANED_PATH) -> pd.DataFrame:
    """Read and validate the cleaned CSV DataFrame prior to database insertion."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Cleaned CSV file not found: {path}")

    df = pd.read_csv(path)
    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Cleaned CSV is missing required columns: {missing_cols}")

    return df


def _prepare_expense_rows(df: pd.DataFrame) -> Tuple[List[ExpenseRowTuple], int]:
    """Map CSV columns to MySQL column tuples and deduplicate intra-CSV IDs.

    Returns:
        Tuple of (unique_prepared_rows, intra_csv_duplicates_skipped).
    """
    prepared: List[ExpenseRowTuple] = []
    seen_ids: Set[str] = set()
    intra_duplicates = 0

    for row in df.itertuples(index=False):
        txn_id = str(row.Transaction_ID).strip()
        if not txn_id:
            raise ValueError("Encountered empty Transaction_ID in cleaned CSV.")

        if txn_id in seen_ids:
            intra_duplicates += 1
            continue
        seen_ids.add(txn_id)

        parsed_date = pd.to_datetime(row.Date, errors="raise").strftime("%Y-%m-%d")
        category = str(row.Category).strip()
        description = str(row.Description).strip()
        payment_method = str(row.Payment_Method).strip()
        merchant = str(row.Merchant).strip()

        try:
            amount = Decimal(f"{float(row.Amount):.2f}")
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid Amount for Transaction_ID {txn_id}: {row.Amount}") from exc

        if amount <= 0:
            raise ValueError(f"Non-positive Amount for Transaction_ID {txn_id}: {amount}")

        prepared.append(
            (
                txn_id,
                parsed_date,
                category,
                description,
                payment_method,
                amount,
                merchant,
            )
        )

    return prepared, intra_duplicates


def load_expenses_to_mysql(
    csv_path: Path | str = DEFAULT_CLEANED_PATH,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> LoadReport:
    """Import cleaned CSV transactions into MySQL `expenses` safely and idempotently.

    - Reuses `db_connection` from `modules.database`.
    - Uses parameterized SQL with `executemany()` inside a transaction.
    - Skips any `transaction_id` already present in `expenses`.
    - Rolls back the entire transaction if any database error occurs.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    df = load_csv_for_db(csv_path)
    total_csv_records = int(len(df))
    prepared_rows, intra_duplicates = _prepare_expense_rows(df)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT transaction_id FROM expenses")
                existing_ids: Set[str] = {row[0] for row in cursor.fetchall()}

                rows_to_insert = [
                    row for row in prepared_rows if row[0] not in existing_ids
                ]
                db_duplicates = len(prepared_rows) - len(rows_to_insert)
                skipped_duplicates = intra_duplicates + db_duplicates

                inserted_records = 0
                if rows_to_insert:
                    for start in range(0, len(rows_to_insert), batch_size):
                        batch = rows_to_insert[start : start + batch_size]
                        cursor.executemany(INSERT_EXPENSE_SQL, batch)
                        inserted_records += len(batch)

                conn.commit()

                cursor.execute("SELECT COUNT(*) FROM expenses")
                count_row = cursor.fetchone()
                final_db_count = int(count_row[0]) if count_row else 0
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except MySQLError as exc:
        raise DatabaseConnectionError(
            f"Database load failed and transaction was rolled back: {exc.msg}"
        ) from exc

    return LoadReport(
        csv_path=str(Path(csv_path)),
        total_csv_records=total_csv_records,
        inserted_records=inserted_records,
        skipped_duplicates=skipped_duplicates,
        final_db_count=final_db_count,
    )


def print_load_report(report: LoadReport) -> None:
    """Print a structured summary of the CSV-to-MySQL load operation."""
    print("=" * 64)
    print("MYSQL EXPENSE DATA LOADING REPORT")
    print("=" * 64)
    print(f"Source CSV            : {report.csv_path}")
    print(f"Total CSV Records     : {report.total_csv_records}")
    print(f"Inserted Records      : {report.inserted_records}")
    print(f"Skipped Duplicates    : {report.skipped_duplicates}")
    print(f"Final DB Row Count    : {report.final_db_count}")
    print("=" * 64)


def main() -> None:
    """CLI entry point to import data/cleaned_expenses.csv into MySQL."""
    report = load_expenses_to_mysql(DEFAULT_CLEANED_PATH)
    print_load_report(report)


if __name__ == "__main__":
    main()
