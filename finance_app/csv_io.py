"""CSV import and export utilities powered by Pandas."""

from __future__ import annotations

import io
import math
import re
from typing import Any

import pandas as pd

from finance_app.config import CATEGORIES_BY_TYPE, TRANSACTION_TYPES
from finance_app.database import FinanceRepository

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 50_000


def read_csv_preview(raw_bytes: bytes) -> pd.DataFrame:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError('CSV files must be 5 MB or smaller.')
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes), nrows=MAX_IMPORT_ROWS + 1)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError, ValueError):
        raise ValueError('Unable to read this CSV. Upload a valid UTF-8 CSV with a header row.') from None
    if len(df) > MAX_IMPORT_ROWS:
        raise ValueError('CSV files may contain at most 50,000 rows.')
    return df


def safe_csv_text(value):
    text = str(value)
    return "'" + text if text.startswith(('\t', '\r', '\n')) or text.lstrip().startswith(('=', '+', '-', '@')) else text

EXPORT_COLUMNS = [
    "tx_date",
    "tx_type",
    "category",
    "merchant",
    "account",
    "amount",
    "notes",
    "is_recurring",
]

COLUMN_ALIASES: dict[str, list[str]] = {
    "tx_date": ["tx_date", "date", "transaction_date", "posted_date"],
    "tx_type": ["tx_type", "type", "transaction_type", "kind"],
    "category": ["category", "cat", "group"],
    "merchant": ["merchant", "description", "payee", "title", "name", "memo"],
    "account": ["account", "account_name", "source", "wallet"],
    "amount": ["amount", "value", "total", "price"],
    "notes": ["notes", "note", "comment", "details"],
    "is_recurring": ["is_recurring", "recurring", "fixed"],
}


def export_transactions_csv(df: pd.DataFrame) -> bytes:
    """Serialize a transactions DataFrame into clean UTF-8 CSV bytes."""
    if df.empty:
        empty_df = pd.DataFrame(columns=EXPORT_COLUMNS)
        return empty_df.to_csv(index=False).encode("utf-8")

    out = pd.DataFrame()
    out["tx_date"] = pd.to_datetime(df["tx_date"]).dt.strftime("%Y-%m-%d")
    for col in ["tx_type", "category", "merchant", "account", "amount", "notes", "is_recurring"]:
        out[col] = df[col]
    for col in ['category', 'merchant', 'account', 'notes']:
        out[col] = out[col].map(safe_csv_text)
    return out.to_csv(index=False).encode("utf-8")


def infer_column_mapping(columns: list[str]) -> dict[str, str | None]:
    """Guess standard fields from arbitrary CSV column headers."""
    lowered = {col.strip().lower(): col for col in columns}
    mapping: dict[str, str | None] = {}
    for target, candidates in COLUMN_ALIASES.items():
        found = None
        for candidate in candidates:
            if candidate in lowered:
                found = lowered[candidate]
                break
        mapping[target] = found
    return mapping


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    text = str(val).strip().lower()
    return text in {"1", "true", "yes", "y", "recurring"}


DATE_FORMATS = ("auto", "day-first", "month-first")
_CURRENCY_TOKENS = re.compile(r"(?i)(?<![a-z])(?:usd|inr|eur|gbp|mad|rs\.?)(?![a-z])|[$₹€£]")


def _parse_amount(value: Any) -> float:
    """Parse amounts such as "-$1,234.50", "(12.50)", "12.50-", "Rs. 300", "MAD 99"."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        text = _CURRENCY_TOKENS.sub("", str(value)).replace(",", "").replace(" ", "").strip()
        negative = False
        if text.startswith("(") and text.endswith(")"):
            negative, text = True, text[1:-1]
        if text.endswith("-"):
            negative, text = True, text[:-1]
        if not text:
            raise ValueError("Amount is empty.")
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"Amount '{value}' is not a number.") from None
        if negative:
            number = -abs(number)
    if not math.isfinite(number) or number == 0:
        raise ValueError("Amount must be finite and nonzero.")
    return number


def _parse_date(value: Any, date_format: str):
    if pd.isna(value) or not str(value).strip():
        raise ValueError("Date is empty.")
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", text):
        return pd.to_datetime(text, format="%Y-%m-%d").date()
    return pd.to_datetime(text, dayfirst=date_format == "day-first", errors="raise").date()


def ambiguous_date_count(df: pd.DataFrame, date_col: str | None) -> int:
    """Count dates like 03/04/2026 where day and month could be swapped."""
    if not date_col or date_col not in df.columns:
        return 0
    pattern = r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-]\d{2,4}\s*$"
    parts = df[date_col].astype(str).str.extract(pattern)
    parts = parts.dropna().astype(int)
    return int(((parts[0] <= 12) & (parts[1] <= 12) & (parts[0] != parts[1])).sum())


def parse_transactions_csv(
    raw: bytes | pd.DataFrame,
    column_mapping: dict[str, str | None] | None = None,
    default_account: str = "Main Checking",
    date_format: str = "auto",
) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse and validate an uploaded CSV (bytes or preview DataFrame).

    Supports signed amounts (negative -> Expense, positive -> Income) when
    no `tx_type` column is mapped.
    """
    if date_format not in DATE_FORMATS:
        raise ValueError("Choose a valid date format.")
    if isinstance(raw, pd.DataFrame):
        df = raw
    else:
        try:
            df = read_csv_preview(raw)
        except ValueError as exc:
            return [], [str(exc)]
    if df.empty:
        return [], ["The uploaded CSV file contains no rows."]

    mapping = column_mapping or infer_column_mapping(list(df.columns))
    if any(col is not None and col not in df.columns for col in mapping.values()):
        return [], ['A mapped column is missing from the CSV.']
    if not mapping.get("tx_date") or not mapping.get("amount") or not mapping.get("merchant"):
        return [], [
            "CSV must include at least Date, Merchant/Description, and Amount columns."
        ]

    valid_records: list[dict[str, Any]] = []
    errors: list[str] = []

    date_col = mapping["tx_date"]
    amount_col = mapping["amount"]
    merchant_col = mapping["merchant"]
    type_col = mapping.get("tx_type")
    cat_col = mapping.get("category")
    acct_col = mapping.get("account")
    notes_col = mapping.get("notes")
    rec_col = mapping.get("is_recurring")

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # 1-indexed header + row
        try:
            parsed_date = _parse_date(row[date_col], date_format)
            raw_amt = _parse_amount(row[amount_col])

            if type_col and pd.notna(row.get(type_col)) and str(row[type_col]).strip():
                raw_type = str(row[type_col]).strip().title()
                if raw_type not in TRANSACTION_TYPES:
                    raise ValueError('Invalid transaction type.')
            else:
                raw_type = "Expense" if raw_amt < 0 else "Income"

            amount = round(abs(raw_amt), 2)
            merchant = str(row[merchant_col]).strip() if pd.notna(row[merchant_col]) else ""
            if not merchant:
                raise ValueError("Merchant / description is empty.")

            if cat_col and pd.notna(row.get(cat_col)) and str(row[cat_col]).strip():
                category = str(row[cat_col]).strip()
            else:
                category = "Other Expense" if raw_type == "Expense" else (
                    "Other Income" if raw_type == "Income" else "Savings Transfer"
                )

            if category not in CATEGORIES_BY_TYPE[raw_type]:
                raise ValueError('Category must match the transaction type. Use a category from the app.')

            account = (
                str(row[acct_col]).strip()
                if acct_col and pd.notna(row.get(acct_col)) and str(row[acct_col]).strip()
                else default_account
            )
            notes = (
                str(row[notes_col]).strip()
                if notes_col and pd.notna(row.get(notes_col))
                else ""
            )
            is_recurring = (
                _parse_bool(row[rec_col])
                if rec_col and pd.notna(row.get(rec_col))
                else False
            )
            record = {
                "tx_date": parsed_date.isoformat(),
                "tx_type": raw_type,
                "category": category,
                "merchant": merchant,
                "account": account,
                "amount": amount,
                "notes": notes,
                "is_recurring": is_recurring,
            }
            FinanceRepository._tx_values(record)
            valid_records.append(record)
        except Exception as exc:
            errors.append(f"Row {row_num}: {exc}")

    return valid_records, errors
