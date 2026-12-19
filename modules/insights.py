"""Automated spending insights and actionable recommendations module.

Combines parameterized MySQL 8.4 analytical queries (via `modules.database` and
`modules.analytics`) with targeted Pandas/NumPy statistical calculations (e.g.,
IQR-based outlier detection) and returns structured outputs for Streamlit.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from modules.analytics import (
    AnalyticsQueryError,
    _build_where_clause,
    _execute_query,
    _to_float,
    get_category_wise_spending,
    get_essential_vs_discretionary,
    get_payment_method_analysis,
)


def _format_inr(amount: float) -> str:
    """Format a float amount in Indian Rupee (INR) notation."""
    value = abs(float(amount))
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
    prefix = "-₹" if amount < 0 else "₹"
    return f"{prefix}{formatted_int}.{decimal_part}"


def get_highest_spending_category(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Identify the category with the highest total spending using MySQL SQL."""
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
        ORDER BY total_amount DESC, transaction_count DESC, e.category ASC
        LIMIT 2
    """
    rows = _execute_query(sql, params)
    if not rows:
        return {
            "has_data": False,
            "category": None,
            "category_type": None,
            "transaction_count": 0,
            "total_amount": 0.0,
            "average_amount": 0.0,
            "share_pct": 0.0,
            "runner_up_category": None,
            "runner_up_amount": 0.0,
            "summary": "No expense transactions found for the selected filters.",
        }

    top = rows[0]
    runner = rows[1] if len(rows) > 1 else None

    top_category = str(top[0])
    top_type = str(top[1])
    top_txns = int(top[2])
    top_total = _to_float(top[3])
    top_avg = _to_float(top[4])
    top_share = _to_float(top[5])

    runner_cat = str(runner[0]) if runner else None
    runner_amt = _to_float(runner[3]) if runner else 0.0

    summary = (
        f"{top_category} ({top_type}) is your highest spending category at "
        f"{_format_inr(top_total)} ({top_share:.2f}% of total spend across {top_txns:,} transactions)."
    )

    return {
        "has_data": True,
        "category": top_category,
        "category_type": top_type,
        "transaction_count": top_txns,
        "total_amount": top_total,
        "average_amount": top_avg,
        "share_pct": top_share,
        "runner_up_category": runner_cat,
        "runner_up_amount": runner_amt,
        "summary": summary,
    }


def get_month_over_month_change(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Calculate month-over-month spending changes using MySQL window functions."""
    columns = [
        "month_key",
        "month_label",
        "transaction_count",
        "total_amount",
        "previous_amount",
        "absolute_change",
        "pct_change",
    ]
    where_sql, params = _build_where_clause(
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )
    sql = f"""
        WITH monthly_totals AS (
            SELECT
                DATE_FORMAT(date, '%Y-%m') AS month_key,
                MIN(DATE_FORMAT(date, '%b %Y')) AS month_label,
                COUNT(*) AS transaction_count,
                ROUND(SUM(amount), 2) AS total_amount
            FROM expenses
            {where_sql}
            GROUP BY DATE_FORMAT(date, '%Y-%m')
        )
        SELECT
            month_key,
            month_label,
            transaction_count,
            total_amount,
            LAG(total_amount) OVER (ORDER BY month_key ASC) AS previous_amount,
            ROUND(total_amount - LAG(total_amount) OVER (ORDER BY month_key ASC), 2) AS absolute_change,
            CASE
                WHEN LAG(total_amount) OVER (ORDER BY month_key ASC) IS NULL THEN NULL
                WHEN LAG(total_amount) OVER (ORDER BY month_key ASC) = 0 THEN NULL
                ELSE ROUND(
                    (total_amount - LAG(total_amount) OVER (ORDER BY month_key ASC))
                    * 100.0 / LAG(total_amount) OVER (ORDER BY month_key ASC),
                    2
                )
            END AS pct_change
        FROM monthly_totals
        ORDER BY month_key ASC
    """
    rows = _execute_query(sql, params)
    if not rows:
        return {
            "has_sufficient_data": False,
            "months_count": 0,
            "latest_month": None,
            "previous_month": None,
            "absolute_change": None,
            "pct_change": None,
            "direction": "insufficient_data",
            "monthly_changes_df": pd.DataFrame(columns=columns),
            "summary": "No monthly spending records found for the selected filters.",
        }

    formatted_rows = [
        (
            str(r[0]),
            str(r[1]),
            int(r[2]),
            _to_float(r[3]),
            _to_float(r[4]) if r[4] is not None else None,
            _to_float(r[5]) if r[5] is not None else None,
            _to_float(r[6]) if r[6] is not None else None,
        )
        for r in rows
    ]
    monthly_df = pd.DataFrame(formatted_rows, columns=columns)

    latest = monthly_df.iloc[-1]
    latest_info = {
        "month_key": str(latest["month_key"]),
        "month_label": str(latest["month_label"]),
        "transaction_count": int(latest["transaction_count"]),
        "total_amount": float(latest["total_amount"]),
    }

    if len(monthly_df) < 2:
        return {
            "has_sufficient_data": False,
            "months_count": len(monthly_df),
            "latest_month": latest_info,
            "previous_month": None,
            "absolute_change": None,
            "pct_change": None,
            "direction": "insufficient_data",
            "monthly_changes_df": monthly_df,
            "summary": (
                f"Only 1 month ({latest_info['month_label']}) is present; "
                "at least 2 months are required for month-over-month comparison."
            ),
        }

    prev = monthly_df.iloc[-2]
    prev_info = {
        "month_key": str(prev["month_key"]),
        "month_label": str(prev["month_label"]),
        "transaction_count": int(prev["transaction_count"]),
        "total_amount": float(prev["total_amount"]),
    }

    abs_change = float(latest["absolute_change"]) if pd.notna(latest["absolute_change"]) else None
    pct_change = float(latest["pct_change"]) if pd.notna(latest["pct_change"]) else None

    if pct_change is None:
        direction = "insufficient_data"
        summary = (
            f"Spending in {latest_info['month_label']} was {_format_inr(latest_info['total_amount'])}; "
            "percentage change is unavailable because previous month spending was zero."
        )
    elif pct_change > 0:
        direction = "increase"
        summary = (
            f"Spending in {latest_info['month_label']} ({_format_inr(latest_info['total_amount'])}) "
            f"increased by {pct_change:.2f}% ({_format_inr(abs_change or 0.0)}) compared with "
            f"{prev_info['month_label']} ({_format_inr(prev_info['total_amount'])})."
        )
    elif pct_change < 0:
        direction = "decrease"
        summary = (
            f"Spending in {latest_info['month_label']} ({_format_inr(latest_info['total_amount'])}) "
            f"decreased by {abs(pct_change):.2f}% ({_format_inr(abs(abs_change or 0.0))}) compared with "
            f"{prev_info['month_label']} ({_format_inr(prev_info['total_amount'])})."
        )
    else:
        direction = "unchanged"
        summary = (
            f"Spending in {latest_info['month_label']} remained unchanged at "
            f"{_format_inr(latest_info['total_amount'])} compared with {prev_info['month_label']}."
        )

    return {
        "has_sufficient_data": True,
        "months_count": len(monthly_df),
        "latest_month": latest_info,
        "previous_month": prev_info,
        "absolute_change": abs_change,
        "pct_change": pct_change,
        "direction": direction,
        "monthly_changes_df": monthly_df,
        "summary": summary,
    }


def get_unusual_expenses(
    iqr_multiplier: float = 1.5,
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Detect unusually high transactions using the Interquartile Range (IQR) method.

    Uses MySQL to fetch filtered transactions and Pandas/NumPy to compute
    Q1, Q3, IQR, and the upper threshold (`Q3 + iqr_multiplier * IQR`).
    """
    if iqr_multiplier <= 0:
        raise AnalyticsQueryError(
            f"iqr_multiplier must be positive, got {iqr_multiplier!r}."
        )

    outlier_columns = [
        "transaction_id",
        "date",
        "category",
        "description",
        "payment_method",
        "amount",
        "merchant",
        "excess_over_threshold",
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
        ORDER BY amount DESC, date DESC
    """
    rows = _execute_query(sql, params)
    total_analyzed = len(rows)

    if total_analyzed < 4:
        return {
            "has_sufficient_data": False,
            "total_analyzed": total_analyzed,
            "q1": None,
            "median": None,
            "q3": None,
            "iqr": None,
            "upper_bound": None,
            "outlier_count": 0,
            "outlier_total_amount": 0.0,
            "outlier_share_pct": 0.0,
            "outliers_df": pd.DataFrame(columns=outlier_columns),
            "summary": (
                f"Only {total_analyzed} transaction(s) found; at least 4 transactions "
                "are required for reliable IQR outlier detection."
            ),
        }

    df = pd.DataFrame(
        [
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
        ],
        columns=[
            "transaction_id",
            "date",
            "category",
            "description",
            "payment_method",
            "amount",
            "merchant",
        ],
    )

    amounts = df["amount"].to_numpy(dtype=float)
    q1 = round(float(np.percentile(amounts, 25)), 2)
    median = round(float(np.percentile(amounts, 50)), 2)
    q3 = round(float(np.percentile(amounts, 75)), 2)
    iqr = round(q3 - q1, 2)
    upper_bound = round(q3 + (iqr_multiplier * iqr), 2)

    outliers_df = df.loc[df["amount"] > upper_bound].copy()
    if not outliers_df.empty:
        outliers_df["excess_over_threshold"] = (outliers_df["amount"] - upper_bound).round(2)
        outliers_df = outliers_df.sort_values(
            by=["amount", "date"], ascending=[False, False]
        ).reset_index(drop=True)
    else:
        outliers_df = pd.DataFrame(columns=outlier_columns)

    total_spend = float(df["amount"].sum())
    outlier_total = round(float(outliers_df["amount"].sum()), 2) if not outliers_df.empty else 0.0
    outlier_share = round((outlier_total / total_spend * 100.0), 2) if total_spend > 0 else 0.0

    summary = (
        f"Detected {len(outliers_df)} unusually high transaction(s) above the IQR upper bound "
        f"of {_format_inr(upper_bound)} (Q1={_format_inr(q1)}, Q3={_format_inr(q3)}), "
        f"accounting for {_format_inr(outlier_total)} ({outlier_share:.2f}% of analyzed spend)."
    )

    return {
        "has_sufficient_data": True,
        "total_analyzed": total_analyzed,
        "q1": q1,
        "median": median,
        "q3": q3,
        "iqr": iqr,
        "upper_bound": upper_bound,
        "outlier_count": int(len(outliers_df)),
        "outlier_total_amount": outlier_total,
        "outlier_share_pct": outlier_share,
        "outliers_df": outliers_df,
        "summary": summary,
    }


def get_spending_patterns(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Identify category, payment-method, merchant, and weekday/weekend patterns via SQL."""
    pair_columns = [
        "category",
        "payment_method",
        "transaction_count",
        "total_amount",
        "average_amount",
        "share_pct",
    ]
    pref_columns = [
        "category",
        "preferred_payment_method",
        "transaction_count",
        "total_amount",
        "category_share_pct",
    ]

    where_sql, params = _build_where_clause(
        table_alias="e",
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        payment_methods=payment_methods,
    )

    pairs_sql = f"""
        SELECT
            e.category,
            e.payment_method,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount,
            ROUND(AVG(e.amount), 2) AS average_amount,
            ROUND(SUM(e.amount) * 100.0 / SUM(SUM(e.amount)) OVER (), 2) AS share_pct
        FROM expenses e
        {where_sql}
        GROUP BY e.category, e.payment_method
        ORDER BY total_amount DESC, transaction_count DESC
    """
    pair_rows = _execute_query(pairs_sql, params)
    if not pair_rows:
        return {
            "has_data": False,
            "top_category_payment_pairs_df": pd.DataFrame(columns=pair_columns),
            "preferred_method_per_category_df": pd.DataFrame(columns=pref_columns),
            "top_category": None,
            "top_payment_method": None,
            "digital_share_pct": 0.0,
            "cash_share_pct": 0.0,
            "essential_share_pct": 0.0,
            "discretionary_share_pct": 0.0,
            "weekday_vs_weekend": {},
            "top_merchant": None,
            "pattern_highlights": ["No expense records available to identify spending patterns."],
        }

    pairs_df = pd.DataFrame(
        [
            (
                str(r[0]),
                str(r[1]),
                int(r[2]),
                _to_float(r[3]),
                _to_float(r[4]),
                _to_float(r[5]),
            )
            for r in pair_rows
        ],
        columns=pair_columns,
    )

    # Preferred payment method per category (SQL window ranking by spend within each category)
    pref_sql = f"""
        WITH cat_pay AS (
            SELECT
                e.category,
                e.payment_method,
                COUNT(*) AS transaction_count,
                ROUND(SUM(e.amount), 2) AS total_amount,
                ROUND(SUM(e.amount) * 100.0 / SUM(SUM(e.amount)) OVER (PARTITION BY e.category), 2) AS category_share_pct,
                ROW_NUMBER() OVER (
                    PARTITION BY e.category
                    ORDER BY SUM(e.amount) DESC, COUNT(*) DESC, e.payment_method ASC
                ) AS rn
            FROM expenses e
            {where_sql}
            GROUP BY e.category, e.payment_method
        )
        SELECT category, payment_method, transaction_count, total_amount, category_share_pct
        FROM cat_pay
        WHERE rn = 1
        ORDER BY total_amount DESC
    """
    pref_rows = _execute_query(pref_sql, params)
    pref_df = pd.DataFrame(
        [
            (str(r[0]), str(r[1]), int(r[2]), _to_float(r[3]), _to_float(r[4]))
            for r in pref_rows
        ],
        columns=pref_columns,
    )

    # Weekday vs Weekend spend split via MySQL DAYOFWEEK (1 = Sunday, 7 = Saturday)
    day_sql = f"""
        SELECT
            CASE WHEN DAYOFWEEK(e.date) IN (1, 7) THEN 'Weekend' ELSE 'Weekday' END AS day_type,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount,
            ROUND(AVG(e.amount), 2) AS average_amount
        FROM expenses e
        {where_sql}
        GROUP BY CASE WHEN DAYOFWEEK(e.date) IN (1, 7) THEN 'Weekend' ELSE 'Weekday' END
    """
    day_rows = _execute_query(day_sql, params)
    weekday_vs_weekend: Dict[str, Dict[str, Any]] = {}
    for r in day_rows:
        weekday_vs_weekend[str(r[0])] = {
            "transaction_count": int(r[1]),
            "total_amount": _to_float(r[2]),
            "average_amount": _to_float(r[3]),
        }

    # Top merchant by total spending
    merchant_sql = f"""
        SELECT
            e.merchant,
            COUNT(*) AS transaction_count,
            ROUND(SUM(e.amount), 2) AS total_amount
        FROM expenses e
        {where_sql}
        GROUP BY e.merchant
        ORDER BY total_amount DESC, transaction_count DESC
        LIMIT 1
    """
    merchant_rows = _execute_query(merchant_sql, params)
    top_merchant = (
        {
            "merchant": str(merchant_rows[0][0]),
            "transaction_count": int(merchant_rows[0][1]),
            "total_amount": _to_float(merchant_rows[0][2]),
        }
        if merchant_rows
        else None
    )

    cat_df = get_category_wise_spending(start_date, end_date, categories, payment_methods)
    pay_df = get_payment_method_analysis(start_date, end_date, categories, payment_methods)
    ess_df = get_essential_vs_discretionary(start_date, end_date, categories, payment_methods)

    top_cat = str(cat_df.iloc[0]["category"]) if not cat_df.empty else None
    top_pay = str(pay_df.iloc[0]["payment_method"]) if not pay_df.empty else None

    digital_share = (
        round(float(pay_df.loc[pay_df["is_digital"], "share_pct"].sum()), 2)
        if not pay_df.empty
        else 0.0
    )
    cash_share = (
        round(float(pay_df.loc[~pay_df["is_digital"], "share_pct"].sum()), 2)
        if not pay_df.empty
        else 0.0
    )

    ess_map = (
        {str(r["category_type"]): float(r["share_pct"]) for _, r in ess_df.iterrows()}
        if not ess_df.empty
        else {}
    )
    essential_share = round(ess_map.get("Essential", 0.0), 2)
    discretionary_share = round(ess_map.get("Discretionary", 0.0), 2)

    top_pair = pairs_df.iloc[0]
    highlights: List[str] = [
        (
            f"Top category-payment pair: {top_pair['category']} via {top_pair['payment_method']} "
            f"({_format_inr(float(top_pair['total_amount']))}, {int(top_pair['transaction_count'])} txns)."
        ),
        (
            f"Digital payments (UPI & Cards) represent {digital_share:.2f}% of total spending, "
            f"while Cash accounts for {cash_share:.2f}%."
        ),
        (
            f"Essential categories represent {essential_share:.2f}% of spending vs. "
            f"{discretionary_share:.2f}% for Discretionary categories."
        ),
    ]
    if top_merchant:
        highlights.append(
            f"Top merchant by spend: {top_merchant['merchant']} "
            f"({_format_inr(top_merchant['total_amount'])} across {top_merchant['transaction_count']} txns)."
        )
    if "Weekday" in weekday_vs_weekend and "Weekend" in weekday_vs_weekend:
        wd_avg = weekday_vs_weekend["Weekday"]["average_amount"]
        we_avg = weekday_vs_weekend["Weekend"]["average_amount"]
        higher_label = "Weekend" if we_avg > wd_avg else "Weekday"
        highlights.append(
            f"{higher_label} transactions have a higher average ticket size "
            f"(Weekend avg {_format_inr(we_avg)} vs. Weekday avg {_format_inr(wd_avg)})."
        )

    return {
        "has_data": True,
        "top_category_payment_pairs_df": pairs_df,
        "preferred_method_per_category_df": pref_df,
        "top_category": top_cat,
        "top_payment_method": top_pay,
        "digital_share_pct": digital_share,
        "cash_share_pct": cash_share,
        "essential_share_pct": essential_share,
        "discretionary_share_pct": discretionary_share,
        "weekday_vs_weekend": weekday_vs_weekend,
        "top_merchant": top_merchant,
        "pattern_highlights": highlights,
    }


def generate_recommendations(
    start_date: Optional[date | str] = None,
    end_date: Optional[date | str] = None,
    categories: Optional[Sequence[str]] = None,
    payment_methods: Optional[Sequence[str]] = None,
    highest_category: Optional[Dict[str, Any]] = None,
    mom_change: Optional[Dict[str, Any]] = None,
    unusual_expenses: Optional[Dict[str, Any]] = None,
    spending_patterns: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Generate actionable personal finance recommendations from spending analytics."""
    highest = highest_category or get_highest_spending_category(
        start_date, end_date, categories, payment_methods
    )
    mom = mom_change or get_month_over_month_change(
        start_date, end_date, categories, payment_methods
    )
    unusual = unusual_expenses or get_unusual_expenses(
        1.5, start_date, end_date, categories, payment_methods
    )
    patterns = spending_patterns or get_spending_patterns(
        start_date, end_date, categories, payment_methods
    )

    if not highest.get("has_data"):
        return [
            {
                "title": "No Data Available for Recommendations",
                "category": "General",
                "priority": "Info",
                "metric": "0 transactions",
                "recommendation": (
                    "Add expense records or widen the active sidebar filters to receive "
                    "personalized spending insights and budget recommendations."
                ),
            }
        ]

    recommendations: List[Dict[str, str]] = []

    # 1. Top category concentration & discretionary check
    top_cat = str(highest["category"])
    top_share = float(highest["share_pct"])
    top_amt = float(highest["total_amount"])
    if top_share >= 25.0 or highest.get("category_type") == "Discretionary":
        recommendations.append(
            {
                "title": f"Set a Dedicated Cap on {top_cat}",
                "category": top_cat,
                "priority": "High",
                "metric": f"{_format_inr(top_amt)} ({top_share:.1f}% of spend)",
                "recommendation": (
                    f"{top_cat} is your largest expense driver at {top_share:.1f}% of total spending. "
                    f"Consider setting a monthly target cap (e.g., 10-15% below current spend) and "
                    f"reviewing high-frequency purchases in this category."
                ),
            }
        )

    # 2. Discretionary share recommendation
    disc_share = float(patterns.get("discretionary_share_pct", 0.0))
    if disc_share >= 30.0:
        recommendations.append(
            {
                "title": "Rebalance Discretionary vs. Essential Spending",
                "category": "Budget Mix",
                "priority": "Medium",
                "metric": f"{disc_share:.1f}% Discretionary",
                "recommendation": (
                    f"Discretionary categories account for {disc_share:.1f}% of your spend. "
                    "Trimming non-essential Shopping or Entertainment outlays by 10% can directly "
                    "boost monthly savings without impacting essential needs."
                ),
            }
        )

    # 3. Month-over-Month trend recommendation
    if mom.get("has_sufficient_data") and mom.get("pct_change") is not None:
        pct = float(mom["pct_change"])
        latest_lbl = mom["latest_month"]["month_label"]
        prev_lbl = mom["previous_month"]["month_label"]
        if pct >= 10.0:
            recommendations.append(
                {
                    "title": f"Review Recent Spending Spike in {latest_lbl}",
                    "category": "Monthly Trend",
                    "priority": "High",
                    "metric": f"+{pct:.1f}% vs {prev_lbl}",
                    "recommendation": (
                        f"Spending rose {pct:.1f}% from {prev_lbl} to {latest_lbl}. "
                        "Audit one-off large purchases or seasonal bills to prevent baseline creep."
                    ),
                }
            )
        elif pct <= -10.0:
            recommendations.append(
                {
                    "title": f"Maintain Momentum from {latest_lbl} Reduction",
                    "category": "Monthly Trend",
                    "priority": "Info",
                    "metric": f"{pct:.1f}% vs {prev_lbl}",
                    "recommendation": (
                        f"Outflow in {latest_lbl} is {abs(pct):.1f}% lower than {prev_lbl} "
                        "(note: confirm whether the latest month is a partial period). "
                        "Allocate surplus cash toward emergency savings or SIP investments."
                    ),
                }
            )

    # 4. IQR unusual high-value transactions recommendation
    if unusual.get("has_sufficient_data") and int(unusual.get("outlier_count", 0)) > 0:
        out_cnt = int(unusual["outlier_count"])
        out_share = float(unusual["outlier_share_pct"])
        bound = float(unusual["upper_bound"])
        recommendations.append(
            {
                "title": "Plan Ahead for High-Value Outlier Expenses",
                "category": "Outlier Control",
                "priority": "Medium",
                "metric": f"{out_cnt} txns > {_format_inr(bound)} ({out_share:.1f}%)",
                "recommendation": (
                    f"{out_cnt} outlier transaction(s) above {_format_inr(bound)} make up "
                    f"{out_share:.1f}% of your total spend. Create a separate sinking fund for "
                    "big-ticket Shopping, Travel, or Education payments to smooth monthly cash flow."
                ),
            }
        )

    # 5. Payment method optimization recommendation
    top_pay = patterns.get("top_payment_method")
    pay_df = get_payment_method_analysis(start_date, end_date, categories, payment_methods)
    if not pay_df.empty:
        cc_rows = pay_df.loc[pay_df["payment_method"] == "Credit Card"]
        cc_share = float(cc_rows.iloc[0]["share_pct"]) if not cc_rows.empty else 0.0
        if cc_share >= 25.0:
            recommendations.append(
                {
                    "title": "Monitor Credit Card Utilization & Rewards",
                    "category": "Payment Strategy",
                    "priority": "Medium",
                    "metric": f"Credit Card: {cc_share:.1f}% of spend",
                    "recommendation": (
                        f"Credit Card accounts for {cc_share:.1f}% of total spending. "
                        "Ensure full statement auto-pay to avoid interest charges and channel "
                        "high-ticket Shopping/Travel transactions to reward-earning cards."
                    ),
                }
            )
        elif top_pay:
            recommendations.append(
                {
                    "title": f"Leverage {top_pay} Expense Tracking",
                    "category": "Payment Strategy",
                    "priority": "Info",
                    "metric": f"Primary method: {top_pay}",
                    "recommendation": (
                        f"Most of your spending flows through {top_pay} "
                        f"({patterns.get('digital_share_pct', 0.0):.1f}% digital overall). "
                        "Enable instant transaction alerts or weekly UPI/card summaries to catch small leaks."
                    ),
                }
            )

    return recommendations
