"""FinSight: private, local-first personal finance."""
from __future__ import annotations

import hashlib
import html
import json
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from finance_app.analytics import (account_summary, budget_vs_actual, category_breakdown,
    changed_ledger_rows, compute_kpis, daily_spend_trend, filter_transactions,
    financial_health_insights, monthly_cashflow, top_merchants, unbudgeted_spending)
from finance_app.auth import (AuthRepository, clear_session, create_session, session_user)
from finance_app.config import (ALL_CATEGORIES, CURRENCIES,
    CURRENCY_CODES, CURRENCY_SYMBOLS, DEFAULT_ACCOUNTS, EXPENSE_CATEGORIES,
    TRANSACTION_TYPES, currency_code, get_db_path)
from finance_app.csv_io import (DATE_FORMATS, EXPORT_COLUMNS, ambiguous_date_count,
    export_transactions_csv, infer_column_mapping, parse_transactions_csv, read_csv_preview)
from finance_app.database import FinanceRepository
from finance_app.filters import (PRESETS, default_filters, resolve_date_window,
    validate_filters)
from finance_app.seed import load_demo_dataset
from finance_app.ui.charts import (budget_comparison_chart, cashflow_bar_line_chart,
    category_donut_chart, cumulative_net_chart, daily_spend_area_chart)
from finance_app.ui.components import (account_options, format_currency,
    open_add_transaction_dialog, render_budget_progress_card, render_goal_progress_card,
    render_insight_strip, save_new_transaction, transaction_form_fields)
from finance_app.ui.styles import inject_custom_css

st.set_page_config(page_title='FinSight · Personal finance', page_icon='💳', layout='wide')
inject_custom_css()

PAGES = {
    'Overview': '📊', 'Transactions': '🧾', 'Budgets': '🎯',
    'Savings Goals': '🏦', 'Data': '📁', 'My Account': '👤',
}


def flash(message):
    st.session_state['flash'] = message
    st.rerun()


def clear_keys(*prefixes):
    """Reset widgets so confirmations and entry fields start fresh."""
    for key in list(st.session_state):
        if key.startswith(prefixes):
            del st.session_state[key]


def run_action(action, message, *reset_prefixes):
    """Button callback: perform an action, reset its widgets, report the outcome."""
    try:
        action()
    except ValueError as exc:
        st.session_state['action_error'] = str(exc)
        return
    if reset_prefixes:
        clear_keys(*reset_prefixes)
    st.session_state['flash'] = message


def logout(message='You have been signed out.', *, rerun=True):
    clear_session(st.session_state)
    st.session_state['flash'] = message
    if rerun:
        st.rerun()


def login_page(auth):
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.caption('FINSIGHT / PERSONAL FINANCE')
        st.title('A clearer view of your money.')
        st.write('Track your spending, plan your budgets, and save with purpose.')
        if 'flash' in st.session_state:
            st.info(st.session_state.pop('flash'))
        mode = st.radio('Account access', ['Sign in', 'Create account'], horizontal=True)
        with st.form('access_form'):
            name = st.text_input('Display name', max_chars=80) if mode == 'Create account' else ''
            email = st.text_input('Email', max_chars=254)
            password = st.text_input('Password', type='password', max_chars=128,
                help='Use 15–128 characters. A long, unique passphrase works well.')
            confirm = st.text_input('Confirm password', type='password', max_chars=128) if mode == 'Create account' else password
            if st.form_submit_button(mode, type='primary', width='stretch'):
                try:
                    if mode == 'Create account':
                        if password != confirm:
                            raise ValueError('Passwords do not match.')
                        auth.register(email, password, name)
                    user = auth.login(email, password)
                    clear_session(st.session_state)
                    st.session_state['auth'] = create_session(user)
                    flash('Welcome. Your financial workspace is ready.')
                except ValueError as exc:
                    st.error(str(exc))
        st.caption('Your finances are private to your account. For password recovery, contact the person running this app.')


@st.fragment(run_every=60)
def expiry_guard():
    auth = AuthRepository(get_db_path())
    if not session_user(auth, st.session_state.get('auth'), touch=False):
        logout('Your session expired. Please sign in again.')


def reset_filters():
    st.session_state['applied_filters'] = default_filters()
    clear_keys('filter_')


def filters_panel(all_tx):
    min_date = all_tx.tx_date.min().date() if not all_tx.empty else date.today() - timedelta(days=179)
    max_date = all_tx.tx_date.max().date() if not all_tx.empty else date.today()
    applied = st.session_state.setdefault('applied_filters', default_filters())
    categories = sorted(set(ALL_CATEGORIES) | set(all_tx.category) | set(applied['categories']))
    accounts = sorted(set(DEFAULT_ACCOUNTS) | set(all_tx.account) | set(applied['accounts']))
    with st.sidebar:
        st.divider()
        with st.expander('Filters', expanded=True):
            st.caption('Applies to Overview, Transactions, and filtered exports.')
            with st.form('filters_form'):
                preset = st.selectbox('Period', PRESETS, index=PRESETS.index(applied['preset']), key='filter_preset')
                custom = st.date_input('Custom dates', value=applied['custom_range'] or (min_date, max_date), key='filter_dates', help='Used only with Custom Range.')
                types = st.multiselect('Transaction types', TRANSACTION_TYPES, default=applied['tx_types'], key='filter_types')
                cats = st.multiselect('Categories', categories, default=applied['categories'], key='filter_categories', placeholder='All categories')
                accts = st.multiselect('Accounts', accounts, default=applied['accounts'], key='filter_accounts', placeholder='All accounts')
                query = st.text_input('Search', value=applied['search_query'], key='filter_search', placeholder='Merchant, notes, category')
                recurring = st.checkbox('Recurring only', value=applied['recurring_only'], key='filter_recurring')
                if st.form_submit_button('Apply filters', type='primary', width='stretch'):
                    draft = dict(preset=preset, custom_range=custom, tx_types=types, categories=cats, accounts=accts, search_query=query, recurring_only=recurring)
                    try:
                        validate_filters(draft, min_date, max_date)
                        st.session_state['applied_filters'] = draft
                        applied = draft
                        st.success('Filters applied.')
                    except ValueError as exc:
                        st.error(str(exc))
            st.button('Reset filters', on_click=reset_filters, width='stretch')
    start, end, prev_start, prev_end = resolve_date_window(applied['preset'], min_date, max_date, applied['custom_range'])
    kwargs = {key: applied[key] for key in ('tx_types', 'categories', 'accounts', 'search_query', 'recurring_only')}
    filtered = filter_transactions(all_tx, start, end, **kwargs)
    previous = filter_transactions(all_tx, prev_start, prev_end, **kwargs) if prev_start else None
    return filtered, previous, start, end


def ledger_table(df, currency, accounts, *, editable=False):
    """Show the ledger; when editable, return (original_view, edited_view)."""
    columns = ['id', 'tx_date', 'tx_type', 'category', 'merchant', 'account', 'amount', 'notes', 'is_recurring']
    view = df[columns].copy()
    view['tx_date'] = view['tx_date'].dt.date
    config = {
        'id': None, 'tx_date': st.column_config.DateColumn('Date', required=True),
        'tx_type': st.column_config.SelectboxColumn('Type', options=TRANSACTION_TYPES, required=True),
        'category': st.column_config.SelectboxColumn('Category', options=ALL_CATEGORIES, required=True),
        'merchant': st.column_config.TextColumn('Merchant / description', required=True, max_chars=200),
        'account': st.column_config.SelectboxColumn('Account', options=accounts, required=True),
        'amount': st.column_config.NumberColumn('Amount', format=f'{currency}%.2f', min_value=0.01, required=True),
        'notes': st.column_config.TextColumn('Notes', max_chars=2000),
        'is_recurring': st.column_config.CheckboxColumn('Recurring'),
    }
    if editable:
        version = hashlib.sha256(pd.util.hash_pandas_object(view).values.tobytes()).hexdigest()[:16]
        edited = st.data_editor(view, hide_index=True, width='stretch', column_config=config, disabled=['id'], key=f'ledger_editor_{version}')
        return view, edited
    st.dataframe(view, hide_index=True, width='stretch', column_config=config)
    return None


def overview(df, previous, all_tx, budgets, currency, accounts):
    kpis = compute_kpis(df, previous)
    has_income = kpis.total_income > 0
    values = [
        ('kpi_income', 'Income', format_currency(kpis.total_income, currency), kpis.income_delta_pct, 'normal'),
        ('kpi_expenses', 'Expenses', format_currency(kpis.total_expenses, currency), kpis.expense_delta_pct, 'inverse'),
        ('kpi_net', 'Net cashflow', format_currency(kpis.net_cashflow, currency), kpis.net_delta_pct, 'normal'),
        ('kpi_rate', 'Savings rate', f'{kpis.savings_rate:.1f}%' if has_income else '—', None, 'normal'),
    ]
    for col, (key, label, value, delta, color) in zip(st.columns(4), values):
        with col.container(key=key):
            st.metric(label, value, delta=f'{delta:+.1f}% vs prior period' if delta is not None else None,
                      delta_color=color, border=True,
                      help=None if key != 'kpi_rate' or has_income else 'No income in this view.')
    if df.empty:
        st.info('No transactions in this view. Use **Add transaction** in the sidebar, import a CSV on the Data page, or adjust your filters.')
        return
    a, b, c = st.columns(3)
    a.metric('Average daily spend', format_currency(kpis.avg_daily_spend, currency), border=True)
    b.metric('Recurring expenses', format_currency(kpis.recurring_expenses, currency), border=True)
    c.metric('Transactions', f'{kpis.tx_count:,}', border=True)

    insights = financial_health_insights(df, budgets, currency, date.today().strftime('%Y-%m'), budget_source_df=all_tx)
    render_insight_strip(insights[:4])

    monthly = monthly_cashflow(df)
    breakdown = category_breakdown(df)
    left, right = st.columns([3, 2])
    with left, st.container(border=True):
        st.subheader('Cashflow', anchor=False)
        st.caption('Income and expenses over the applied period')
        st.plotly_chart(cashflow_bar_line_chart(monthly, currency), width='stretch')
    with right, st.container(border=True):
        st.subheader('Where your money goes', anchor=False)
        if breakdown.empty:
            st.info('No expenses in this period.')
        else:
            st.plotly_chart(category_donut_chart(breakdown, currency), width='stretch')
    with st.expander('Explore trends and account activity'):
        a, b = st.columns(2)
        a.plotly_chart(daily_spend_area_chart(daily_spend_trend(df), currency), width='stretch')
        b.plotly_chart(cumulative_net_chart(monthly, currency), width='stretch')
        st.write('Top merchants')
        st.dataframe(top_merchants(df), hide_index=True, width='stretch', column_config={
            'merchant': 'Merchant', 'total': st.column_config.NumberColumn('Total spent', format=f'{currency}%.2f'),
            'avg_ticket': st.column_config.NumberColumn('Average amount', format=f'{currency}%.2f'), 'visits': 'Transactions'})
        st.write('Account activity')
        st.dataframe(account_summary(df), hide_index=True, width='stretch', column_config={
            'account': 'Account', 'inflows': st.column_config.NumberColumn('Income', format=f'{currency}%.2f'),
            'outflows': st.column_config.NumberColumn('Expenses', format=f'{currency}%.2f'),
            'net_flow': st.column_config.NumberColumn('Net cashflow', format=f'{currency}%.2f'), 'tx_count': 'Transactions'})
    st.subheader('Recent transactions', anchor=False)
    ledger_table(df.head(8), currency, accounts)


def transactions(repo, df, currency, accounts):
    with st.expander('Add a transaction', expanded=df.empty):
        tx_type = st.radio('Transaction type', TRANSACTION_TYPES, index=1, horizontal=True, key='add_tx_type')
        with st.form('add_transaction'):
            values = transaction_form_fields(tx_type, accounts, currency, key='add')
            if st.form_submit_button('Save transaction', type='primary'):
                try:
                    save_new_transaction(repo, values)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    clear_keys('add_')
                    flash('Transaction saved.')
    if df.empty:
        st.info('No transactions match your filters.')
        return

    labels = {int(row.id): f'{row.tx_date:%d %b %Y} · {row.merchant} · {format_currency(row.amount, currency)}' for row in df.itertuples()}
    with st.expander('Edit a transaction'):
        tx_id = st.selectbox('Transaction to edit', list(labels), format_func=labels.get, key='edit_tx_id')
        row = df.loc[df.id == tx_id].iloc[0]
        edit_type = st.radio('Transaction type', TRANSACTION_TYPES, index=TRANSACTION_TYPES.index(row.tx_type),
                             horizontal=True, key=f'edit_type_{tx_id}')
        defaults = dict(tx_date=row.tx_date.date(), category=row.category, merchant=row.merchant,
                        amount=float(row.amount), account=row.account, notes=row.notes, is_recurring=bool(row.is_recurring))
        with st.form(f'edit_transaction_{tx_id}'):
            values = transaction_form_fields(edit_type, accounts, currency, key=f'edit_{tx_id}', defaults=defaults)
            if st.form_submit_button('Update transaction', type='primary'):
                try:
                    if values['amount'] is None:
                        raise ValueError('Enter an amount.')
                    repo.update_transaction(tx_id, **values)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    clear_keys(f'edit_{tx_id}_', f'edit_type_{tx_id}')
                    flash('Transaction updated.')

    st.subheader('Ledger', anchor=False)
    st.caption('Edit cells directly, then save. Only changed rows are written. Categories must match their transaction types.')
    original, edited = ledger_table(df, currency, accounts, editable=True)
    if st.button('Save ledger changes', type='primary'):
        changes = changed_ledger_rows(original, edited)
        if not changes:
            st.info('No changes to save.')
        else:
            try:
                repo.update_transactions(changes)
                flash(f'Saved {len(changes)} changed transaction{"s" if len(changes) != 1 else ""}.')
            except (ValueError, TypeError) as exc:
                st.error(str(exc))
    with st.expander('Delete transactions'):
        selected = st.multiselect('Transactions to delete', list(labels), format_func=labels.get, key='del_tx_selected')
        confirm = st.checkbox('I confirm permanent deletion of the selected transactions.', key='del_tx_confirm')
        st.button('Delete selected transactions', disabled=not selected or not confirm,
                  on_click=run_action, args=(lambda: repo.delete_transactions(selected), 'Selected transactions deleted.', 'del_tx_'))


def shift_budget_month(months):
    current = st.session_state.get('budget_month', date.today().replace(day=1))
    index = current.year * 12 + current.month - 1 + months
    st.session_state['budget_month'] = date(index // 12, index % 12 + 1, 1)


def budgets_page(repo, all_tx, budgets, currency):
    st.caption('Monthly budgets use all transactions in the selected month, independently of dashboard filters.')
    st.session_state.setdefault('budget_month', date.today().replace(day=1))
    prev_col, month_col, next_col = st.columns([1, 3, 1], vertical_alignment='bottom')
    prev_col.button('◀ Previous', on_click=shift_budget_month, args=(-1,), width='stretch')
    month = month_col.date_input('Budget month', key='budget_month', format='YYYY-MM-DD')
    next_col.button('Next ▶', on_click=shift_budget_month, args=(1,), width='stretch')
    month_key = month.strftime('%Y-%m')
    st.subheader(f'{month:%B %Y}', anchor=False)
    actual = budget_vs_actual(all_tx, budgets, month_key)
    if not actual.empty:
        a, b, c = st.columns(3)
        a.metric('Monthly limit', format_currency(actual.monthly_limit.sum(), currency), border=True)
        b.metric('Spent this month', format_currency(actual.spent.sum(), currency), border=True)
        c.metric('Over budget', f'{int((actual.status == "Over Budget").sum())} of {len(actual)}', border=True)
        for row in actual.itertuples():
            card, action = st.columns([8, 1], vertical_alignment='center')
            with card:
                render_budget_progress_card(row.category, row.spent, row.monthly_limit, row.utilization_pct, row.status, currency)
            action.button('Edit', key=f'edit_budget_{row.category}', on_click=st.session_state.__setitem__,
                          args=('budget_category', row.category), width='stretch')
        with st.expander('Budget comparison chart'):
            st.plotly_chart(budget_comparison_chart(actual, currency), width='stretch')
    else:
        st.info('Create a category budget below to start tracking monthly spending.')

    extra = unbudgeted_spending(all_tx, budgets, month_key)
    if not extra.empty:
        with st.container(border=True):
            st.markdown('**Spending without a budget**')
            st.caption('These categories had expenses this month but no monthly limit.')
            for row in extra.itertuples():
                text, action = st.columns([8, 1], vertical_alignment='center')
                text.write(f'{row.category} · {format_currency(row.spent, currency)} across {row.tx_count} transaction{"s" if row.tx_count != 1 else ""}')
                action.button('Set budget', key=f'add_budget_{row.category}', on_click=st.session_state.__setitem__,
                              args=('budget_category', row.category), width='stretch')

    st.subheader('Set a monthly limit', anchor=False)
    category = st.selectbox('Expense category', EXPENSE_CATEGORIES, key='budget_category')
    existing = budgets.loc[budgets.category == category, 'monthly_limit']
    current = float(existing.iloc[0]) if not existing.empty else None
    with st.form(f'budget_form_{category}'):
        limit = st.number_input(f'Monthly limit ({currency.strip()})', value=current, min_value=0.0, step=25.0,
                                placeholder='e.g. 250.00', format='%.2f')
        if st.form_submit_button('Update budget' if current is not None else 'Save budget', type='primary'):
            try:
                if limit is None:
                    raise ValueError('Enter a monthly limit.')
                repo.upsert_budget(category, limit)
                flash('Budget saved.')
            except ValueError as exc:
                st.error(str(exc))
    if not budgets.empty:
        with st.expander('Remove a budget'):
            selected = st.selectbox('Budget to remove', budgets.category.tolist(), key='rm_budget_selected')
            confirm = st.checkbox('I confirm removal of this budget.', key='rm_budget_confirm')
            st.button('Remove budget', disabled=not confirm, on_click=run_action,
                      args=(lambda: repo.delete_budget(selected), 'Budget removed. Transactions were preserved.', 'rm_budget_'))


def goal_inputs(currency, key, defaults=None):
    d = defaults or {}
    name = st.text_input('Goal name', value=d.get('name', ''), max_chars=200, key=f'{key}_name')
    a, b = st.columns(2)
    target = a.number_input(f'Target ({currency.strip()})', min_value=0.01, value=d.get('target'), format='%.2f',
                            placeholder='e.g. 5000.00', key=f'{key}_target')
    current = b.number_input(f'Currently saved ({currency.strip()})', min_value=0.0, value=d.get('current', 0.0),
                             format='%.2f', key=f'{key}_current')
    stored = d.get('target_date') or ''
    target_date = st.date_input('Target date', value=date.fromisoformat(stored) if stored else date.today() + timedelta(days=365),
                                key=f'{key}_date')
    no_date = st.checkbox('No target date', value=bool(defaults) and not stored, key=f'{key}_nodate')
    problem = 'Enter a target amount.' if target is None else None
    return dict(name=name, target_amount=target, current_amount=current or 0.0,
                target_date='' if no_date else target_date.isoformat()), problem


def goals_page(repo, currency):
    st.caption('Your savings progress across all time. Dashboard filters do not apply here. Goals are progress records and do not create ledger transactions.')
    goals = repo.get_goals_df()
    if goals.empty:
        st.info('Create your first goal below.')
    else:
        total_target, total_saved = goals.target_amount.sum(), goals.current_amount.sum()
        a, b, c = st.columns(3)
        a.metric('Total saved', format_currency(total_saved, currency), border=True)
        b.metric('Total targets', format_currency(total_target, currency), border=True)
        c.metric('Overall progress', f'{total_saved / total_target * 100:.1f}%' if total_target else '—', border=True)
    for row in goals.itertuples():
        render_goal_progress_card(row.name, row.current_amount, row.target_amount, row.target_date, currency)
    names = {int(r.id): r.name for r in goals.itertuples()}
    if names:
        with st.expander('Record a contribution or withdrawal', expanded=True):
            with st.form('contribution_form'):
                goal_id = st.selectbox('Savings goal', list(names), format_func=names.get)
                operation = st.radio('Action', ['Contribute', 'Withdraw'], horizontal=True)
                amount = st.number_input(f'Amount ({currency.strip()})', value=None, min_value=0.01, format='%.2f', placeholder='0.00')
                if st.form_submit_button('Save progress', type='primary'):
                    try:
                        if amount is None:
                            raise ValueError('Enter an amount.')
                        repo.contribute_to_goal(goal_id, amount if operation == 'Contribute' else -amount)
                        flash('Savings progress saved.')
                    except ValueError as exc:
                        st.error(str(exc))
        with st.expander('Edit a goal'):
            goal_id = st.selectbox('Goal to edit', list(names), format_func=names.get, key='edit_goal_id')
            row = goals.loc[goals.id == goal_id].iloc[0]
            with st.form(f'edit_goal_{goal_id}'):
                values, problem = goal_inputs(currency, f'goal_{goal_id}', dict(
                    name=row['name'], target=float(row.target_amount), current=float(row.current_amount), target_date=row.target_date))
                if st.form_submit_button('Update goal', type='primary'):
                    try:
                        if problem:
                            raise ValueError(problem)
                        repo.update_goal(goal_id, **values)
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        clear_keys(f'goal_{goal_id}_')
                        flash('Savings goal updated.')
    st.subheader('Create a goal', anchor=False)
    with st.form('goal_form'):
        values, problem = goal_inputs(currency, 'new_goal')
        if st.form_submit_button('Create goal', type='primary'):
            try:
                if problem:
                    raise ValueError(problem)
                repo.create_goal(**values)
            except ValueError as exc:
                st.error(str(exc))
            else:
                clear_keys('new_goal_')
                flash('Savings goal created.')
    if names:
        with st.expander('Delete a goal'):
            selected = st.selectbox('Goal to delete', list(names), format_func=names.get, key='del_goal_selected')
            confirm = st.checkbox('I confirm permanent deletion of this goal.', key='del_goal_confirm')
            st.button('Delete goal', disabled=not confirm, on_click=run_action,
                      args=(lambda: repo.delete_goal(selected), 'Savings goal deleted.', 'del_goal_'))


def delete_all_data(repo):
    repo.clear_all_data()
    reset_filters()


def data_page(repo, all_tx):
    st.subheader('Import transactions', anchor=False)
    st.caption('UTF-8 CSV · up to 5 MB and 50,000 rows · amounts use your chosen currency. '
               'Prefer typing entries? Use **Add transaction** in the sidebar.')
    uploaded = st.file_uploader('Choose a CSV file', type=['csv'])
    if uploaded:
        raw = uploaded.getvalue()
        file_key = hashlib.sha256(raw).hexdigest()[:12]
        try:
            preview = read_csv_preview(raw)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.caption(f'{len(preview):,} rows detected')
            guessed = infer_column_mapping(list(preview.columns))
            mapping = {}
            with st.expander('Match CSV columns', expanded=True):
                options = ['(None)'] + list(preview.columns)
                cols = st.columns(2)
                for i, field in enumerate(EXPORT_COLUMNS):
                    mapping[field] = cols[i % 2].selectbox(field.replace('_', ' ').title(), options,
                        index=options.index(guessed[field]) if guessed[field] else 0, key=f'map_{file_key}_{field}')
                date_format = st.selectbox('Date format', DATE_FORMATS, key=f'map_{file_key}_datefmt',
                    format_func={'auto': 'Automatic (YYYY-MM-DD or MM/DD/YYYY)', 'day-first': 'Day first (DD/MM/YYYY)',
                                 'month-first': 'Month first (MM/DD/YYYY)'}.get)
            mapping = {key: None if value == '(None)' else value for key, value in mapping.items()}
            ambiguous = ambiguous_date_count(preview, mapping.get('tx_date'))
            if ambiguous and date_format == 'auto':
                st.warning(f'{ambiguous:,} dates such as 03/04 could be day-first or month-first. Choose a date format above to be sure.')
            records, errors = parse_transactions_csv(preview, mapping, date_format=date_format)
            if errors:
                with st.expander(f'{len(errors)} invalid rows will be skipped', expanded=True):
                    for error in errors[:25]:
                        st.text(error)
                    if len(errors) > 25:
                        st.caption(f'…and {len(errors) - 25:,} more.')
            if records:
                st.dataframe(pd.DataFrame(records).head(10), hide_index=True, width='stretch')
                accepted = st.checkbox('Import valid rows and skip invalid rows', value=False) if errors else True
                fingerprint = hashlib.sha256(raw + json.dumps(mapping, sort_keys=True).encode() + date_format.encode()).hexdigest()
                if st.button(f'Import {len(records):,} transactions', disabled=not accepted, type='primary'):
                    try:
                        inserted = repo.bulk_insert_transactions(records, fingerprint=fingerprint)
                        flash(f'Imported {inserted:,} transactions.' if inserted else 'This file and column mapping were already imported. No duplicates were added.')
                    except ValueError as exc:
                        st.error(str(exc))
    st.divider()
    st.subheader('Export your data', anchor=False)
    a, b = st.columns(2)
    a.download_button('Export entire ledger', export_transactions_csv(all_tx), 'finsight_ledger.csv', 'text/csv', width='stretch')
    b.download_button('Download CSV template', pd.DataFrame(columns=EXPORT_COLUMNS).to_csv(index=False).encode(), 'finsight_template.csv', 'text/csv', width='stretch')
    with st.expander('Sample data'):
        st.caption('Sample records are for exploring the app. They will affect your totals.')
        replace = st.checkbox('Replace my existing transactions, budgets, and goals', key='sample_replace')
        confirm = st.checkbox('I confirm replacing my financial data with sample records.', key='sample_confirm') if replace else True
        can_load = all_tx.empty or replace
        if not can_load:
            st.info('To prevent duplicate sample records, load samples into an empty workspace or select replacement.')
        st.button('Load sample data', disabled=not confirm or not can_load, on_click=run_action,
                  args=(lambda: load_demo_dataset(repo, replace=replace), 'Sample data loaded.', 'sample_'))
    with st.expander('Delete my financial data'):
        st.warning('This permanently deletes your transactions, budgets, and savings goals. Export your ledger first.')
        confirm = st.checkbox('I understand and confirm deletion of all my financial data.', key='wipe_confirm')
        st.button('Delete my financial data', disabled=not confirm, on_click=run_action,
                  args=(lambda: delete_all_data(repo), 'Your financial data was deleted. Your account and preferences were preserved.', 'wipe_'))


def account_page(auth, user, repo, code):
    st.caption('Your profile and security settings')
    st.text(f'Signed in as {user.email}')
    labels = dict(zip(CURRENCY_CODES, CURRENCIES))
    with st.form('profile_form'):
        name = st.text_input('Display name', value=user.display_name, max_chars=80)
        selected = st.selectbox('Preferred currency', CURRENCY_CODES, index=CURRENCY_CODES.index(code), format_func=labels.get)
        st.caption('This changes entry and display labels. Existing amounts are not converted between currencies.')
        if st.form_submit_button('Save profile', type='primary'):
            try:
                auth.update_name(user.id, name)
                repo.set_setting('currency', selected)
                flash('Profile saved.')
            except ValueError as exc:
                st.error(str(exc))
    with st.expander('Change password'):
        with st.form('password_form'):
            current = st.text_input('Current password', type='password', max_chars=128)
            new = st.text_input('New password', type='password', max_chars=128, help='15–128 characters')
            confirm = st.text_input('Confirm new password', type='password', max_chars=128)
            if st.form_submit_button('Change password'):
                try:
                    if new != confirm:
                        raise ValueError('Passwords do not match.')
                    auth.change_password(user.id, current, new)
                    logout('Password changed. Sign in again with your new password.')
                except ValueError as exc:
                    st.error(str(exc))
    st.button('Log out', key='account_logout', on_click=logout, kwargs={'rerun': False}, width='stretch')


def main():
    auth = AuthRepository(get_db_path())
    user = session_user(auth, st.session_state.get('auth'))
    if not user:
        if 'auth' in st.session_state:
            clear_session(st.session_state)
            st.session_state['flash'] = 'Your session expired. Please sign in again.'
        login_page(auth)
        return
    expiry_guard()
    repo = FinanceRepository(get_db_path(), user.id)
    code = currency_code(repo.get_setting('currency', 'USD'))
    currency = CURRENCY_SYMBOLS[code]
    all_tx = repo.get_transactions_df()
    accounts = account_options(all_tx.account)
    with st.sidebar:
        st.title('FinSight')
        st.caption('PERSONAL FINANCE')
        page = st.radio('Navigate', list(PAGES), format_func=lambda p: f'{PAGES[p]}  {p}', label_visibility='collapsed')
        if st.button('➕ Add transaction', key='quick_add', type='primary', width='stretch'):
            open_add_transaction_dialog(repo, list(all_tx.account.unique()), currency)
        st.divider()
        st.html(f"<div class='user-card'><div class='name'>{html.escape(user.display_name)}</div>"
                f"<div class='meta'>{html.escape(user.email)} · {code}</div></div>")
        st.button('Log out', key='sidebar_logout', on_click=logout, kwargs={'rerun': False}, width='stretch')
    st.title(page)
    if 'flash' in st.session_state:
        st.success(st.session_state.pop('flash'))
    if 'action_error' in st.session_state:
        st.error(st.session_state.pop('action_error'))
    if page in ('Overview', 'Transactions'):
        filtered, previous, start, end = filters_panel(all_tx)
        info, export = st.columns([4, 1], vertical_alignment='center')
        info.caption(f'{start:%d %b %Y} – {end:%d %b %Y} · {len(filtered):,} transactions · {code}')
        export.download_button('Export filtered', export_transactions_csv(filtered), f'finsight_{start}_{end}.csv', 'text/csv', width='stretch')
        if page == 'Overview':
            overview(filtered, previous, all_tx, repo.get_budgets_df(), currency, accounts)
        else:
            transactions(repo, filtered, currency, accounts)
    elif page == 'Budgets':
        budgets_page(repo, all_tx, repo.get_budgets_df(), currency)
    elif page == 'Savings Goals':
        goals_page(repo, currency)
    elif page == 'Data':
        data_page(repo, all_tx)
    else:
        account_page(auth, user, repo, code)


if __name__ == '__main__':
    main()
