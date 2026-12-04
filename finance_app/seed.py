"""Realistic sample dataset generator for first-run experience and demos."""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from finance_app.database import FinanceRepository


def _month_shift(anchor: date, months_back: int) -> tuple[int, int]:
    year = anchor.year
    month = anchor.month - months_back
    while month <= 0:
        month += 12
        year -= 1
    return year, month


def _safe_day(year: int, month: int, day: int) -> date:
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    max_day = (next_month - timedelta(days=1)).day
    return date(year, month, min(day, max_day))


def generate_sample_transactions(
    anchor_date: date | None = None,
    months: int = 6,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Build 6 months of realistic income, recurring bills, and daily spend."""
    today = anchor_date or date.today()
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []

    merchants_by_category: dict[str, list[tuple[str, tuple[float, float], str]]] = {
        "Groceries": [
            ("Whole Foods Market", (58, 135), "Main Checking"),
            ("Trader Joe's", (42, 95), "Platinum Credit Card"),
            ("Fresh Market Co.", (35, 88), "Main Checking"),
        ],
        "Dining & Coffee": [
            ("Blue Bottle Coffee", (6, 16), "Platinum Credit Card"),
            ("Sweetgreen", (15, 28), "Platinum Credit Card"),
            ("Osteria Local", (42, 95), "Platinum Credit Card"),
            ("Artisan Bakery", (9, 22), "Cash Wallet"),
        ],
        "Transportation": [
            ("Metro Transit Pass", (32, 48), "Main Checking"),
            ("Uber Ride", (14, 38), "Platinum Credit Card"),
            ("City Fuel Station", (36, 62), "Platinum Credit Card"),
        ],
        "Entertainment": [
            ("AMC Cinema", (18, 42), "Platinum Credit Card"),
            ("Concert Tickets", (45, 95), "Platinum Credit Card"),
            ("Steam Store", (15, 45), "Platinum Credit Card"),
        ],
        "Shopping": [
            ("Amazon", (22, 110), "Platinum Credit Card"),
            ("Uniqlo", (38, 92), "Platinum Credit Card"),
            ("Apple Store", (29, 89), "Platinum Credit Card"),
        ],
        "Healthcare": [
            ("City Pharmacy", (14, 48), "Main Checking"),
            ("Dental Wellness", (45, 110), "Main Checking"),
        ],
    }

    for m_back in range(months - 1, -1, -1):
        yr, mo = _month_shift(today, m_back)
        is_current_month = m_back == 0

        # Bi-monthly or monthly salary
        for pay_day, pay_amt in [(1, 3150.0), (15, 3150.0)]:
            dt = _safe_day(yr, mo, pay_day)
            if dt <= today:
                records.append(
                    {
                        "tx_date": dt.isoformat(),
                        "tx_type": "Income",
                        "category": "Salary",
                        "merchant": "Acme Tech Payroll",
                        "account": "Main Checking",
                        "amount": pay_amt,
                        "notes": "Bi-monthly direct deposit",
                        "is_recurring": True,
                    }
                )

        # Occasional freelance / dividend income
        if m_back in (1, 3, 4):
            dt = _safe_day(yr, mo, 21)
            if dt <= today:
                records.append(
                    {
                        "tx_date": dt.isoformat(),
                        "tx_type": "Income",
                        "category": "Freelance",
                        "merchant": "Design Advisory Retainer",
                        "account": "Main Checking",
                        "amount": float(rng.choice([450, 650, 820])),
                        "notes": "Consulting project",
                        "is_recurring": False,
                    }
                )

        # Fixed recurring bills
        fixed_bills = [
            (2, "Housing & Rent", "Oakwood Apartments", 1625.0, "Main Checking"),
            (6, "Utilities & Internet", "ConEd Electric & Gas", round(rng.uniform(95, 138), 2), "Main Checking"),
            (8, "Utilities & Internet", "Fiber Gigabit Internet", 75.0, "Platinum Credit Card"),
            (10, "Subscriptions", "Cloud Storage & AI Pro", 34.99, "Platinum Credit Card"),
            (12, "Subscriptions", "Spotify & Streaming", 28.98, "Platinum Credit Card"),
            (18, "Subscriptions", "Equinox Digital Fitness", 24.00, "Platinum Credit Card"),
        ]
        for day_num, cat, merch, amt, acct in fixed_bills:
            dt = _safe_day(yr, mo, day_num)
            if dt <= today:
                records.append(
                    {
                        "tx_date": dt.isoformat(),
                        "tx_type": "Expense",
                        "category": cat,
                        "merchant": merch,
                        "account": acct,
                        "amount": amt,
                        "notes": "Auto-pay recurring",
                        "is_recurring": True,
                    }
                )

        # Monthly savings transfer
        tx_dt = _safe_day(yr, mo, 16)
        if tx_dt <= today:
            records.append(
                {
                    "tx_date": tx_dt.isoformat(),
                    "tx_type": "Transfer",
                    "category": "Savings Transfer",
                    "merchant": "High-Yield Savings Auto-Save",
                    "account": "High-Yield Savings",
                    "amount": 900.0,
                    "notes": "Automated monthly goal contribution",
                    "is_recurring": True,
                }
            )

        # Variable daily spending
        max_day = today.day if is_current_month else _safe_day(yr, mo, 31).day
        variable_counts = {
            "Groceries": 5,
            "Dining & Coffee": 8,
            "Transportation": 4,
            "Entertainment": 2,
            "Shopping": 3,
            "Healthcare": 1,
        }
        for cat, count in variable_counts.items():
            scaled_count = max(1, round(count * (max_day / 28.0))) if is_current_month else count
            for _ in range(scaled_count):
                day_choice = rng.randint(1, max(1, max_day))
                dt = _safe_day(yr, mo, day_choice)
                merch, (low, high), acct = rng.choice(merchants_by_category[cat])
                records.append(
                    {
                        "tx_date": dt.isoformat(),
                        "tx_type": "Expense",
                        "category": cat,
                        "merchant": merch,
                        "account": acct,
                        "amount": round(rng.uniform(low, high), 2),
                        "notes": "",
                        "is_recurring": False,
                    }
                )

    return records


def ensure_initial_demo_data(repo: FinanceRepository) -> bool:
    """Populate realistic demo data once on a brand-new database."""
    if repo.get_setting("demo_initialized", "0") == "1":
        return False
    if repo.count_transactions() > 0:
        repo.set_setting("demo_initialized", "1")
        return False
    load_demo_dataset(repo)
    return True


def load_demo_dataset(repo: FinanceRepository, replace: bool = False) -> int:
    """Seed transactions, default budgets, and sample savings goals."""
    with repo.atomic():
        return _load_demo_dataset(repo, replace)


def _load_demo_dataset(repo: FinanceRepository, replace: bool) -> int:
    if replace:
        repo.clear_all_data()

    txs = generate_sample_transactions()
    inserted = repo.bulk_insert_transactions(txs)
    repo.ensure_default_budgets()

    today = date.today()
    sample_goals = [
        ("Emergency Fund (6 Mo)", 15000.0, 11400.0, date(today.year + 1, 6, 30).isoformat()),
        ("Japan Autumn Trip", 4500.0, 2850.0, date(today.year + 1, 10, 15).isoformat()),
        ("Index Fund Milestone", 25000.0, 18200.0, date(today.year + 2, 1, 1).isoformat()),
        ("Workstation Upgrade", 2400.0, 1650.0, date(today.year + 1, 3, 1).isoformat()),
    ]
    for name, target, current, dt in sample_goals:
        repo.upsert_goal(name=name, target_amount=target, current_amount=current, target_date=dt)

    repo.set_setting("demo_initialized", "1")
    return inserted
