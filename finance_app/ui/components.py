"""Reusable Streamlit UI components and modal dialogs."""

from __future__ import annotations

import html
from datetime import date

import streamlit as st

from finance_app.analytics import goal_projection
from finance_app.config import (
    CATEGORIES_BY_TYPE,
    DEFAULT_ACCOUNTS,
    TRANSACTION_TYPES,
)
from finance_app.database import FinanceRepository


def format_currency(amount: float, currency: str = "$", signed: bool = False) -> str:
    """Format a numeric monetary value cleanly."""
    if signed:
        sign = "+" if amount > 0 else ("-" if amount < 0 else "")
        return f"{sign}{currency}{abs(amount):,.2f}"
    if amount < 0:
        return f"-{currency}{abs(amount):,.2f}"
    return f"{currency}{amount:,.2f}"


def render_insight_strip(insights: list[dict[str, str]]) -> None:
    """Render concise insight cards horizontally."""
    if not insights:
        return
    cols = st.columns(len(insights), gap="medium")
    for col, item in zip(cols, insights):
        tone = item.get("tone", "info")
        title = html.escape(item.get("title", ""))
        detail = html.escape(item.get("detail", ""))
        with col:
            st.markdown(
                f"""
                <div class="insight-card insight-{tone}">
                    <div class="insight-title">{title}</div>
                    <div class="insight-detail">{detail}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_budget_progress_card(
    category: str,
    spent: float,
    limit: float,
    utilization_pct: float,
    status: str,
    currency: str = "$",
) -> None:
    """Render a clean budget progress bar card."""
    if status == "Over Budget":
        bar_color = "#F43F5E"
        status_color = "#BE123C"
    elif status == "Near Limit":
        bar_color = "#F59E0B"
        status_color = "#92400E"
    else:
        bar_color = "#10B981"
        status_color = "#047857"

    width_pct = min(100.0, max(0.0, utilization_pct))
    remaining = limit - spent
    rem_label = (
        f"{format_currency(remaining, currency)} left"
        if remaining >= 0
        else f"{format_currency(abs(remaining), currency)} over"
    )

    st.markdown(
        f"""
        <div class="progress-card">
            <div class="progress-header">
                <span class="progress-name">{html.escape(category)}</span>
                <span class="progress-meta">
                    {format_currency(spent, currency)} / {format_currency(limit, currency)}
                </span>
            </div>
            <div class="progress-track">
                <div class="progress-fill" style="width:{width_pct:.1f}%;background:{bar_color};"></div>
            </div>
            <div class="progress-footer">
                <span style="color:{status_color};font-weight:600;">{html.escape(status)} ({utilization_pct:.1f}%)</span>
                <span>{html.escape(rem_label)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_goal_progress_card(
    name: str,
    current_amount: float,
    target_amount: float,
    target_date: str,
    currency: str = "$",
) -> None:
    """Render a savings goal card with progress and the monthly pace needed."""
    proj = goal_projection(current_amount, target_amount, target_date)
    width_pct = min(100.0, max(0.0, proj.pct))
    colors = {"Completed": "#047857", "Overdue": "#BE123C", "On Track": "#0369A1", "No Deadline": "#0369A1"}
    bar_color = colors[proj.state]
    if proj.state == "Completed":
        pace = "Goal reached"
    elif proj.state == "Overdue":
        pace = f"Overdue since {target_date} · {format_currency(proj.remaining, currency)} still needed"
    elif proj.state == "No Deadline":
        pace = f"{format_currency(proj.remaining, currency)} to go · No target date"
    else:
        months = f"{proj.months_left} month{'s' if proj.months_left != 1 else ''}"
        pace = (f"Save {format_currency(proj.monthly_needed, currency)}/month for {months} "
                f"· Target {target_date}")
    badge = f"<span class='goal-badge goal-{proj.state.lower().replace(' ', '-')}'>{html.escape(proj.state)}</span>"

    st.markdown(
        f"""
        <div class="progress-card">
            <div class="progress-header">
                <span class="progress-name">{html.escape(name)} {badge}</span>
                <span class="progress-meta">
                    {format_currency(current_amount, currency)} / {format_currency(target_amount, currency)}
                </span>
            </div>
            <div class="progress-track">
                <div class="progress-fill" style="width:{width_pct:.1f}%;background:{bar_color};"></div>
            </div>
            <div class="progress-footer">
                <span style="color:{bar_color};font-weight:600;">{proj.pct:.1f}% funded</span>
                <span>{html.escape(pace)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def account_options(existing_accounts) -> list[str]:
    """Default accounts first, then any custom accounts already in the ledger."""
    custom = sorted({str(a) for a in existing_accounts if str(a).strip()} - set(DEFAULT_ACCOUNTS))
    return list(DEFAULT_ACCOUNTS) + custom


def transaction_form_fields(
    tx_type: str,
    accounts: list[str],
    currency: str,
    *,
    key: str,
    defaults: dict | None = None,
) -> dict:
    """Render transaction inputs inside an open st.form and return their values."""
    d = defaults or {}
    categories = list(CATEGORIES_BY_TYPE[tx_type])
    category_index = categories.index(d["category"]) if d.get("category") in categories else 0
    account_index = accounts.index(d["account"]) if d.get("account") in accounts else 0
    a, b = st.columns(2)
    tx_date = a.date_input("Date", value=d.get("tx_date", date.today()), key=f"{key}_date")
    category = a.selectbox("Category", categories, index=category_index, key=f"{key}_category_{tx_type}")
    merchant = a.text_input("Merchant / description", value=d.get("merchant", ""), max_chars=200,
                            key=f"{key}_merchant", placeholder="e.g. Corner grocery")
    amount = b.number_input(f"Amount ({currency.strip()})", min_value=0.01, value=d.get("amount"),
                            step=1.0, format="%.2f", key=f"{key}_amount", placeholder="0.00")
    account = b.selectbox("Account", accounts, index=account_index, key=f"{key}_account")
    new_account = b.text_input("Or a new account", max_chars=200, key=f"{key}_new_account",
                               placeholder="Leave blank to use the account above")
    notes = st.text_input("Notes", value=d.get("notes", ""), max_chars=2000, key=f"{key}_notes")
    recurring = st.checkbox("Recurring", value=bool(d.get("is_recurring", False)), key=f"{key}_recurring")
    return dict(
        tx_date=tx_date, tx_type=tx_type, category=category, merchant=merchant,
        amount=amount, account=new_account.strip() or account, notes=notes, is_recurring=recurring,
    )


def save_new_transaction(repo: FinanceRepository, values: dict) -> None:
    if values["amount"] is None:
        raise ValueError("Enter an amount.")
    repo.add_transaction(**values)


@st.dialog("Add a transaction", width="medium")
def open_add_transaction_dialog(
    repo: FinanceRepository,
    existing_accounts: list[str],
    currency: str = "$",
) -> None:
    """Modal dialog for quickly recording a new transaction from any page."""
    tx_type = st.segmented_control(
        "Transaction type", options=list(TRANSACTION_TYPES), default="Expense", key="quick_tx_type"
    ) or "Expense"
    with st.form("quick_add_form"):
        values = transaction_form_fields(tx_type, account_options(existing_accounts), currency, key="quick")
        if st.form_submit_button("Save transaction", type="primary", width="stretch"):
            try:
                save_new_transaction(repo, values)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state["flash"] = f"Saved {tx_type.lower()}: {values['merchant'].strip()}."
                st.rerun()
