"""Headless UI tests for protected pages, filters, currency, and logout."""
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from finance_app.auth import AuthRepository, create_session
from finance_app.database import FinanceRepository
from finance_app.seed import load_demo_dataset

APP_PATH = Path(__file__).resolve().parent.parent / 'app.py'
PASSWORD = 'a sufficiently long test password'


def by_label(elements, label):
    return next(el for el in elements if el.label == label)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    path = tmp_path / 'ui.db'
    monkeypatch.setenv('FINSIGHT_DB_PATH', str(path))
    auth = AuthRepository(path)
    user = auth.register('owner@example.com', PASSWORD, 'Owner')
    return auth, user, FinanceRepository(path, user.id)


def signed_in(workspace):
    auth, user, repo = workspace
    app = AppTest.from_file(str(APP_PATH), default_timeout=20)
    app.session_state['auth'] = create_session(user)
    app.run()
    assert not app.exception
    return app


def navigate(app, page):
    by_label(app.sidebar.radio, 'Navigate').set_value(page).run()
    assert not app.exception


def test_login_gate_and_login(workspace):
    app = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
    assert not app.exception
    assert not app.sidebar.radio
    assert not app.dataframe
    by_label(app.text_input, 'Email').set_value('owner@example.com')
    by_label(app.text_input, 'Password').set_value('incorrect')
    by_label(app.button, 'Sign in').click().run()
    assert app.error
    by_label(app.text_input, 'Password').set_value(PASSWORD)
    by_label(app.button, 'Sign in').click().run()
    assert not app.exception
    assert app.title[0].value == 'FinSight' or any(t.value == 'Overview' for t in app.title)
    by_label(app.sidebar.button, 'Log out').click().run()
    assert not app.exception
    assert not app.sidebar.radio
    assert 'auth' not in app.session_state
    assert not app.dataframe


def test_registration_starts_empty(workspace):
    app = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
    by_label(app.radio, 'Account access').set_value('Create account').run()
    for label, value in [('Display name', 'New owner'), ('Email', 'new@example.com'), ('Password', PASSWORD), ('Confirm password', PASSWORD)]:
        by_label(app.text_input, label).set_value(value)
    by_label(app.button, 'Create account').click().run()
    assert not app.exception
    assert app.metric[0].value == '$0.00'
    assert not app.dataframe


def test_all_pages_and_mad(workspace):
    _, _, repo = workspace
    load_demo_dataset(repo)
    app = signed_in(workspace)
    for page in ['Transactions', 'Budgets', 'Savings Goals', 'Data', 'My Account']:
        navigate(app, page)
    by_label(app.selectbox, 'Preferred currency').set_value('MAD')
    by_label(app.button, 'Save profile').click().run()
    assert not app.exception
    assert repo.get_setting('currency') == 'MAD'
    navigate(app, 'Overview')
    assert app.metric[0].value.startswith('MAD ')
    assert len(app.get('plotly_chart')) == 4  # two primary charts and two expandable trends
    navigate(app, 'Transactions')
    assert any('MAD' in el.label for el in app.number_input)
    navigate(app, 'My Account')
    by_label(app.button, 'Log out').click().run()
    assert 'auth' not in app.session_state


def test_filter_apply_reset_and_invalid_selection(workspace):
    _, _, repo = workspace
    repo.add_transaction(date.today(), 'Expense', 'Groceries', 'Market', 42)
    app = signed_in(workspace)
    assert app.metric[1].value == '$42.00'
    by_label(app.sidebar.text_input, 'Search').set_value('does not exist')
    assert app.metric[1].value == '$42.00'
    by_label(app.sidebar.button, 'Apply filters').click().run()
    assert app.metric[1].value == '$0.00'
    by_label(app.sidebar.button, 'Reset filters').click().run()
    assert not app.exception
    assert app.metric[1].value == '$42.00'
    by_label(app.sidebar.multiselect, 'Transaction types').set_value([])
    by_label(app.sidebar.button, 'Apply filters').click().run()
    assert app.error
    assert app.metric[1].value == '$42.00'


def test_session_expiry_blocks_pages(workspace):
    app = signed_in(workspace)
    app.session_state['auth'] = create_session(workspace[1], now=1)
    app.run()
    assert not app.exception
    assert not app.sidebar.radio
    assert not app.dataframe


def test_password_change_logs_out(workspace):
    app = signed_in(workspace)
    navigate(app, 'My Account')
    for label, value in [('Current password', PASSWORD), ('New password', PASSWORD + ' new'), ('Confirm new password', PASSWORD + ' new')]:
        by_label(app.text_input, label).set_value(value)
    by_label(app.button, 'Change password').click().run()
    assert not app.exception
    assert 'auth' not in app.session_state
    assert workspace[0].login(workspace[1].email, PASSWORD + ' new')


def test_create_transaction_and_confirm_deletion(workspace):
    app = signed_in(workspace)
    navigate(app, 'Transactions')
    by_label(app.text_input, 'Merchant / description').set_value('Test market')
    by_label(app.number_input, 'Amount ($)').set_value(42.0)
    by_label(app.button, 'Save transaction').click().run()
    assert not app.exception
    assert workspace[2].count_transactions() == 1
    assert not app.error
    tx_id = int(workspace[2].get_transactions_df().iloc[0].id)
    by_label(app.multiselect, 'Transactions to delete').set_value([tx_id]).run()
    assert by_label(app.button, 'Delete selected transactions').disabled
    by_label(app.checkbox, 'I confirm permanent deletion of the selected transactions.').check().run()
    by_label(app.button, 'Delete selected transactions').click().run()
    assert not app.exception
    assert workspace[2].count_transactions() == 0
