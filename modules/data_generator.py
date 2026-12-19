"""Synthetic personal expense dataset generator (INR).

Generates a reproducible synthetic dataset of realistic Indian personal
expense transactions across 12 months for educational and analytics purposes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "data" / "expenses.csv"
DEFAULT_SEED = 42
DEFAULT_NUM_RECORDS = 1200
DEFAULT_START_DATE = "2026-01-01"
DEFAULT_END_DATE = "2026-12-17"

CATEGORIES: Tuple[str, ...] = (
    "Food",
    "Travel",
    "Shopping",
    "Education",
    "Healthcare",
    "Entertainment",
    "Bills",
    "Groceries",
)

PAYMENT_METHODS: Tuple[str, ...] = (
    "UPI",
    "Cash",
    "Credit Card",
    "Debit Card",
)

EXPECTED_COLUMNS: Tuple[str, ...] = (
    "Transaction_ID",
    "Date",
    "Category",
    "Description",
    "Payment_Method",
    "Amount",
    "Merchant",
)


@dataclass(frozen=True)
class CategorySpec:
    """Configuration for generating realistic expenses in a single category."""

    weight: float
    min_amount: float
    max_amount: float
    log_mean: float
    log_sigma: float
    payment_weights: Tuple[float, float, float, float]  # UPI, Cash, Credit Card, Debit Card
    merchants: Tuple[str, ...]
    descriptions: Tuple[str, ...]
    weekend_boost: float = 1.0


CATEGORY_SPECS: Dict[str, CategorySpec] = {
    "Food": CategorySpec(
        weight=0.23,
        min_amount=60.0,
        max_amount=2800.0,
        log_mean=5.8,
        log_sigma=0.65,
        payment_weights=(0.64, 0.14, 0.12, 0.10),
        merchants=(
            "Swiggy",
            "Zomato",
            "Chai Point",
            "Haldiram's",
            "Third Wave Coffee",
            "Barbeque Nation",
            "Darshini Cafe",
            "Dominos India",
        ),
        descriptions=(
            "Weekday lunch order",
            "Dinner with friends",
            "Evening coffee and snacks",
            "Office canteen meal",
            "Weekend restaurant dining",
            "Breakfast delivery",
            "Quick snack and beverage",
        ),
        weekend_boost=1.35,
    ),
    "Groceries": CategorySpec(
        weight=0.18,
        min_amount=120.0,
        max_amount=5500.0,
        log_mean=6.55,
        log_sigma=0.70,
        payment_weights=(0.58, 0.15, 0.12, 0.15),
        merchants=(
            "Blinkit",
            "Zepto",
            "BigBasket",
            "DMart",
            "Reliance Fresh",
            "More Supermarket",
            "Nature's Basket",
            "Local Kirana Store",
        ),
        descriptions=(
            "Weekly vegetables and fruits",
            "Monthly staples and grains",
            "Dairy and bakery essentials",
            "Instant grocery delivery",
            "Household cleaning supplies",
            "Snacks and pantry restock",
        ),
        weekend_boost=1.25,
    ),
    "Travel": CategorySpec(
        weight=0.13,
        min_amount=50.0,
        max_amount=14500.0,
        log_mean=6.05,
        log_sigma=1.05,
        payment_weights=(0.52, 0.10, 0.26, 0.12),
        merchants=(
            "Uber India",
            "Ola Cabs",
            "Namma Metro",
            "IRCTC",
            "IndiGo Airlines",
            "MakeMyTrip",
            "Indian Oil Petrol Pump",
            "RedBus",
        ),
        descriptions=(
            "Office commute cab ride",
            "Metro card recharge",
            "Fuel refill",
            "Intercity train booking",
            "Airport cab transfer",
            "Weekend bus travel",
            "Domestic flight booking",
        ),
        weekend_boost=1.15,
    ),
    "Shopping": CategorySpec(
        weight=0.13,
        min_amount=300.0,
        max_amount=18000.0,
        log_mean=7.35,
        log_sigma=0.80,
        payment_weights=(0.34, 0.04, 0.44, 0.18),
        merchants=(
            "Amazon India",
            "Flipkart",
            "Myntra",
            "Ajio",
            "Croma",
            "Decathlon",
            "Zudio",
            "Nykaa",
        ),
        descriptions=(
            "Apparel and footwear purchase",
            "Electronics accessories",
            "Home and kitchen essentials",
            "Personal care products",
            "Festive gift shopping",
            "Sports and fitness gear",
        ),
        weekend_boost=1.30,
    ),
    "Bills": CategorySpec(
        weight=0.12,
        min_amount=249.0,
        max_amount=18000.0,
        log_mean=7.45,
        log_sigma=0.85,
        payment_weights=(0.55, 0.02, 0.25, 0.18),
        merchants=(
            "BESCOM Electricity",
            "ACT Fibernet",
            "Jio Fiber",
            "Airtel Postpaid",
            "NoBroker Rent",
            "Indane Gas",
            "Tata Power",
            "BWSSB Water Board",
        ),
        descriptions=(
            "Monthly electricity bill",
            "Broadband internet bill",
            "Mobile postpaid recharge",
            "Apartment maintenance & rent",
            "Cooking gas cylinder refill",
            "Water utility payment",
        ),
        weekend_boost=0.80,
    ),
    "Entertainment": CategorySpec(
        weight=0.08,
        min_amount=149.0,
        max_amount=4500.0,
        log_mean=6.25,
        log_sigma=0.65,
        payment_weights=(0.48, 0.07, 0.32, 0.13),
        merchants=(
            "BookMyShow",
            "PVR INOX",
            "Netflix India",
            "Spotify India",
            "Amazon Prime",
            "PlayStation Store",
            "Smaaash",
        ),
        descriptions=(
            "Weekend movie tickets",
            "Monthly OTT subscription",
            "Music streaming renewal",
            "Concert / live event pass",
            "Gaming and arcade outing",
            "IMAX screening and popcorn",
        ),
        weekend_boost=1.50,
    ),
    "Healthcare": CategorySpec(
        weight=0.07,
        min_amount=150.0,
        max_amount=9500.0,
        log_mean=6.60,
        log_sigma=0.85,
        payment_weights=(0.44, 0.16, 0.22, 0.18),
        merchants=(
            "Apollo Pharmacy",
            "1mg (Tata 1mg)",
            "PharmEasy",
            "Practo",
            "Manipal Hospital",
            "Dr. Lal PathLabs",
            "MedPlus",
        ),
        descriptions=(
            "Prescription medicines",
            "Doctor consultation fee",
            "Annual diagnostic blood test",
            "Dental checkup and care",
            "Health supplements order",
            "Optical and eye checkup",
        ),
        weekend_boost=0.95,
    ),
    "Education": CategorySpec(
        weight=0.06,
        min_amount=299.0,
        max_amount=16000.0,
        log_mean=7.30,
        log_sigma=0.85,
        payment_weights=(0.42, 0.05, 0.35, 0.18),
        merchants=(
            "Coursera",
            "Udemy",
            "Crossword Bookstore",
            "Amazon Kindle",
            "Unacademy",
            "NPTEL / IIT Certification",
            "Sapna Book House",
        ),
        descriptions=(
            "Online data science course",
            "Technical reference books",
            "Certification exam registration",
            "Workshop and webinar pass",
            "Cloud lab subscription",
            "Stationery and study supplies",
        ),
        weekend_boost=1.00,
    ),
}

# Monthly seasonal multipliers to reflect realistic Indian spending trends
# (e.g., higher electricity bills May-Jun, festive shopping Oct-Nov, year-end travel Dec).
MONTHLY_CATEGORY_MULTIPLIERS: Dict[int, Dict[str, float]] = {
    5: {"Bills": 1.25},
    6: {"Bills": 1.25, "Education": 1.20},
    10: {"Shopping": 1.40, "Food": 1.15, "Entertainment": 1.20},
    11: {"Shopping": 1.45, "Food": 1.20, "Travel": 1.20},
    12: {"Travel": 1.30, "Entertainment": 1.25, "Food": 1.15},
}


def _build_date_pool(
    start_date: str,
    end_date: str,
    rng: np.random.Generator,
    count: int,
) -> pd.DatetimeIndex:
    """Sample realistic transaction dates across the 12-month window."""
    all_days = pd.date_range(start=start_date, end=end_date, freq="D")
    if len(all_days) == 0:
        raise ValueError("Invalid date range: start_date must be <= end_date.")

    # Slightly higher activity on Fridays–Sundays and early-month bill/salary days.
    day_weights = np.ones(len(all_days), dtype=float)
    is_weekend = all_days.day_of_week >= 4  # Fri, Sat, Sun
    is_early_month = all_days.day <= 7
    day_weights[is_weekend] *= 1.22
    day_weights[is_early_month] *= 1.12
    day_weights /= day_weights.sum()

    sampled_indices = rng.choice(len(all_days), size=count, replace=True, p=day_weights)
    return all_days[sampled_indices]


def _sample_amount(spec: CategorySpec, month: int, category: str, rng: np.random.Generator) -> float:
    """Sample a positive, realistic INR amount for a category and month."""
    multiplier = MONTHLY_CATEGORY_MULTIPLIERS.get(month, {}).get(category, 1.0)
    raw_amount = float(rng.lognormal(mean=spec.log_mean, sigma=spec.log_sigma)) * multiplier
    clipped = float(np.clip(raw_amount, spec.min_amount, spec.max_amount))

    # Round cleanly to realistic INR figures (mostly whole rupees, occasional .50)
    if clipped >= 500:
        amount = round(clipped / 5.0) * 5.0 if rng.random() < 0.45 else round(clipped, 0)
    else:
        amount = round(clipped, 2) if rng.random() < 0.25 else round(clipped, 0)

    return max(1.0, float(amount))


def generate_synthetic_expenses(
    num_records: int = DEFAULT_NUM_RECORDS,
    seed: int = DEFAULT_SEED,
    start_date: str = DEFAULT_START_DATE,
    end_date: str = DEFAULT_END_DATE,
) -> pd.DataFrame:
    """Generate a reproducible DataFrame of synthetic INR personal expenses.

    Note:
        This is a synthetic dataset created for educational and demonstration purposes.
    """
    if num_records < 1:
        raise ValueError("num_records must be at least 1.")

    rng = np.random.default_rng(seed)

    category_names = list(CATEGORY_SPECS.keys())
    base_weights = np.array([CATEGORY_SPECS[c].weight for c in category_names], dtype=float)
    base_weights /= base_weights.sum()

    sampled_dates = _build_date_pool(start_date, end_date, rng, num_records)

    rows: List[Dict[str, object]] = []
    for txn_date in sampled_dates:
        is_weekend = txn_date.day_of_week >= 5
        adjusted_weights = np.array(
            [
                CATEGORY_SPECS[c].weight * (CATEGORY_SPECS[c].weekend_boost if is_weekend else 1.0)
                for c in category_names
            ],
            dtype=float,
        )
        adjusted_weights /= adjusted_weights.sum()

        category = str(rng.choice(category_names, p=adjusted_weights))
        spec = CATEGORY_SPECS[category]

        payment_probs = np.array(spec.payment_weights, dtype=float)
        payment_probs /= payment_probs.sum()
        payment_method = str(rng.choice(PAYMENT_METHODS, p=payment_probs))

        merchant = str(rng.choice(spec.merchants))
        description = str(rng.choice(spec.descriptions))
        amount = _sample_amount(spec, int(txn_date.month), category, rng)

        rows.append(
            {
                "Date": txn_date.strftime("%Y-%m-%d"),
                "Category": category,
                "Description": description,
                "Payment_Method": payment_method,
                "Amount": round(amount, 2),
                "Merchant": merchant,
            }
        )

    df = pd.DataFrame(rows)
    df = df.sort_values(by=["Date", "Category", "Merchant"], kind="mergesort").reset_index(drop=True)
    df.insert(0, "Transaction_ID", [f"TXN-2026-{idx:04d}" for idx in range(1, len(df) + 1)])

    # Defensive integrity checks
    assert df["Transaction_ID"].is_unique, "Duplicate Transaction_ID detected."
    assert (df["Amount"] > 0).all(), "Invalid non-positive amount detected."
    assert list(df.columns) == list(EXPECTED_COLUMNS), "Unexpected dataset columns."

    return df


def save_expenses_csv(
    df: pd.DataFrame,
    output_path: Path | str = DEFAULT_OUTPUT_PATH,
) -> Path:
    """Persist the generated expense DataFrame to a CSV file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")
    return path


def summarize_dataset(df: pd.DataFrame) -> Dict[str, object]:
    """Compute a concise validation and statistical summary for the dataset."""
    return {
        "total_records": int(len(df)),
        "unique_transaction_ids": int(df["Transaction_ID"].nunique()),
        "date_min": str(df["Date"].min()),
        "date_max": str(df["Date"].max()),
        "months_covered": int(pd.to_datetime(df["Date"]).dt.to_period("M").nunique()),
        "categories": df["Category"].value_counts().to_dict(),
        "payment_methods": df["Payment_Method"].value_counts().to_dict(),
        "total_amount_inr": round(float(df["Amount"].sum()), 2),
        "min_amount_inr": round(float(df["Amount"].min()), 2),
        "max_amount_inr": round(float(df["Amount"].max()), 2),
        "missing_values": {col: int(cnt) for col, cnt in df.isna().sum().items()},
    }


def print_dataset_summary(df: pd.DataFrame, output_path: Path | str) -> None:
    """Print a clean, human-readable dataset summary to stdout."""
    summary = summarize_dataset(df)
    print("=" * 64)
    print("SYNTHETIC EXPENSE DATASET GENERATION SUMMARY")
    print("(Synthetic dataset created for educational purposes)")
    print("=" * 64)
    print(f"Saved To          : {output_path}")
    print(f"Total Records     : {summary['total_records']}")
    print(f"Unique Txn IDs    : {summary['unique_transaction_ids']}")
    print(f"Date Range        : {summary['date_min']} to {summary['date_max']} ({summary['months_covered']} months)")
    print(f"Total Spend (INR) : ₹{summary['total_amount_inr']:,.2f}")
    print(f"Amount Range (INR): ₹{summary['min_amount_inr']:,.2f} - ₹{summary['max_amount_inr']:,.2f}")
    print("\nCategory Breakdown:")
    for cat, count in summary["categories"].items():
        print(f"  - {cat:<14}: {count}")
    print("\nPayment Method Breakdown:")
    for method, count in summary["payment_methods"].items():
        print(f"  - {method:<14}: {count}")
    print("\nMissing Values per Column:")
    for col, missing in summary["missing_values"].items():
        print(f"  - {col:<16}: {missing}")
    print("=" * 64)


def main() -> None:
    """Generate the default synthetic dataset, save to CSV, and print summary."""
    df = generate_synthetic_expenses()
    saved_path = save_expenses_csv(df, DEFAULT_OUTPUT_PATH)
    print_dataset_summary(df, saved_path)


if __name__ == "__main__":
    main()
