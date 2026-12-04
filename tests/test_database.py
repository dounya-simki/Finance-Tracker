"""Unit tests for the SQLite FinanceRepository."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from finance_app.database import FinanceRepository
from finance_app.auth import AuthRepository
from finance_app.seed import ensure_initial_demo_data, load_demo_dataset


@pytest.fixture()
def repo(tmp_path: Path) -> FinanceRepository:
    path = tmp_path / "test_finance.db"
    user = AuthRepository(path).register('owner@example.com', 'a long unique test password', 'Owner')
    return FinanceRepository(path, user.id)


def test_transaction_crud_lifecycle(repo: FinanceRepository) -> None:
    tx_id = repo.add_transaction(
        tx_date=date(2026, 5, 10),
        tx_type="Expense",
        category="Groceries",
        merchant="Whole Foods",
        amount=84.55,
        account="Main Checking",
        notes="Weekly groceries",
        is_recurring=False,
    )
    assert tx_id > 0

    df = repo.get_transactions_df()
    assert len(df) == 1
    assert df.iloc[0]["merchant"] == "Whole Foods"
    assert float(df.iloc[0]["amount"]) == pytest.approx(84.55)

    repo.update_transaction(
        tx_id=tx_id,
        tx_date="2026-05-11",
        tx_type="Expense",
        category="Dining & Coffee",
        merchant="Whole Foods Hot Bar",
        amount=19.25,
        account="Platinum Credit Card",
        notes="Lunch",
        is_recurring=True,
    )
    updated = repo.get_transactions_df()
    assert updated.iloc[0]["category"] == "Dining & Coffee"
    assert bool(updated.iloc[0]["is_recurring"]) is True
    assert float(updated.iloc[0]["amount"]) == pytest.approx(19.25)

    deleted = repo.delete_transactions([tx_id])
    assert deleted == 1
    assert repo.count_transactions() == 0


def test_validation_rejects_invalid_inputs(repo: FinanceRepository) -> None:
    with pytest.raises(ValueError):
        repo.add_transaction("2026-05-10", "InvalidType", "Groceries", "Store", 10.0)

    with pytest.raises(ValueError):
        repo.add_transaction("2026-05-10", "Expense", "Groceries", "Store", -5.0)

    with pytest.raises(ValueError):
        repo.add_transaction("2026-05-10", "Expense", "Groceries", "   ", 15.0)


def test_budgets_and_goals_crud(repo: FinanceRepository) -> None:
    repo.upsert_budget("Groceries", 500.0)
    repo.upsert_budget("Groceries", 600.0)
    budgets = repo.get_budgets_df()
    assert len(budgets) == 1
    assert float(budgets.iloc[0]["monthly_limit"]) == pytest.approx(600.0)

    repo.upsert_goal("Emergency Fund", 10000.0, 2500.0, "2027-01-01")
    goals = repo.get_goals_df()
    assert len(goals) == 1
    goal_id = int(goals.iloc[0]["id"])

    repo.contribute_to_goal(goal_id, 500.0)
    goals = repo.get_goals_df()
    assert float(goals.iloc[0]["current_amount"]) == pytest.approx(3000.0)

    # Withdrawal clamped at 0
    repo.contribute_to_goal(goal_id, -5000.0)
    goals = repo.get_goals_df()
    assert float(goals.iloc[0]["current_amount"]) == pytest.approx(0.0)

    repo.delete_budget("Groceries")
    repo.delete_goal(goal_id)
    assert repo.get_budgets_df().empty
    assert repo.get_goals_df().empty


def test_demo_seeding_is_idempotent(repo: FinanceRepository) -> None:
    assert ensure_initial_demo_data(repo) is True
    first_count = repo.count_transactions()
    assert first_count > 50
    assert ensure_initial_demo_data(repo) is False
    assert repo.count_transactions() == first_count

    replaced_count = load_demo_dataset(repo, replace=True)
    assert replaced_count == repo.count_transactions()


def test_demo_replacement_rolls_back_on_failure(repo, monkeypatch):
    repo.add_transaction('2026-12-01', 'Expense', 'Groceries', 'My data', 42)
    def fail(*args, **kwargs):
        raise ValueError('Simulated failure')
    monkeypatch.setattr(repo, 'upsert_goal', fail)
    with pytest.raises(ValueError):
        load_demo_dataset(repo, replace=True)
    assert repo.count_transactions() == 1
    assert repo.get_transactions_df().iloc[0].merchant == 'My data'
