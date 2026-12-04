"""Legacy migration, backups, rollback, and explicit owner assignment."""
import sqlite3

import pytest

from finance_app.auth import AuthRepository
from finance_app.database import FinanceRepository
from finance_app.storage import FINANCE_SCHEMA, Store


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / 'legacy.db'
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT,tx_date TEXT NOT NULL,
          tx_type TEXT NOT NULL,category TEXT NOT NULL,merchant TEXT NOT NULL,account TEXT NOT NULL,
          amount REAL NOT NULL,notes TEXT NOT NULL DEFAULT '',is_recurring INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE budgets(category TEXT PRIMARY KEY,monthly_limit REAL NOT NULL,updated_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE savings_goals(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE NOT NULL,
          target_amount REAL NOT NULL,current_amount REAL NOT NULL DEFAULT 0,target_date TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        INSERT INTO transactions(tx_date,tx_type,category,merchant,account,amount) VALUES ('2026-12-01','Expense','Groceries','Legacy market','Cash Wallet',42);
        INSERT INTO budgets(category,monthly_limit) VALUES ('Groceries',500);
        INSERT INTO savings_goals(name,target_amount) VALUES ('House',10000);
        INSERT INTO app_settings VALUES ('currency','€');
        """)
    return path


def test_migration_and_explicit_assignment(legacy):
    auth = AuthRepository(legacy)
    backup = list(legacy.parent.glob('*.backup'))
    assert len(backup) == 1
    with sqlite3.connect(backup[0]) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM transactions').fetchone()[0] == 1
    alice = auth.register('alice@example.com', 'long enough test passphrase', 'Alice')
    bob = auth.register('bob@example.com', 'long enough test passphrase', 'Bob')
    a, b = FinanceRepository(legacy, alice.id), FinanceRepository(legacy, bob.id)
    assert a.count_transactions() == b.count_transactions() == 0
    with pytest.raises(ValueError):
        auth.assign_legacy('missing@example.com')
    assert auth.assign_legacy(alice.email)
    assert a.count_transactions() == 1 and b.count_transactions() == 0
    assert a.get_setting('currency') == 'EUR'
    assert len(a.get_goals_df()) == len(a.get_budgets_df()) == 1
    assert not auth.assign_legacy(bob.email)
    AuthRepository(legacy)
    assert a.count_transactions() == 1


def test_migration_rolls_back_on_failure(legacy, monkeypatch):
    monkeypatch.setitem(FINANCE_SCHEMA, 'savings_goals', 'invalid SQL definition (')
    with pytest.raises(sqlite3.OperationalError):
        Store(legacy)
    with sqlite3.connect(legacy) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM transactions').fetchone()[0] == 1
        assert 'user_id' not in [r[1] for r in conn.execute('PRAGMA table_info(transactions)')]
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'legacy_%'").fetchone()[0] == 0


def test_assignment_refuses_to_overwrite_existing_records(legacy):
    auth = AuthRepository(legacy)
    user = auth.register('owner@example.com', 'long enough test passphrase', 'Owner')
    repo = FinanceRepository(legacy, user.id)
    repo.upsert_budget('Groceries', 20)
    with pytest.raises(ValueError):
        auth.assign_legacy(user.email)
    assert repo.count_transactions() == 0
    with sqlite3.connect(legacy) as conn:
        assert conn.execute('SELECT count(*) FROM transactions WHERE user_id IS NULL').fetchone()[0] == 1
