"""Unit tests for CSV import and export helpers."""

from __future__ import annotations

import pandas as pd
import pytest

from finance_app.csv_io import export_transactions_csv, parse_transactions_csv


def test_csv_parse_signed_amounts_and_errors() -> None:
    csv_text = (
        "date,description,amount,category\n"
        "2026-05-01,Payroll,3200.00,Salary\n"
        "2026-05-02,Coffee Shop,-6.50,Dining & Coffee\n"
        "bad-date,Broken Row,10.00,Other Expense\n"
    )
    records, errors = parse_transactions_csv(csv_text.encode("utf-8"))
    assert len(records) == 2
    assert len(errors) == 1
    assert records[0]["tx_type"] == "Income"
    assert records[1]["tx_type"] == "Expense"
    assert records[1]["amount"] == pytest.approx(6.50)


def test_csv_export_roundtrip() -> None:
    df = pd.DataFrame(
        [
            {
                "tx_date": pd.Timestamp("2026-05-03"),
                "tx_type": "Expense",
                "category": "Groceries",
                "merchant": "Trader Joe's",
                "account": "Main Checking",
                "amount": 54.20,
                "notes": "Snacks",
                "is_recurring": False,
            }
        ]
    )
    exported = export_transactions_csv(df)
    records, errors = parse_transactions_csv(exported)
    assert errors == []
    assert len(records) == 1
    assert records[0]["merchant"] == "Trader Joe's"
    assert records[0]["amount"] == pytest.approx(54.20)


@pytest.mark.parametrize('raw', [b'', b'\xff\xfe\x00', b'a,b\n"unclosed', b'x' * (5 * 1024 * 1024 + 1)])
def test_bad_uploads_return_errors(raw):
    records, errors = parse_transactions_csv(raw)
    assert records == [] and errors


def test_row_limit():
    from finance_app.csv_io import read_csv_preview
    with pytest.raises(ValueError, match='50,000'):
        read_csv_preview(b'date,description,amount\n' + b'2026-01-01,Store,1\n' * 50001)


def test_invalid_numbers_categories_and_mad():
    raw = ('date,type,description,amount,category\n'
           '2026-01-01,Expense,Store,nan,Groceries\n'
           '2026-01-01,Expense,Store,inf,Groceries\n'
           '2026-01-01,Expense,Store,5,Salary\n'
           '2026-01-01,Expense,Store,MAD 25.50,Groceries\n')
    records, errors = parse_transactions_csv(raw.encode())
    assert len(errors) == 3 and len(records) == 1
    assert records[0]['amount'] == 25.50


@pytest.mark.parametrize('dangerous', ['=HYPERLINK("https://example.com")', '+cmd', '-cmd', '@SUM(1)', '  =SUM(1)', '\tcmd'])
def test_export_neutralizes_spreadsheet_formulas(dangerous):
    from finance_app.csv_io import safe_csv_text
    assert safe_csv_text(dangerous).startswith("'")
