"""Versioned SQLite schema and backups; legacy rows remain unclaimed."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from finance_app.config import currency_code

SCHEMA_VERSION = 1
FINANCE_SCHEMA = {
    "transactions": """id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id), tx_date TEXT NOT NULL,
        tx_type TEXT NOT NULL CHECK(tx_type IN ('Income','Expense','Transfer')),
        category TEXT NOT NULL, merchant TEXT NOT NULL, account TEXT NOT NULL,
        amount REAL NOT NULL CHECK(amount > 0), notes TEXT NOT NULL DEFAULT '',
        is_recurring INTEGER NOT NULL DEFAULT 0 CHECK(is_recurring IN (0,1)),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))""",
    "budgets": """user_id INTEGER REFERENCES users(id), category TEXT NOT NULL,
        monthly_limit REAL NOT NULL CHECK(monthly_limit >= 0),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE(user_id,category)""",
    "savings_goals": """id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id), name TEXT NOT NULL,
        target_amount REAL NOT NULL CHECK(target_amount > 0),
        current_amount REAL NOT NULL DEFAULT 0 CHECK(current_amount >= 0),
        target_date TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(user_id,name)""",
    "app_settings": """user_id INTEGER REFERENCES users(id), key TEXT NOT NULL,
        value TEXT NOT NULL, UNIQUE(user_id,key)""",
}


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self):
        active = getattr(self, '_transaction_connection', None)
        if active is not None:
            yield active
            return
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def atomic(self):
        """Group repository operations into one commit or rollback."""
        previous = getattr(self, '_transaction_connection', None)
        with self._connect() as conn:
            if not conn.in_transaction:
                conn.execute('BEGIN IMMEDIATE')
            self._transaction_connection = conn
            try:
                yield
            finally:
                self._transaction_connection = previous

    def backup(self) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.db_path.with_name(f"{self.db_path.name}.{stamp}.backup")
        with self._connect() as source:
            destination = sqlite3.connect(str(target))
            try:
                source.backup(destination)
            finally:
                destination.close()
        return target

    def init_db(self):
        with self._connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            has_legacy = conn.execute("SELECT 1 FROM sqlite_master WHERE name='transactions'").fetchone()
        if version > SCHEMA_VERSION:
            raise RuntimeError("This database needs a newer version of FinSight.")
        if version == SCHEMA_VERSION:
            return
        if has_legacy:
            self.backup()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Another process may have migrated while we waited for the lock.
            if conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
                return
            conn.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
                session_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now')))""")
            for table, definition in FINANCE_SCHEMA.items():
                columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
                if columns and "user_id" not in columns:
                    conn.execute(f"ALTER TABLE {table} RENAME TO legacy_{table}")
                    conn.execute(f"CREATE TABLE {table} ({definition})")
                    names = ','.join(columns)
                    conn.execute(f"INSERT INTO {table} ({names}) SELECT {names} FROM legacy_{table}")
                    conn.execute(f"DROP TABLE legacy_{table}")
                else:
                    conn.execute(f"CREATE TABLE IF NOT EXISTS {table} ({definition})")
            for row in conn.execute("SELECT rowid,value FROM app_settings WHERE key='currency'").fetchall():
                conn.execute("UPDATE app_settings SET value=? WHERE rowid=?", (currency_code(row['value']), row['rowid']))
            conn.execute("CREATE INDEX IF NOT EXISTS idx_owner_date ON transactions(user_id,tx_date)")
            conn.execute("""CREATE TABLE login_attempts (
                email TEXT PRIMARY KEY, failures INTEGER NOT NULL,
                window_start REAL NOT NULL, locked_until REAL NOT NULL DEFAULT 0)""")
            conn.execute("""CREATE TABLE import_batches (
                user_id INTEGER NOT NULL REFERENCES users(id), fingerprint TEXT NOT NULL,
                PRIMARY KEY(user_id,fingerprint))""")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def assign_legacy(self, email: str) -> bool:
        """Local-admin operation only. Never exposed in the web interface."""
        self.backup()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = conn.execute("SELECT id FROM users WHERE email=?", (email.strip().casefold(),)).fetchone()
            if not user:
                raise ValueError("Register the designated account before assigning records.")
            owner = user['id']
            count = sum(conn.execute(f"SELECT count(*) FROM {table} WHERE user_id IS NULL").fetchone()[0] for table in FINANCE_SCHEMA)
            if not count:
                return False
            # Refuse ambiguous merges instead of overwriting the owner's work.
            for table in FINANCE_SCHEMA:
                if conn.execute(f"SELECT 1 FROM {table} WHERE user_id=? LIMIT 1", (owner,)).fetchone():
                    raise ValueError("The owner account must be empty. Use a fresh account to preserve both datasets.")
            for table in FINANCE_SCHEMA:
                conn.execute(f"UPDATE {table} SET user_id=? WHERE user_id IS NULL", (owner,))
            return True
