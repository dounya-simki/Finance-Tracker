"""Unit tests for Pandas financial analytics."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from finance_app.analytics import (
    account_summary,
    budget_vs_actual,
    category_breakdown,
    compute_kpis,
    daily_spend_trend,
    filter_transactions,
    financial_health_insights,
    monthly_cashflow,
    top_merchants,
)


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "id": 1,
                "tx_date": pd.Timestamp("2026-04-01"),
                "tx_type": "Income",
                "category": "Salary",
                "merchant": "Acme Payroll",
                "account": "Main Checking",
                "amount": 4000.0,
                "notes": "April salary",
                "is_recurring": True,
            },
            {
                "id": 2,
                "tx_date": pd.Timestamp("2026-04-03"),
                "tx_type": "Expense",
                "category": "Housing & Rent",
                "merchant": "Oakwood Apt",
                "account": "Main Checking",
                "amount": 1500.0,
                "notes": "",
                "is_recurring": True,
            },
            {
                "id": 3,
                "tx_date": pd.Timestamp("2026-04-05"),
                "tx_type": "Expense",
                "category": "Groceries",
                "merchant": "Whole Foods",
                "account": "Platinum Credit Card",
                "amount": 250.0,
                "notes": "Weekly food",
                "is_recurring": False,
            },
            {
                "id": 4,
                "tx_date": pd.Timestamp("2026-04-07"),
                "tx_type": "Expense",
                "category": "Groceries",
                "merchant": "Whole Foods",
                "account": "Platinum Credit Card",
                "amount": 150.0,
                "notes": "",
                "is_recurring": False,
            },
        ]
    )


def test_kpis_and_deltas() -> None:
    df = _sample_df()
    prev = pd.DataFrame(
        [
            {
                "id": 99,
                "tx_date": pd.Timestamp("2026-03-01"),
                "tx_type": "Income",
                "category": "Salary",
                "merchant": "Acme Payroll",
                "account": "Main Checking",
                "amount": 2000.0,
                "notes": "",
                "is_recurring": True,
            },
            {
                "id": 100,
                "tx_date": pd.Timestamp("2026-03-05"),
                "tx_type": "Expense",
                "category": "Groceries",
                "merchant": "Whole Foods",
                "account": "Main Checking",
                "amount": 1000.0,
                "notes": "",
                "is_recurring": False,
            },
        ]
    )
    kpis = compute_kpis(df, prev)
    assert kpis.total_income == pytest.approx(4000.0)
    assert kpis.total_expenses == pytest.approx(1900.0)
    assert kpis.net_cashflow == pytest.approx(2100.0)
    assert kpis.savings_rate == pytest.approx(52.5)
    assert kpis.recurring_expenses == pytest.approx(1500.0)
    assert kpis.income_delta_pct == pytest.approx(100.0)
    assert kpis.expense_delta_pct == pytest.approx(90.0)


def test_filters_and_breakdowns() -> None:
    df = _sample_df()
    filtered = filter_transactions(
        df,
        start_date=date(2026, 4, 2),
        end_date=date(2026, 4, 7),
        search_query="whole",
    )
    assert len(filtered) == 2

    cats = category_breakdown(df, "Expense")
    assert cats.iloc[0]["category"] == "Housing & Rent"
    assert cats.iloc[1]["category"] == "Groceries"
    assert cats.iloc[1]["tx_count"] == 2

    merch = top_merchants(df, "Expense")
    assert merch.iloc[0]["merchant"] == "Oakwood Apt"
    assert merch.iloc[1]["visits"] == 2

    accts = account_summary(df)
    assert len(accts) == 2

    cash = monthly_cashflow(df)
    assert cash.iloc[0]["month"] == "2026-04"
    assert cash.iloc[0]["net"] == pytest.approx(2100.0)

    daily = daily_spend_trend(df, window=7)
    assert len(daily) == 5  # Apr 3..Apr 7 inclusive


def test_budget_vs_actual_and_empty_handling() -> None:
    df = _sample_df()
    budgets = pd.DataFrame(
        [
            {"category": "Groceries", "monthly_limit": 350.0},
            {"category": "Housing & Rent", "monthly_limit": 1600.0},
        ]
    )
    bva = budget_vs_actual(df, budgets, target_month="2026-04")
    groceries_row = bva.loc[bva["category"] == "Groceries"].iloc[0]
    assert groceries_row["spent"] == pytest.approx(400.0)
    assert groceries_row["status"] == "Over Budget"

    rent_row = bva.loc[bva["category"] == "Housing & Rent"].iloc[0]
    assert rent_row["status"] == "Near Limit"

    zero_limit = budget_vs_actual(df, pd.DataFrame([{'category': 'Groceries', 'monthly_limit': 0}]), '2026-04')
    assert zero_limit.iloc[0]['status'] == 'Over Budget'

    insights = financial_health_insights(df, budgets, target_month="2026-04")
    assert len(insights) >= 3

    empty_df = df.iloc[0:0].copy()
    empty_kpis = compute_kpis(empty_df)
    assert empty_kpis.tx_count == 0
    assert monthly_cashflow(empty_df).empty
    assert category_breakdown(empty_df).empty
    assert daily_spend_trend(empty_df).empty
