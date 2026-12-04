"""Tests for the bug fixes and features added in the enhancement pass."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from finance_app.analytics import changed_ledger_rows, goal_projection, unbudgeted_spending
from finance_app.auth import AuthRepository, create_session
from finance_app.csv_io import _parse_amount, ambiguous_date_count, parse_transactions_csv
from finance_app.database import FinanceRepository
from finance_app.filters import resolve_date_window

APP_PATH = Path(__file__).resolve().parent.parent / 'app.py'
PASSWORD = 'a sufficiently long test password'


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    path = tmp_path / 'enh.db'
    monkeypatch.setenv('FINSIGHT_DB_PATH', str(path))
    auth = AuthRepository(path)
    user = auth.register('owner@example.com', PASSWORD, 'Owner')
    return auth, user, FinanceRepository(path, user.id)


def by_label(elements, label):
    return next(el for el in elements if el.label == label)


def signed_in(workspace, page=None):
    app = AppTest.from_file(str(APP_PATH), default_timeout=30)
    app.session_state['auth'] = create_session(workspace[1])
    app.run()
    if page:
        by_label(app.sidebar.radio, 'Navigate').set_value(page).run()
    assert not app.exception
    return app


# --- filters -------------------------------------------------------------

def test_calendar_presets_compare_with_previous_calendar_period():
    today = date(2026, 12, 4)
    assert resolve_date_window('This Month', None, None, today=today) == (
        date(2026, 12, 1), today, date(2026, 11, 1), date(2026, 11, 4))
    # Short months clamp the comparison day.
    assert resolve_date_window('This Month', None, None, today=date(2026, 3, 31))[2:] == (
        date(2026, 2, 1), date(2026, 2, 28))
    assert resolve_date_window('This Month', None, None, today=date(2026, 1, 15))[2:] == (
        date(2025, 12, 1), date(2025, 12, 15))
    assert resolve_date_window('Year to Date', None, None, today=today)[2:] == (
        date(2025, 1, 1), date(2025, 12, 4))


# --- analytics -----------------------------------------------------------

def test_goal_projection_states():
    today = date(2026, 12, 4)
    done = goal_projection(500, 500, '2027-01-01', today)
    assert done.state == 'Completed' and done.remaining == 0
    late = goal_projection(100, 500, '2026-11-01', today)
    assert late.state == 'Overdue' and late.remaining == 400
    none = goal_projection(100, 500, '', today)
    assert none.state == 'No Deadline' and none.monthly_needed is None
    pace = goal_projection(0, 1200, '2027-11-30', today)
    assert pace.state == 'On Track' and pace.months_left == 12 and pace.monthly_needed == 100


def test_unbudgeted_spending_lists_only_unbudgeted_categories():
    df = pd.DataFrame({
        'tx_date': pd.to_datetime(['2026-12-01', '2026-12-02', '2026-11-30', '2026-12-03']),
        'tx_type': ['Expense', 'Expense', 'Expense', 'Income'],
        'category': ['Groceries', 'Travel', 'Travel', 'Salary'],
        'amount': [50.0, 120.0, 99.0, 1000.0],
    })
    budgets = pd.DataFrame({'category': ['Groceries'], 'monthly_limit': [100.0]})
    out = unbudgeted_spending(df, budgets, '2026-12')
    assert out.to_dict('records') == [{'category': 'Travel', 'spent': 120.0, 'tx_count': 1}]


def test_changed_ledger_rows_detects_only_edits():
    original = pd.DataFrame({
        'id': [1, 2], 'tx_date': [date(2026, 1, 1), date(2026, 1, 2)], 'tx_type': ['Expense'] * 2,
        'category': ['Groceries'] * 2, 'merchant': ['A', 'B'], 'account': ['Main Checking'] * 2,
        'amount': [10.0, 20.0], 'notes': ['', None], 'is_recurring': [False, False],
    })
    edited = original.copy()
    assert changed_ledger_rows(original, edited) == []
    edited.loc[1, 'amount'] = 25.0
    edited.loc[0, 'notes'] = None  # '' -> None is not a change
    changes = changed_ledger_rows(original, edited)
    assert [int(c['id']) for c in changes] == [2]


# --- repository ----------------------------------------------------------

def test_create_and_update_goal(workspace):
    _, _, repo = workspace
    first = repo.create_goal('Trip', 1000, 100, '2027-06-01')
    second = repo.create_goal('Laptop', 2000)
    with pytest.raises(ValueError):
        repo.create_goal('Trip', 50)
    repo.update_goal(first, 'Japan trip', 1500, 200, '')
    goals = repo.get_goals_df().set_index('id')
    assert goals.loc[first, 'name'] == 'Japan trip'
    assert goals.loc[first, 'target_amount'] == 1500
    assert goals.loc[first, 'target_date'] == ''
    with pytest.raises(ValueError):
        repo.update_goal(second, 'Japan trip', 1, 0)
    with pytest.raises(ValueError):
        repo.update_goal(9999, 'Ghost', 1, 0)


def test_update_goal_cannot_touch_other_users(workspace):
    auth, _, repo = workspace
    other = auth.register('other@example.com', PASSWORD, 'Other')
    goal = FinanceRepository(repo.db_path, other.id).create_goal('Theirs', 10)
    with pytest.raises(ValueError):
        repo.update_goal(goal, 'Mine now', 10, 0)


# --- CSV -----------------------------------------------------------------

@pytest.mark.parametrize('raw, expected', [
    ('-$1,234.50', -1234.5), ('(12.50)', -12.5), ('12.50-', -12.5), ('Rs. 300', 300.0),
    ('MAD 99', 99.0), ('100USD', 100.0), ('₹ 1,00,000', 100000.0), (7, 7.0),
])
def test_parse_amount_formats(raw, expected):
    assert _parse_amount(raw) == expected


@pytest.mark.parametrize('raw', ['abc', '0', '', 'nan'])
def test_parse_amount_rejects_invalid(raw):
    with pytest.raises(ValueError):
        _parse_amount(raw)


def test_day_first_dates_and_ambiguity_warning():
    csv = 'Date,Description,Amount\n03/04/2026,Shop,-10\n25/12/2026,Gift,-5\n'.encode()
    mapping = {'tx_date': 'Date', 'merchant': 'Description', 'amount': 'Amount'}
    records, errors = parse_transactions_csv(csv, mapping, date_format='day-first')
    assert not errors
    assert [r['tx_date'] for r in records] == ['2026-04-03', '2026-12-25']
    assert records[0]['tx_type'] == 'Expense'
    assert ambiguous_date_count(pd.read_csv(pd.io.common.BytesIO(csv)), 'Date') == 1


# --- UI ------------------------------------------------------------------

def test_quick_add_dialog_saves_transaction(workspace):
    app = signed_in(workspace)
    by_label(app.sidebar.button, '➕ Add transaction').click().run()
    assert not app.exception
    by_label(app.text_input, 'Merchant / description').set_value('Dialog cafe')
    by_label(app.number_input, 'Amount ($)').set_value(8.5)
    by_label(app.text_input, 'Or a new account').set_value('Travel Card')
    by_label(app.button, 'Save transaction').click().run()
    assert not app.exception
    df = workspace[2].get_transactions_df()
    assert df.merchant.tolist() == ['Dialog cafe']
    assert df.account.tolist() == ['Travel Card']


def test_amount_is_required(workspace):
    app = signed_in(workspace, 'Transactions')
    by_label(app.text_input, 'Merchant / description').set_value('No amount')
    by_label(app.button, 'Save transaction').click().run()
    assert any('Enter an amount' in e.value for e in app.error)
    assert workspace[2].count_transactions() == 0


def test_edit_transaction_form(workspace):
    _, _, repo = workspace
    tx_id = repo.add_transaction(date.today(), 'Expense', 'Groceries', 'Market', 42)
    app = signed_in(workspace, 'Transactions')
    next(el for el in app.text_input if el.key == f'edit_{tx_id}_merchant').set_value('Farmers market')
    next(el for el in app.number_input if el.key == f'edit_{tx_id}_amount').set_value(55.0)
    by_label(app.button, 'Update transaction').click().run()
    assert not app.exception
    row = repo.get_transactions_df().iloc[0]
    assert (row.merchant, row.amount) == ('Farmers market', 55.0)


def test_confirmation_resets_after_delete(workspace):
    _, _, repo = workspace
    repo.create_goal('One', 100)
    repo.create_goal('Two', 100)
    app = signed_in(workspace, 'Savings Goals')
    by_label(app.checkbox, 'I confirm permanent deletion of this goal.').check().run()
    by_label(app.button, 'Delete goal').click().run()
    assert not app.exception
    assert len(repo.get_goals_df()) == 1
    assert not by_label(app.checkbox, 'I confirm permanent deletion of this goal.').value
    assert by_label(app.button, 'Delete goal').disabled


def test_create_goal_does_not_overwrite_existing(workspace):
    _, _, repo = workspace
    repo.create_goal('Car', 9000, 3000)
    app = signed_in(workspace, 'Savings Goals')
    next(el for el in app.text_input if el.key == 'new_goal_name').set_value('Car')
    next(el for el in app.number_input if el.key == 'new_goal_target').set_value(10)
    by_label(app.button, 'Create goal').click().run()
    assert any('already exists' in e.value for e in app.error)
    assert repo.get_goals_df().iloc[0].current_amount == 3000


def test_overview_shows_insights_and_no_income_rate(workspace):
    _, _, repo = workspace
    repo.add_transaction(date.today(), 'Expense', 'Groceries', 'Market', 42, is_recurring=True)
    app = signed_in(workspace)
    labels = {m.label: m.value for m in app.metric}
    assert labels['Savings rate'] == '—'
    assert labels['Recurring expenses'] == '$42.00'
    assert any('insight-card' in m.value for m in app.markdown)


def test_budget_page_flags_unbudgeted_spending(workspace):
    _, _, repo = workspace
    repo.add_transaction(date.today(), 'Expense', 'Travel', 'Airline', 300)
    app = signed_in(workspace, 'Budgets')
    assert any('Travel' in m.value for m in app.markdown)
    next(b for b in app.button if b.key == 'add_budget_Travel').click().run()
    assert by_label(app.selectbox, 'Expense category').value == 'Travel'
    by_label(app.button, '◀ Previous').click().run()
    assert not app.exception
