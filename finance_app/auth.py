"""Password authentication and revocable server-side sessions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass

from finance_app.storage import Store

IDLE_SECONDS = 30 * 60
MAX_SESSION_SECONDS = 12 * 60 * 60
LOGIN_ERROR = "Unable to sign in. Check your email and password, or try again later."


def normalize_email(email: str) -> str:
    email = email.strip().casefold()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Enter a valid email address.")
    return email


def hash_password(password: str) -> str:
    if not 15 <= len(password) <= 128:
        raise ValueError("Use a password between 15 and 128 characters.")
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=131072, r=8, p=1, maxmem=268435456)
    return 'scrypt$' + base64.b64encode(salt).decode() + '$' + base64.b64encode(key).decode()


def verify_password(password: str, encoded: str) -> bool:
    if len(password) > 128:
        return False
    try:
        method, salt, expected = encoded.split('$')
        if method != 'scrypt':
            return False
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=131072, r=8, p=1, maxmem=268435456)
        return hmac.compare_digest(actual, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


@dataclass(frozen=True)
class User:
    id: int
    email: str
    display_name: str
    session_version: int


class AuthRepository(Store):
    def register(self, email: str, password: str, display_name: str) -> User:
        email = normalize_email(email)
        display_name = self.validate_name(display_name)
        encoded = hash_password(password)
        try:
            with self._connect() as conn:
                cur = conn.execute("INSERT INTO users(email,display_name,password_hash) VALUES (?,?,?)", (email, display_name, encoded))
                return User(int(cur.lastrowid), email, display_name, 1)
        except sqlite3.IntegrityError:
            raise ValueError("Unable to create this account. Try signing in or use another email address.") from None

    @staticmethod
    def validate_name(name: str) -> str:
        name = name.strip()
        if not name or len(name) > 80:
            raise ValueError("Display name must contain 1–80 characters.")
        return name

    def get_user(self, user_id: int) -> User | None:
        with self._connect() as conn:
            row = conn.execute("SELECT id,email,display_name,session_version FROM users WHERE id=?", (user_id,)).fetchone()
        return User(**dict(row)) if row else None

    def login(self, email: str, password: str, *, now: float | None = None) -> User:
        now = time.time() if now is None else now
        try:
            email = normalize_email(email)
        except ValueError:
            raise ValueError(LOGIN_ERROR) from None
        result = None
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            attempt = conn.execute("SELECT * FROM login_attempts WHERE email=?", (email,)).fetchone()
            if attempt and attempt['locked_until'] > now:
                raise ValueError(LOGIN_ERROR)
            row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            # Match the expensive verification path for unknown email addresses.
            encoded = row['password_hash'] if row else 'scrypt$AAAAAAAAAAAAAAAAAAAAAA==$' + base64.b64encode(bytes(64)).decode()
            valid = verify_password(password, encoded)
            if row and valid:
                conn.execute("DELETE FROM login_attempts WHERE email=?", (email,))
                result = User(row['id'], row['email'], row['display_name'], row['session_version'])
            else:
                in_window = attempt and now - attempt['window_start'] < 900
                start = attempt['window_start'] if in_window else now
                failures = attempt['failures'] + 1 if in_window else 1
                conn.execute("""INSERT INTO login_attempts VALUES (?,?,?,?) ON CONFLICT(email)
                    DO UPDATE SET failures=excluded.failures,window_start=excluded.window_start,locked_until=excluded.locked_until""",
                    (email, failures, start, now + 900 if failures >= 5 else 0))
        if result is None:
            raise ValueError(LOGIN_ERROR)
        return result

    def update_name(self, user_id: int, name: str):
        name = self.validate_name(name)
        with self._connect() as conn:
            conn.execute("UPDATE users SET display_name=? WHERE id=?", (name, user_id))

    def change_password(self, user_id: int, current: str, new: str):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not verify_password(current, row['password_hash']):
                raise ValueError("Current password is incorrect.")
            conn.execute("UPDATE users SET password_hash=?,session_version=session_version+1 WHERE id=?", (hash_password(new), user_id))

    def reset_password(self, email: str, new: str):
        encoded = hash_password(new)
        with self._connect() as conn:
            cur = conn.execute("UPDATE users SET password_hash=?,session_version=session_version+1 WHERE email=?", (encoded, normalize_email(email)))
            if not cur.rowcount:
                raise ValueError("Account not found.")
            conn.execute("DELETE FROM login_attempts WHERE email=?", (normalize_email(email),))


def create_session(user: User, *, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    return dict(user_id=user.id, version=user.session_version, started=now, last_active=now)


def session_user(auth: AuthRepository, session: dict | None, *, now: float | None = None, touch: bool = True) -> User | None:
    now = time.time() if now is None else now
    if not session or now - session['last_active'] >= IDLE_SECONDS or now - session['started'] >= MAX_SESSION_SECONDS:
        return None
    user = auth.get_user(session['user_id'])
    if not user or user.session_version != session['version']:
        return None
    if touch:
        session['last_active'] = now
    return user


def clear_session(state):
    for key in list(state):
        del state[key]
