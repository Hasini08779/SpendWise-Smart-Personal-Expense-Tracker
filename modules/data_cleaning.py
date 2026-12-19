"""Data cleaning, validation, and preprocessing pipeline for expense records.

Loads raw expense transactions from CSV, validates schemas and business rules,
handles missing/duplicate/invalid records transparently without silently
discarding valid data, standardizes dtypes, and produces a quality report.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from modules.data_generator import CATEGORIES, EXPECTED_COLUMNS, PAYMENT_METHODS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_PATH = PROJECT_ROOT / "data" / "expenses.csv"
DEFAULT_CLEANED_PATH = PROJECT_ROOT / "data" / "cleaned_expenses.csv"

REQUIRED_COLUMNS: Tuple[str, ...] = EXPECTED_COLUMNS
VALID_CATEGORIES: Tuple[str, ...] = CATEGORIES
VALID_PAYMENT_METHODS: Tuple[str, ...] = PAYMENT_METHODS

# Canonical lookup maps for case-insensitive standardization
_CATEGORY_CANONICAL_MAP: Dict[str, str] = {c.lower(): c for c in VALID_CATEGORIES}
_PAYMENT_CANONICAL_MAP: Dict[str, str] = {p.lower(): p for p in VALID_PAYMENT_METHODS}


@dataclass
class CleaningResult:
    """Container returned by the cleaning pipeline with data and audit info."""

    cleaned_df: pd.DataFrame
    invalid_df: pd.DataFrame
    duplicates_df: pd.DataFrame
    report: Dict[str, object]


def load_raw_expenses(file_path: Path | str = DEFAULT_RAW_PATH) -> pd.DataFrame:
    """Load the raw expenses CSV file without modifying the source file.

    Raises:
        FileNotFoundError: If the CSV file does not exist.
        ValueError: If the CSV is empty or missing required columns.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Raw expenses file not found: {path}")

    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=True)
    except pd.errors.EmptyDataError as exc:
        raise ValueError(f"Raw expenses CSV is empty: {path}") from exc

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns in {path}: {missing_cols}")

    return df


def _normalize_text_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Strip surrounding whitespace and convert blank strings to NA."""
    normalized = df.copy()
    text_cols = [
        "Transaction_ID",
        "Date",
        "Category",
        "Description",
        "Payment_Method",
        "Merchant",
    ]
    for col in text_cols:
        if col in normalized.columns:
            series = normalized[col].astype("string").str.strip()
            series = series.replace("", pd.NA)
            normalized[col] = series
    return normalized


def validate_expense_record(
    record: Dict[str, object],
    valid_categories: Iterable[str] = VALID_CATEGORIES,
    valid_payment_methods: Iterable[str] = VALID_PAYMENT_METHODS,
) -> Tuple[bool, List[str]]:
    """Validate a single expense record dict and return (is_valid, reasons).

    Useful as a shared validator for both batch cleaning and single-record input.
    """
    reasons: List[str] = []
    cat_lookup = {c.lower(): c for c in valid_categories}
    pay_lookup = {p.lower(): p for p in valid_payment_methods}

    txn_id = str(record.get("Transaction_ID") or "").strip()
    if not txn_id or txn_id.lower() in {"nan", "none", "<na>"}:
        reasons.append("Missing Transaction_ID")

    raw_date = record.get("Date")
    parsed_date = pd.to_datetime(raw_date, errors="coerce")
    if pd.isna(parsed_date):
        reasons.append("Invalid or missing Date")

    raw_cat = str(record.get("Category") or "").strip().lower()
    if raw_cat not in cat_lookup:
        reasons.append(f"Invalid Category ({record.get('Category')})")

    raw_pay = str(record.get("Payment_Method") or "").strip().lower()
    if raw_pay and raw_pay not in {"nan", "none", "<na>"} and raw_pay not in pay_lookup:
        reasons.append(f"Invalid Payment_Method ({record.get('Payment_Method')})")

    raw_amount = record.get("Amount")
    try:
        amount_val = float(raw_amount)  # type: ignore[arg-type]
        if not np.isfinite(amount_val) or amount_val <= 0:
            reasons.append("Amount must be a positive finite number")
    except (TypeError, ValueError):
        reasons.append("Non-numeric or missing Amount")

    return len(reasons) == 0, reasons


def clean_expenses_dataframe(
    raw_df: pd.DataFrame,
    valid_categories: Tuple[str, ...] = VALID_CATEGORIES,
    valid_payment_methods: Tuple[str, ...] = VALID_PAYMENT_METHODS,
) -> CleaningResult:
    """Clean, validate, and standardize an expense DataFrame.

    Safely preserves valid records:
    - Non-critical missing text fields (Description, Merchant, Payment_Method)
      are filled with explicit defaults rather than dropping valid transactions.
    - Exact row duplicates and duplicate Transaction_IDs are detected, kept once,
      and recorded in `duplicates_df`.
    - Records with invalid critical fields (missing Transaction_ID, invalid Date,
      unknown Category, non-positive/non-numeric Amount) are quarantined into
      `invalid_df` with a `Rejection_Reason` column.
    """
    missing_cols = [col for col in REQUIRED_COLUMNS if col not in raw_df.columns]
    if missing_cols:
        raise ValueError(f"Input DataFrame is missing required columns: {missing_cols}")

    working = _normalize_text_columns(raw_df[list(REQUIRED_COLUMNS)].copy())
    original_count = int(len(working))

    # Measure missing values before any imputation or filtering
    missing_values_by_col: Dict[str, int] = {
        col: int(working[col].isna().sum()) for col in REQUIRED_COLUMNS
    }
    total_missing_values = int(sum(missing_values_by_col.values()))

    # 1. Detect duplicate rows and duplicate Transaction_IDs
    exact_dup_mask = working.duplicated(keep="first")
    txn_id_dup_mask = working["Transaction_ID"].notna() & working.duplicated(
        subset=["Transaction_ID"], keep="first"
    )
    duplicate_mask = exact_dup_mask | txn_id_dup_mask
    duplicates_df = working.loc[duplicate_mask].copy().reset_index(drop=True)
    deduped = working.loc[~duplicate_mask].copy()

    # 2. Impute non-critical missing fields safely so valid spend isn't lost
    imputed_count = 0
    non_critical_defaults = {
        "Description": "Unspecified expense",
        "Merchant": "Unknown Merchant",
        "Payment_Method": "Cash",
    }
    for col, fallback in non_critical_defaults.items():
        na_mask = deduped[col].isna()
        if na_mask.any():
            imputed_count += int(na_mask.sum())
            deduped.loc[na_mask, col] = fallback

    # 3. Validate critical fields and standardize types
    cat_map = {c.lower(): c for c in valid_categories}
    pay_map = {p.lower(): p for p in valid_payment_methods}

    parsed_dates = pd.to_datetime(deduped["Date"], errors="coerce", format="mixed")
    numeric_amounts = pd.to_numeric(deduped["Amount"], errors="coerce")
    norm_categories = deduped["Category"].astype("string").str.lower().map(cat_map)
    norm_payments = deduped["Payment_Method"].astype("string").str.lower().map(pay_map)

    valid_txn_id = deduped["Transaction_ID"].notna() & (deduped["Transaction_ID"].str.len() > 0)
    valid_date = parsed_dates.notna()
    valid_category = norm_categories.notna()
    valid_payment = norm_payments.notna()
    valid_amount = numeric_amounts.notna() & np.isfinite(numeric_amounts) & (numeric_amounts > 0)

    is_valid_mask = valid_txn_id & valid_date & valid_category & valid_payment & valid_amount

    # Build explicit rejection reasons for invalid rows
    invalid_df = deduped.loc[~is_valid_mask].copy()
    if not invalid_df.empty:
        rejection_reasons: List[str] = []
        for idx in invalid_df.index:
            row_reasons: List[str] = []
            if not bool(valid_txn_id.loc[idx]):
                row_reasons.append("Missing Transaction_ID")
            if not bool(valid_date.loc[idx]):
                row_reasons.append("Invalid or missing Date")
            if not bool(valid_category.loc[idx]):
                row_reasons.append("Invalid or missing Category")
            if not bool(valid_payment.loc[idx]):
                row_reasons.append("Invalid Payment_Method")
            if not bool(valid_amount.loc[idx]):
                row_reasons.append("Invalid or non-positive Amount")
            rejection_reasons.append("; ".join(row_reasons))
        invalid_df["Rejection_Reason"] = rejection_reasons
    else:
        invalid_df["Rejection_Reason"] = pd.Series(dtype="string")

    invalid_df = invalid_df.reset_index(drop=True)

    # 4. Finalize cleaned DataFrame with standardized dtypes
    cleaned_df = deduped.loc[is_valid_mask].copy()
    cleaned_df["Transaction_ID"] = cleaned_df["Transaction_ID"].astype(str)
    cleaned_df["Date"] = parsed_dates.loc[is_valid_mask].dt.strftime("%Y-%m-%d")
    cleaned_df["Category"] = norm_categories.loc[is_valid_mask].astype(str)
    cleaned_df["Description"] = cleaned_df["Description"].astype(str)
    cleaned_df["Payment_Method"] = norm_payments.loc[is_valid_mask].astype(str)
    cleaned_df["Amount"] = numeric_amounts.loc[is_valid_mask].round(2).astype(float)
    cleaned_df["Merchant"] = cleaned_df["Merchant"].astype(str)

    cleaned_df = cleaned_df.sort_values(
        by=["Date", "Transaction_ID"], kind="mergesort"
    ).reset_index(drop=True)

    report: Dict[str, object] = {
        "original_record_count": original_count,
        "missing_values_by_column": missing_values_by_col,
        "total_missing_values": total_missing_values,
        "duplicate_records_count": int(len(duplicates_df)),
        "invalid_records_count": int(len(invalid_df)),
        "imputed_fields_count": imputed_count,
        "cleaned_record_count": int(len(cleaned_df)),
        "date_range": (
            f"{cleaned_df['Date'].min()} to {cleaned_df['Date'].max()}"
            if not cleaned_df.empty
            else "N/A"
        ),
    }

    return CleaningResult(
        cleaned_df=cleaned_df,
        invalid_df=invalid_df,
        duplicates_df=duplicates_df,
        report=report,
    )


def save_cleaned_expenses(
    cleaned_df: pd.DataFrame,
    output_path: Path | str = DEFAULT_CLEANED_PATH,
) -> Path:
    """Save the cleaned DataFrame to CSV."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned_df.to_csv(path, index=False, encoding="utf-8")
    return path


def load_cleaned_expenses(
    file_path: Path | str = DEFAULT_CLEANED_PATH,
    parse_dates: bool = True,
) -> pd.DataFrame:
    """Reusable loader for downstream modules to read the cleaned dataset.

    If `cleaned_expenses.csv` does not yet exist, automatically runs the cleaning
    pipeline from `data/expenses.csv` so dependent modules always work seamlessly.
    """
    path = Path(file_path)
    if not path.exists():
        result = run_cleaning_pipeline(DEFAULT_RAW_PATH, path)
        df = result.cleaned_df.copy()
    else:
        df = pd.read_csv(path)

    if parse_dates and "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"])
    if "Amount" in df.columns:
        df["Amount"] = pd.to_numeric(df["Amount"], errors="raise").astype(float)

    return df


def run_cleaning_pipeline(
    input_path: Path | str = DEFAULT_RAW_PATH,
    output_path: Path | str = DEFAULT_CLEANED_PATH,
) -> CleaningResult:
    """Execute the end-to-end cleaning pipeline and persist cleaned CSV."""
    raw_df = load_raw_expenses(input_path)
    result = clean_expenses_dataframe(raw_df)
    save_cleaned_expenses(result.cleaned_df, output_path)
    return result


def print_quality_report(
    report: Dict[str, object],
    output_path: Path | str = DEFAULT_CLEANED_PATH,
) -> None:
    """Print a structured data quality audit report."""
    print("=" * 64)
    print("EXPENSE DATA QUALITY & CLEANING REPORT")
    print("=" * 64)
    print(f"Cleaned Dataset Saved To : {output_path}")
    print(f"Original Record Count    : {report['original_record_count']}")
    print(f"Total Missing Values     : {report['total_missing_values']}")
    print(f"Duplicate Records        : {report['duplicate_records_count']}")
    print(f"Invalid Records          : {report['invalid_records_count']}")
    print(f"Imputed Non-Critical Flds: {report['imputed_fields_count']}")
    print(f"Cleaned Record Count     : {report['cleaned_record_count']}")
    print(f"Standardized Date Range  : {report['date_range']}")
    print("\nMissing Values by Column:")
    missing_map = report.get("missing_values_by_column", {})
    if isinstance(missing_map, dict):
        for col, cnt in missing_map.items():
            print(f"  - {col:<16}: {cnt}")
    print("=" * 64)


def main() -> None:
    """CLI entry point to run data cleaning on data/expenses.csv."""
    result = run_cleaning_pipeline(DEFAULT_RAW_PATH, DEFAULT_CLEANED_PATH)
    print_quality_report(result.report, DEFAULT_CLEANED_PATH)


if __name__ == "__main__":
    main()
