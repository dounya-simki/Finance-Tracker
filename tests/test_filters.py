from datetime import date

import pytest

from finance_app.filters import default_filters, resolve_date_window, validate_filters


def test_dates_require_complete_ordered_range():
    first, last = date(2026, 1, 1), date(2026, 1, 31)
    for value in [(), (first,), (last, first)]:
        with pytest.raises(ValueError):
            resolve_date_window('Custom Range', first, last, value)
    start, end, previous_start, previous_end = resolve_date_window('Custom Range', first, last, (first, last))
    assert (start, end) == (first, last)
    assert (previous_end - previous_start).days == (end - start).days
    assert previous_end < start
    assert resolve_date_window('All Time', first, last) == (first, last, None, None)


def test_empty_transaction_types_are_rejected():
    filters = default_filters() | {'tx_types': []}
    with pytest.raises(ValueError):
        validate_filters(filters, date.today(), date.today())
