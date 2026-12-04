"""User-scoped SQLite persistence with atomic financial operations."""
from __future__ import annotations

import math
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from finance_app.config import CATEGORIES_BY_TYPE, CURRENCY_CODES, DEFAULT_BUDGETS, EXPENSE_CATEGORIES
from finance_app.storage import Store

TRANSACTION_COLUMNS = ['id', 'tx_date', 'tx_type', 'category', 'merchant', 'account', 'amount', 'notes', 'is_recurring', 'created_at']


def money(value: float, *, minimum: float = 0) -> float:
    number = float(value)
    if not math.isfinite(number) or abs(number) > 1_000_000_000_000:
        raise ValueError("Amount must be a finite number no greater than one trillion.")
    number = round(number, 2)
    if number < minimum:
        raise ValueError(f"Amount must be at least {minimum:.2f}.")
    return number


def text(value: str, label: str, limit: int = 200, *, required: bool = True) -> str:
    value = str(value or '').strip()
    if (required and not value) or len(value) > limit:
        raise ValueError(f"{label} must contain {'1' if required else '0'}–{limit} characters.")
    return value


class FinanceRepository(Store):
    """Every operation is constrained to a required, existing account ID."""
    def __init__(self, db_path: str | Path, user_id: int):
        super().__init__(db_path)
        if isinstance(user_id, bool) or not isinstance(user_id, int):
            raise ValueError("An authenticated user is required.")
        with self._connect() as conn:
            if not conn.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone():
                raise ValueError("An authenticated user is required.")
        self.user_id = user_id

    @staticmethod
    def _validate_tx_payload(tx_date, tx_type, category, merchant, account, amount):
        if tx_type not in CATEGORIES_BY_TYPE:
            raise ValueError("Choose a valid transaction type.")
        iso = tx_date.isoformat() if isinstance(tx_date, date) else str(tx_date).strip()
        date.fromisoformat(iso)
        category = text(category, 'Category')
        if category not in CATEGORIES_BY_TYPE[tx_type]:
            raise ValueError(f"Choose a {tx_type.lower()} category that matches the transaction type.")
        return iso, tx_type, category, text(merchant, 'Merchant'), text(account, 'Account'), money(amount, minimum=0.01)

    @classmethod
    def _tx_values(cls, record: dict) -> tuple:
        values = cls._validate_tx_payload(record['tx_date'], record['tx_type'], record['category'], record['merchant'], record.get('account', 'Main Checking'), record['amount'])
        recurring = record.get('is_recurring', False)
        if recurring not in (True, False, 0, 1):
            raise ValueError("Recurring must be true or false.")
        return (*values, text(record.get('notes', ''), 'Notes', 2000, required=False), int(recurring))

    def get_setting(self, key: str, default: str = '') -> str:
        with self._connect() as conn:
            row = conn.execute('SELECT value FROM app_settings WHERE user_id=? AND key=?', (self.user_id, key)).fetchone()
            return row['value'] if row else default

    def set_setting(self, key: str, value: str):
        if key == 'currency' and value not in CURRENCY_CODES:
            raise ValueError("Choose a supported currency.")
        with self._connect() as conn:
            conn.execute('INSERT INTO app_settings VALUES (?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value', (self.user_id, key, str(value)))

    def add_transaction(self, tx_date, tx_type, category, merchant, amount, account='Main Checking', notes='', is_recurring=False) -> int:
        values = self._tx_values(dict(tx_date=tx_date, tx_type=tx_type, category=category, merchant=merchant, amount=amount, account=account, notes=notes, is_recurring=is_recurring))
        with self._connect() as conn:
            cur = conn.execute('INSERT INTO transactions(user_id,tx_date,tx_type,category,merchant,account,amount,notes,is_recurring) VALUES (?,?,?,?,?,?,?,?,?)', (self.user_id, *values))
            return int(cur.lastrowid)

    def bulk_insert_transactions(self, records: list[dict[str, Any]], *, fingerprint: str | None = None) -> int:
        rows = [(self.user_id, *self._tx_values(record)) for record in records]
        if not rows:
            return 0
        with self._connect() as conn:
            if not conn.in_transaction:
                conn.execute('BEGIN IMMEDIATE')
            if fingerprint:
                cur = conn.execute('INSERT OR IGNORE INTO import_batches VALUES (?,?)', (self.user_id, fingerprint))
                if cur.rowcount == 0:
                    return 0
            conn.executemany('INSERT INTO transactions(user_id,tx_date,tx_type,category,merchant,account,amount,notes,is_recurring) VALUES (?,?,?,?,?,?,?,?,?)', rows)
        return len(rows)

    def update_transactions(self, records: list[dict]) -> None:
        """Validate the entire batch first; roll back on a missing or foreign ID."""
        rows = [(self._tx_values(record), int(record['id'])) for record in records]
        with self._connect() as conn:
            if not conn.in_transaction:
                conn.execute('BEGIN IMMEDIATE')
            for values, tx_id in rows:
                cur = conn.execute('UPDATE transactions SET tx_date=?,tx_type=?,category=?,merchant=?,account=?,amount=?,notes=?,is_recurring=? WHERE id=? AND user_id=?', (*values, tx_id, self.user_id))
                if cur.rowcount != 1:
                    raise ValueError("Transaction not found. Refresh the ledger and try again.")

    def update_transaction(self, tx_id, tx_date, tx_type, category, merchant, amount, account='Main Checking', notes='', is_recurring=False):
        self.update_transactions([dict(id=tx_id, tx_date=tx_date, tx_type=tx_type, category=category, merchant=merchant, amount=amount, account=account, notes=notes, is_recurring=is_recurring)])

    def delete_transactions(self, tx_ids: list[int]) -> int:
        if not tx_ids:
            return 0
        with self._connect() as conn:
            placeholders = ','.join('?' for _ in tx_ids)
            cur = conn.execute(f'DELETE FROM transactions WHERE user_id=? AND id IN ({placeholders})', (self.user_id, *map(int, tx_ids)))
            return cur.rowcount

    def get_transactions_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            rows = conn.execute('SELECT ' + ','.join(TRANSACTION_COLUMNS) + ' FROM transactions WHERE user_id=? ORDER BY tx_date DESC,id DESC', (self.user_id,)).fetchall()
        df = pd.DataFrame([dict(row) for row in rows], columns=TRANSACTION_COLUMNS)
        df['id'] = df['id'].astype('int64')
        df['tx_date'] = pd.to_datetime(df['tx_date'])
        df['amount'] = df['amount'].astype('float64')
        df['is_recurring'] = df['is_recurring'].astype('bool')
        return df

    def count_transactions(self) -> int:
        with self._connect() as conn:
            return conn.execute('SELECT count(*) FROM transactions WHERE user_id=?', (self.user_id,)).fetchone()[0]

    def get_budgets_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            rows = conn.execute('SELECT category,monthly_limit,updated_at FROM budgets WHERE user_id=? ORDER BY category', (self.user_id,)).fetchall()
        return pd.DataFrame([dict(row) for row in rows], columns=['category', 'monthly_limit', 'updated_at'])

    def upsert_budget(self, category: str, monthly_limit: float):
        if category not in EXPENSE_CATEGORIES:
            raise ValueError("Choose a valid expense category.")
        limit = money(monthly_limit)
        with self._connect() as conn:
            conn.execute("INSERT INTO budgets(user_id,category,monthly_limit) VALUES (?,?,?) ON CONFLICT(user_id,category) DO UPDATE SET monthly_limit=excluded.monthly_limit,updated_at=datetime('now')", (self.user_id, category, limit))

    def delete_budget(self, category: str):
        with self._connect() as conn:
            conn.execute('DELETE FROM budgets WHERE user_id=? AND category=?', (self.user_id, category))

    def ensure_default_budgets(self):
        with self._connect() as conn:
            conn.executemany('INSERT OR IGNORE INTO budgets(user_id,category,monthly_limit) VALUES (?,?,?)', [(self.user_id, cat, limit) for cat, limit in DEFAULT_BUDGETS.items()])

    def get_goals_df(self) -> pd.DataFrame:
        columns = ['id', 'name', 'target_amount', 'current_amount', 'target_date', 'created_at']
        with self._connect() as conn:
            rows = conn.execute('SELECT ' + ','.join(columns) + ' FROM savings_goals WHERE user_id=? ORDER BY id', (self.user_id,)).fetchall()
        return pd.DataFrame([dict(row) for row in rows], columns=columns)

    def upsert_goal(self, name, target_amount, current_amount=0.0, target_date=''):
        name = text(name, 'Goal name')
        target = money(target_amount, minimum=0.01)
        current = money(current_amount)
        if target_date:
            date.fromisoformat(target_date)
        with self._connect() as conn:
            conn.execute('INSERT INTO savings_goals(user_id,name,target_amount,current_amount,target_date) VALUES (?,?,?,?,?) ON CONFLICT(user_id,name) DO UPDATE SET target_amount=excluded.target_amount,current_amount=excluded.current_amount,target_date=excluded.target_date', (self.user_id, name, target, current, target_date))

    @staticmethod
    def _goal_values(name, target_amount, current_amount, target_date):
        name = text(name, 'Goal name')
        target = money(target_amount, minimum=0.01)
        current = money(current_amount)
        target_date = str(target_date or '').strip()
        if target_date:
            date.fromisoformat(target_date)
        return name, target, current, target_date

    def create_goal(self, name, target_amount, current_amount=0.0, target_date='') -> int:
        values = self._goal_values(name, target_amount, current_amount, target_date)
        try:
            with self._connect() as conn:
                cur = conn.execute('INSERT INTO savings_goals(user_id,name,target_amount,current_amount,target_date) VALUES (?,?,?,?,?)', (self.user_id, *values))
                return int(cur.lastrowid)
        except sqlite3.IntegrityError:
            raise ValueError("A goal with this name already exists. Edit that goal instead.") from None

    def update_goal(self, goal_id: int, name, target_amount, current_amount, target_date=''):
        values = self._goal_values(name, target_amount, current_amount, target_date)
        try:
            with self._connect() as conn:
                cur = conn.execute('UPDATE savings_goals SET name=?,target_amount=?,current_amount=?,target_date=? WHERE id=? AND user_id=?', (*values, int(goal_id), self.user_id))
                if cur.rowcount != 1:
                    raise ValueError("Savings goal not found.")
        except sqlite3.IntegrityError:
            raise ValueError("Another goal already uses this name.") from None

    def contribute_to_goal(self, goal_id: int, delta: float):
        delta = money(delta, minimum=-1_000_000_000_000)
        with self._connect() as conn:
            if not conn.in_transaction:
                conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT current_amount FROM savings_goals WHERE id=? AND user_id=?', (goal_id, self.user_id)).fetchone()
            if not row:
                raise ValueError("Savings goal not found.")
            updated = money(max(0, row['current_amount'] + delta))
            conn.execute('UPDATE savings_goals SET current_amount=? WHERE id=? AND user_id=?', (updated, goal_id, self.user_id))

    def delete_goal(self, goal_id: int):
        with self._connect() as conn:
            conn.execute('DELETE FROM savings_goals WHERE id=? AND user_id=?', (goal_id, self.user_id))

    def clear_all_data(self):
        with self._connect() as conn:
            for table in ('transactions', 'budgets', 'savings_goals', 'import_batches'):
                conn.execute(f'DELETE FROM {table} WHERE user_id=?', (self.user_id,))
