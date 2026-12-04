"""Pandas-powered analytics and financial KPI calculations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

import pandas as pd


@dataclass(frozen=True)
class FinancialKPIs:
    total_income: float
    total_expenses: float
    net_cashflow: float
    savings_rate: float
    avg_daily_spend: float
    recurring_expenses: float
    tx_count: int
    income_delta_pct: float | None
    expense_delta_pct: float | None
    net_delta_pct: float | None


def filter_transactions(
    df: pd.DataFrame,
    start_date: date | None = None,
    end_date: date | None = None,
    tx_types: Iterable[str] | None = None,
    categories: Iterable[str] | None = None,
    accounts: Iterable[str] | None = None,
    search_query: str = "",
    recurring_only: bool = False,
) -> pd.DataFrame:
    """Filter a transactions DataFrame cleanly without mutating the source."""
    if df.empty:
        return df.copy()

    mask = pd.Series(True, index=df.index)

    if start_date is not None:
        mask &= df["tx_date"] >= pd.Timestamp(start_date)
    if end_date is not None:
        mask &= df["tx_date"] <= pd.Timestamp(end_date)
    if tx_types is not None:
        allowed_types = set(tx_types)
        if allowed_types:
            mask &= df["tx_type"].isin(allowed_types)
    if categories is not None:
        allowed_cats = set(categories)
        if allowed_cats:
            mask &= df["category"].isin(allowed_cats)
    if accounts is not None:
        allowed_accts = set(accounts)
        if allowed_accts:
            mask &= df["account"].isin(allowed_accts)
    if recurring_only:
        mask &= df["is_recurring"]
    if search_query.strip():
        q = search_query.strip().lower()
        merchant_match = df["merchant"].astype(str).str.lower().str.contains(q, regex=False)
        notes_match = df["notes"].astype(str).str.lower().str.contains(q, regex=False)
        cat_match = df["category"].astype(str).str.lower().str.contains(q, regex=False)
        mask &= merchant_match | notes_match | cat_match

    return df.loc[mask].copy()


def _pct_delta(current: float, previous: float) -> float | None:
    if previous == 0:
        return None
    return round(((current - previous) / abs(previous)) * 100.0, 1)


def compute_kpis(
    df: pd.DataFrame,
    previous_df: pd.DataFrame | None = None,
) -> FinancialKPIs:
    """Compute top-level KPIs and optional period-over-period percentage deltas."""
    if df.empty:
        return FinancialKPIs(
            total_income=0.0,
            total_expenses=0.0,
            net_cashflow=0.0,
            savings_rate=0.0,
            avg_daily_spend=0.0,
            recurring_expenses=0.0,
            tx_count=0,
            income_delta_pct=None,
            expense_delta_pct=None,
            net_delta_pct=None,
        )

    income_mask = df["tx_type"] == "Income"
    expense_mask = df["tx_type"] == "Expense"

    total_income = float(df.loc[income_mask, "amount"].sum())
    total_expenses = float(df.loc[expense_mask, "amount"].sum())
    net_cashflow = total_income - total_expenses
    savings_rate = (net_cashflow / total_income * 100.0) if total_income > 0 else 0.0

    recurring_expenses = float(
        df.loc[expense_mask & df["is_recurring"], "amount"].sum()
    )

    min_dt = df["tx_date"].min()
    max_dt = df["tx_date"].max()
    days_span = max(1, int((max_dt - min_dt).days) + 1) if pd.notna(min_dt) else 1
    avg_daily_spend = total_expenses / days_span

    income_delta_pct = None
    expense_delta_pct = None
    net_delta_pct = None

    if previous_df is not None and not previous_df.empty:
        prev_inc = float(previous_df.loc[previous_df["tx_type"] == "Income", "amount"].sum())
        prev_exp = float(previous_df.loc[previous_df["tx_type"] == "Expense", "amount"].sum())
        prev_net = prev_inc - prev_exp
        income_delta_pct = _pct_delta(total_income, prev_inc)
        expense_delta_pct = _pct_delta(total_expenses, prev_exp)
        net_delta_pct = _pct_delta(net_cashflow, prev_net)

    return FinancialKPIs(
        total_income=round(total_income, 2),
        total_expenses=round(total_expenses, 2),
        net_cashflow=round(net_cashflow, 2),
        savings_rate=round(savings_rate, 1),
        avg_daily_spend=round(avg_daily_spend, 2),
        recurring_expenses=round(recurring_expenses, 2),
        tx_count=int(len(df)),
        income_delta_pct=income_delta_pct,
        expense_delta_pct=expense_delta_pct,
        net_delta_pct=net_delta_pct,
    )


def monthly_cashflow(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate Income, Expenses, Net Cashflow, and Savings Rate per month."""
    columns = ["month", "income", "expenses", "net", "savings_rate", "cumulative_net"]
    if df.empty:
        return pd.DataFrame(columns=columns)

    relevant = df.loc[df["tx_type"].isin(["Income", "Expense"])].copy()
    if relevant.empty:
        return pd.DataFrame(columns=columns)

    relevant["month"] = relevant["tx_date"].dt.strftime("%Y-%m")
    grouped = (
        relevant.groupby(["month", "tx_type"], as_index=False)["amount"]
        .sum()
        .pivot(index="month", columns="tx_type", values="amount")
        .fillna(0.0)
        .sort_index()
    )

    if "Income" not in grouped.columns:
        grouped["Income"] = 0.0
    if "Expense" not in grouped.columns:
        grouped["Expense"] = 0.0

    out = pd.DataFrame(
        {
            "month": grouped.index.astype(str),
            "income": grouped["Income"].round(2).to_numpy(),
            "expenses": grouped["Expense"].round(2).to_numpy(),
        }
    )
    out["net"] = (out["income"] - out["expenses"]).round(2)
    out["savings_rate"] = out.apply(
        lambda row: round((row["net"] / row["income"]) * 100.0, 1)
        if row["income"] > 0
        else 0.0,
        axis=1,
    )
    out["cumulative_net"] = out["net"].cumsum().round(2)
    return out


def category_breakdown(df: pd.DataFrame, tx_type: str = "Expense") -> pd.DataFrame:
    """Compute category totals, counts, averages, and percentage shares."""
    columns = ["category", "total", "tx_count", "avg_amount", "share_pct"]
    if df.empty:
        return pd.DataFrame(columns=columns)

    subset = df.loc[df["tx_type"] == tx_type]
    if subset.empty:
        return pd.DataFrame(columns=columns)

    summary = (
        subset.groupby("category", as_index=False)
        .agg(
            total=("amount", "sum"),
            tx_count=("amount", "count"),
            avg_amount=("amount", "mean"),
        )
        .sort_values("total", ascending=False)
        .reset_index(drop=True)
    )
    grand_total = float(summary["total"].sum())
    summary["total"] = summary["total"].round(2)
    summary["avg_amount"] = summary["avg_amount"].round(2)
    summary["share_pct"] = (
        (summary["total"] / grand_total * 100.0).round(1) if grand_total > 0 else 0.0
    )
    return summary


def daily_spend_trend(df: pd.DataFrame, window: int = 7) -> pd.DataFrame:
    """Return continuous daily expenses and a rolling average series."""
    columns = ["tx_date", "amount", "rolling_avg"]
    if df.empty:
        return pd.DataFrame(columns=columns)

    expenses = df.loc[df["tx_type"] == "Expense"]
    if expenses.empty:
        return pd.DataFrame(columns=columns)

    daily = (
        expenses.groupby(expenses["tx_date"].dt.normalize())["amount"]
        .sum()
        .sort_index()
    )
    full_range = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(full_range, fill_value=0.0)

    out = pd.DataFrame(
        {
            "tx_date": daily.index,
            "amount": daily.round(2).to_numpy(),
        }
    )
    out["rolling_avg"] = (
        out["amount"].rolling(window=max(1, window), min_periods=1).mean().round(2)
    )
    return out


def budget_vs_actual(
    df: pd.DataFrame,
    budgets_df: pd.DataFrame,
    target_month: str | None = None,
) -> pd.DataFrame:
    """Compare actual monthly category spend against budget limits."""
    columns = [
        "category",
        "monthly_limit",
        "spent",
        "remaining",
        "utilization_pct",
        "status",
    ]
    if budgets_df.empty:
        return pd.DataFrame(columns=columns)

    month_str = target_month or date.today().strftime("%Y-%m")
    if df.empty:
        spent_by_cat = pd.Series(dtype="float64")
    else:
        expenses = df.loc[
            (df["tx_type"] == "Expense")
            & (df["tx_date"].dt.strftime("%Y-%m") == month_str)
        ]
        spent_by_cat = expenses.groupby("category")["amount"].sum()

    merged = budgets_df[["category", "monthly_limit"]].copy()
    merged["spent"] = merged["category"].map(spent_by_cat).fillna(0.0).round(2)
    merged["remaining"] = (merged["monthly_limit"] - merged["spent"]).round(2)
    merged["utilization_pct"] = merged.apply(
        lambda r: round((r["spent"] / r["monthly_limit"]) * 100.0, 1)
        if r["monthly_limit"] > 0
        else (100.0 if r["spent"] > 0 else 0.0),
        axis=1,
    )

    def _status(pct: float) -> str:
        if pct > 100.0:
            return "Over Budget"
        if pct >= 80.0:
            return "Near Limit"
        return "On Track"

    merged["status"] = merged.apply(
        lambda row: "Over Budget" if row['spent'] > row['monthly_limit'] else _status(row['utilization_pct']),
        axis=1,
    )
    return merged.sort_values("utilization_pct", ascending=False).reset_index(drop=True)


def account_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Summarize inflows, outflows, net activity, and transaction counts per account."""
    columns = ["account", "inflows", "outflows", "net_flow", "tx_count"]
    if df.empty:
        return pd.DataFrame(columns=columns)

    rows = []
    for account_name, grp in df.groupby("account"):
        inflows = float(grp.loc[grp["tx_type"] == "Income", "amount"].sum())
        outflows = float(grp.loc[grp["tx_type"] == "Expense", "amount"].sum())
        rows.append(
            {
                "account": account_name,
                "inflows": round(inflows, 2),
                "outflows": round(outflows, 2),
                "net_flow": round(inflows - outflows, 2),
                "tx_count": int(len(grp)),
            }
        )
    return pd.DataFrame(rows).sort_values("tx_count", ascending=False).reset_index(drop=True)


def top_merchants(
    df: pd.DataFrame, tx_type: str = "Expense", limit: int = 8
) -> pd.DataFrame:
    """Return top merchants ranked by total amount."""
    columns = ["merchant", "total", "visits", "avg_ticket"]
    if df.empty:
        return pd.DataFrame(columns=columns)

    subset = df.loc[df["tx_type"] == tx_type]
    if subset.empty:
        return pd.DataFrame(columns=columns)

    out = (
        subset.groupby("merchant", as_index=False)
        .agg(
            total=("amount", "sum"),
            visits=("amount", "count"),
            avg_ticket=("amount", "mean"),
        )
        .sort_values("total", ascending=False)
        .head(limit)
        .reset_index(drop=True)
    )
    out["total"] = out["total"].round(2)
    out["avg_ticket"] = out["avg_ticket"].round(2)
    return out


def financial_health_insights(
    df: pd.DataFrame,
    budgets_df: pd.DataFrame,
    currency: str = "$",
    target_month: str | None = None,
    budget_source_df: pd.DataFrame | None = None,
) -> list[dict[str, str]]:
    """Generate concise, data-driven insights for the current slice.

    Budget status is judged on ``budget_source_df`` (all transactions) when
    given, so dashboard filters cannot hide an overspent budget.
    """
    insights: list[dict[str, str]] = []
    if df.empty:
        insights.append(
            {
                "tone": "info",
                "title": "No transactions in view",
                "detail": "Add a transaction or widen your date filter to see insights.",
            }
        )
        return insights

    kpis = compute_kpis(df)
    if kpis.total_income > 0:
        if kpis.savings_rate >= 25:
            insights.append(
                {
                    "tone": "success",
                    "title": f"Strong {kpis.savings_rate:.1f}% savings rate",
                    "detail": f"You retained {currency}{kpis.net_cashflow:,.2f} of your income during this period.",
                }
            )
        elif kpis.savings_rate >= 10:
            insights.append(
                {
                    "tone": "info",
                    "title": f"Steady {kpis.savings_rate:.1f}% savings rate",
                    "detail": f"Net positive cashflow of {currency}{kpis.net_cashflow:,.2f}. Targeting 20%+ builds cushion faster.",
                }
            )
        else:
            insights.append(
                {
                    "tone": "warning",
                    "title": f"Tight margin ({kpis.savings_rate:.1f}% savings rate)",
                    "detail": "Expenses are consuming most of your inflows. Review top discretionary categories.",
                }
            )

    breakdown = category_breakdown(df, "Expense")
    if not breakdown.empty:
        top_cat = breakdown.iloc[0]
        insights.append(
            {
                "tone": "info",
                "title": f"Top spend: {top_cat['category']} ({top_cat['share_pct']:.1f}%)",
                "detail": f"{currency}{top_cat['total']:,.2f} across {int(top_cat['tx_count'])} transactions.",
            }
        )

    if kpis.total_expenses > 0:
        rec_share = (kpis.recurring_expenses / kpis.total_expenses) * 100.0
        insights.append(
            {
                "tone": "info",
                "title": f"Fixed & recurring share: {rec_share:.1f}%",
                "detail": f"{currency}{kpis.recurring_expenses:,.2f} went to recurring bills & subscriptions.",
            }
        )

    if not budgets_df.empty:
        source = df if budget_source_df is None else budget_source_df
        bva = budget_vs_actual(source, budgets_df, target_month=target_month)
        over = bva.loc[bva["status"] == "Over Budget"]
        if not over.empty:
            cats = ", ".join(over["category"].head(3).tolist())
            insights.append(
                {
                    "tone": "danger",
                    "title": f"{len(over)} budget(s) exceeded this month",
                    "detail": f"Over limit in: {cats}.",
                }
            )
        else:
            insights.append(
                {
                    "tone": "success",
                    "title": "All category budgets on track",
                    "detail": "None of your tracked monthly budgets are currently exceeded.",
                }
            )

    return insights


@dataclass(frozen=True)
class GoalProjection:
    pct: float
    remaining: float
    months_left: int | None
    monthly_needed: float | None
    state: str  # "Completed", "Overdue", "On Track", "No Deadline"


def goal_projection(
    current: float, target: float, target_date: str | None, today: date | None = None
) -> GoalProjection:
    """Progress and the monthly saving needed to reach a goal by its date."""
    today = today or date.today()
    pct = (current / target * 100.0) if target > 0 else 0.0
    remaining = round(max(0.0, target - current), 2)
    if remaining <= 0:
        return GoalProjection(round(pct, 1), 0.0, None, None, "Completed")
    if not target_date:
        return GoalProjection(round(pct, 1), remaining, None, None, "No Deadline")
    deadline = date.fromisoformat(str(target_date))
    if deadline < today:
        return GoalProjection(round(pct, 1), remaining, 0, None, "Overdue")
    # Count the current month as one payment opportunity.
    months = max(1, (deadline.year - today.year) * 12 + deadline.month - today.month + (1 if deadline.day >= today.day else 0))
    return GoalProjection(round(pct, 1), remaining, months, round(remaining / months, 2), "On Track")


def unbudgeted_spending(
    df: pd.DataFrame, budgets_df: pd.DataFrame, target_month: str
) -> pd.DataFrame:
    """Expense categories with spending in the month but no budget."""
    columns = ["category", "spent", "tx_count"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    expenses = df.loc[
        (df["tx_type"] == "Expense") & (df["tx_date"].dt.strftime("%Y-%m") == target_month)
    ]
    budgeted = set(budgets_df["category"]) if not budgets_df.empty else set()
    expenses = expenses.loc[~expenses["category"].isin(budgeted)]
    if expenses.empty:
        return pd.DataFrame(columns=columns)
    out = (
        expenses.groupby("category", as_index=False)
        .agg(spent=("amount", "sum"), tx_count=("amount", "count"))
        .sort_values("spent", ascending=False)
        .reset_index(drop=True)
    )
    out["spent"] = out["spent"].round(2)
    return out


LEDGER_FIELDS = ["tx_date", "tx_type", "category", "merchant", "account", "amount", "notes", "is_recurring"]


def _blank(value) -> bool:
    if value is None or (isinstance(value, str) and not value.strip()):
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _same(a, b) -> bool:
    if _blank(a) or _blank(b):
        return _blank(a) and _blank(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return round(float(a), 2) == round(float(b), 2)
    if isinstance(a, pd.Timestamp):
        a = a.date()
    if isinstance(b, pd.Timestamp):
        b = b.date()
    return a == b


def changed_ledger_rows(original: pd.DataFrame, edited: pd.DataFrame) -> list[dict]:
    """Return only rows of an edited ledger view that differ from the original."""
    before = original.set_index("id")
    changed = []
    for record in edited.to_dict("records"):
        tx_id = int(record["id"])
        if tx_id not in before.index:
            continue
        old = before.loc[tx_id]
        if any(not _same(record.get(col), old[col]) for col in LEDGER_FIELDS):
            changed.append(record)
    return changed
