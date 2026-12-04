"""Static configuration, category taxonomies, and theme palettes."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = Path(os.environ.get("FINSIGHT_DB_PATH", str(DATA_DIR / "finance.db")))


def get_db_path() -> Path:
    """Resolve the active SQLite database path (supports FINSIGHT_DB_PATH override)."""
    env_override = os.environ.get("FINSIGHT_DB_PATH")
    return Path(env_override) if env_override else DEFAULT_DB_PATH

CURRENCIES: dict[str, str] = {
    "USD ($)": "$",
    "INR (₹)": "₹",
    "EUR (€)": "€",
    "GBP (£)": "£",
    "Moroccan dirham (MAD)": "MAD ",
}

CURRENCY_CODES = ("USD", "INR", "EUR", "GBP", "MAD")
CURRENCY_SYMBOLS = dict(zip(CURRENCY_CODES, CURRENCIES.values()))


def currency_code(value: str) -> str:
    """Upgrade the legacy symbol preference to an ISO currency code."""
    if value in CURRENCY_CODES:
        return value
    return next((code for code, symbol in CURRENCY_SYMBOLS.items() if symbol == value), "USD")

TRANSACTION_TYPES: tuple[str, ...] = ("Income", "Expense", "Transfer")

INCOME_CATEGORIES: tuple[str, ...] = (
    "Salary",
    "Freelance",
    "Investments",
    "Bonus",
    "Refunds",
    "Other Income",
)

EXPENSE_CATEGORIES: tuple[str, ...] = (
    "Housing & Rent",
    "Groceries",
    "Dining & Coffee",
    "Utilities & Internet",
    "Transportation",
    "Healthcare",
    "Entertainment",
    "Shopping",
    "Subscriptions",
    "Travel",
    "Education",
    "Other Expense",
)

TRANSFER_CATEGORIES: tuple[str, ...] = (
    "Savings Transfer",
    "Investment Transfer",
    "Credit Card Payment",
)

CATEGORIES_BY_TYPE: dict[str, tuple[str, ...]] = {
    "Income": INCOME_CATEGORIES,
    "Expense": EXPENSE_CATEGORIES,
    "Transfer": TRANSFER_CATEGORIES,
}

ALL_CATEGORIES: tuple[str, ...] = (
    INCOME_CATEGORIES + EXPENSE_CATEGORIES + TRANSFER_CATEGORIES
)

DEFAULT_ACCOUNTS: tuple[str, ...] = (
    "Main Checking",
    "High-Yield Savings",
    "Platinum Credit Card",
    "Investment Brokerage",
    "Cash Wallet",
)

DEFAULT_BUDGETS: dict[str, float] = {
    "Housing & Rent": 1650.0,
    "Groceries": 520.0,
    "Dining & Coffee": 280.0,
    "Utilities & Internet": 210.0,
    "Transportation": 240.0,
    "Healthcare": 150.0,
    "Entertainment": 180.0,
    "Shopping": 250.0,
    "Subscriptions": 95.0,
}

CATEGORY_COLORS: dict[str, str] = {
    "Housing & Rent": "#6366F1",
    "Groceries": "#10B981",
    "Dining & Coffee": "#F59E0B",
    "Utilities & Internet": "#06B6D4",
    "Transportation": "#3B82F6",
    "Healthcare": "#EC4899",
    "Entertainment": "#8B5CF6",
    "Shopping": "#F97316",
    "Subscriptions": "#14B8A6",
    "Travel": "#84CC16",
    "Education": "#A855F7",
    "Other Expense": "#64748B",
    "Salary": "#10B981",
    "Freelance": "#34D399",
    "Investments": "#22D3EE",
    "Bonus": "#A3E635",
    "Refunds": "#38BDF8",
    "Other Income": "#94A3B8",
    "Savings Transfer": "#818CF8",
    "Investment Transfer": "#60A5FA",
    "Credit Card Payment": "#94A3B8",
}
