"""Cross-account access, session revocation, atomic writes, and input boundaries."""
import sqlite3
from datetime import date

import pytest

from finance_app.auth import (AuthRepository, create_session, hash_password,
    verify_password, session_user, IDLE_SECONDS, MAX_SESSION_SECONDS)
from finance_app.database import FinanceRepository

PASSWORD = 'my very long test passphrase'


@pytest.fixture
def accounts(tmp_path):
    path = tmp_path / 'private.db'
    auth = AuthRepository(path)
    alice = auth.register('Alice@example.com', PASSWORD, 'Alice')
    bob = auth.register('bob@example.com', PASSWORD, 'Bob')
    return auth, alice, bob, FinanceRepository(path, alice.id), FinanceRepository(path, bob.id)


def record(**overrides):
    data = dict(tx_date=date.today().isoformat(), tx_type='Expense', category='Groceries', merchant='Market', account='Cash Wallet', amount=10, notes='', is_recurring=False)
    return data | overrides


def test_private_data_and_foreign_ids(accounts):
    auth, alice, bob, a, b = accounts
    tx_id = a.add_transaction(**record())
    a.upsert_budget('Groceries', 500)
    a.upsert_goal('House', 10000, 100)
    goal_id = int(a.get_goals_df().iloc[0].id)
    a.set_setting('currency', 'MAD')
    assert b.get_transactions_df().empty and b.get_budgets_df().empty and b.get_goals_df().empty
    assert b.get_setting('currency', 'USD') == 'USD'
    assert b.delete_transactions([tx_id]) == 0
    with pytest.raises(ValueError):
        b.update_transaction(tx_id, **record(amount=99))
    with pytest.raises(ValueError):
        b.contribute_to_goal(goal_id, 100)
    b.delete_goal(goal_id)
    b.delete_budget('Groceries')
    b.clear_all_data()
    assert a.count_transactions() == 1
    assert len(a.get_goals_df()) == len(a.get_budgets_df()) == 1
    # Names and categories can be reused by another user.
    b.upsert_goal('House', 100)
    b.upsert_budget('Groceries', 20)
    assert float(a.get_budgets_df().iloc[0].monthly_limit) == 500
    assert float(a.get_goals_df().iloc[0].target_amount) == 10000
    with pytest.raises(ValueError):
        FinanceRepository(a.db_path, 999999)


def test_atomic_edits_and_import_idempotency(accounts):
    _, _, _, a, b = accounts
    first = a.add_transaction(**record())
    foreign = b.add_transaction(**record())
    with pytest.raises(ValueError):
        a.update_transactions([record(id=first, amount=200), record(id=foreign, amount=200)])
    assert a.get_transactions_df().iloc[0].amount == 10
    with pytest.raises(ValueError):
        a.update_transactions([record(id=first, amount=200), record(id=first, amount=float('inf'))])
    assert a.get_transactions_df().iloc[0].amount == 10
    assert a.bulk_insert_transactions([record()], fingerprint='upload') == 1
    assert a.bulk_insert_transactions([record()], fingerprint='upload') == 0
    assert b.bulk_insert_transactions([record()], fingerprint='upload') == 1
    with pytest.raises(ValueError):
        a.bulk_insert_transactions([record(), record(amount=float('nan'))])
    assert a.count_transactions() == 2


@pytest.mark.parametrize('amount', [float('nan'), float('inf'), -1, 0, 0.001, 10**15])
def test_invalid_amounts(accounts, amount):
    repo = accounts[3]
    with pytest.raises(ValueError):
        repo.add_transaction(**record(amount=amount))
    with pytest.raises(ValueError):
        repo.upsert_goal('Invalid', amount)


def test_bad_categories_and_dates(accounts):
    repo = accounts[3]
    for changes in [dict(category='Salary'), dict(tx_date='not-a-date'), dict(merchant=''), dict(notes='x'*2001)]:
        with pytest.raises(ValueError):
            repo.add_transaction(**record(**changes))
    for amount in [float('nan'), float('inf'), -1]:
        with pytest.raises(ValueError):
            repo.upsert_budget('Groceries', amount)
    assert repo.count_transactions() == 0


def test_hashing_and_registration(accounts):
    auth, alice, _, _, _ = accounts
    encoded = hash_password(PASSWORD)
    assert PASSWORD not in encoded
    assert hash_password(PASSWORD) != encoded
    assert verify_password(PASSWORD, encoded)
    assert not verify_password('wrong', encoded)
    assert not verify_password('wrong', 'malformed')
    assert auth.login(' ALICE@EXAMPLE.COM ', PASSWORD).id == alice.id
    with pytest.raises(ValueError):
        auth.register('alice@example.com', PASSWORD, 'Duplicate')
    for invalid in ['', 'a'*14, 'a'*129]:
        with pytest.raises(ValueError):
            hash_password(invalid)


def test_throttle_persists_and_recovers(accounts):
    auth, alice, _, _, _ = accounts
    for _ in range(5):
        with pytest.raises(ValueError, match='Unable to sign in'):
            auth.login(alice.email, 'wrong', now=1000)
    reloaded = AuthRepository(auth.db_path)
    with pytest.raises(ValueError):
        reloaded.login(alice.email, PASSWORD, now=1001)
    assert reloaded.login(alice.email, PASSWORD, now=1901).id == alice.id
    with pytest.raises(ValueError, match='Unable to sign in'):
        auth.login('unknown@example.com', PASSWORD)


def test_session_limits_and_password_revocation(accounts):
    auth, alice, _, _, _ = accounts
    session = create_session(alice, now=1000)
    assert session_user(auth, session, now=1001)
    assert session_user(auth, session, now=1001 + IDLE_SECONDS) is None
    session = create_session(alice, now=1000)
    session['last_active'] = 1000 + MAX_SESSION_SECONDS - 1
    assert session_user(auth, session, now=1000 + MAX_SESSION_SECONDS) is None
    session = create_session(alice)
    with pytest.raises(ValueError):
        auth.change_password(alice.id, 'wrong', PASSWORD + ' new')
    assert session_user(auth, session)
    auth.change_password(alice.id, PASSWORD, PASSWORD + ' new')
    assert session_user(auth, session) is None
    new_user = auth.login(alice.email, PASSWORD + ' new')
    new_session = create_session(new_user)
    auth.reset_password(alice.email, PASSWORD)
    assert session_user(auth, new_session) is None
