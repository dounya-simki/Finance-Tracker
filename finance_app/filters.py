"""Draft-independent, validated date and ledger filters."""
import calendar
from datetime import date, timedelta

PRESETS = ('This Month', 'Last 30 Days', 'Last 3 Months', 'Last 6 Months', 'Year to Date', 'All Time', 'Custom Range')


def default_filters():
    return dict(preset='Last 6 Months', custom_range=(), tx_types=['Income', 'Expense', 'Transfer'], categories=[], accounts=[], search_query='', recurring_only=False)


def _clamped(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def resolve_date_window(preset, min_avail, max_avail, custom_range=None, *, today=None):
    """Return (start, end, previous_start, previous_end).

    Calendar presets compare with the same span of the previous calendar
    period (e.g. 1–4 Dec vs 1–4 Nov); rolling presets compare with the
    immediately preceding window of equal length.
    """
    today = today or date.today()
    if preset == 'All Time':
        return min_avail, max_avail, None, None
    if preset == 'This Month':
        start, end = today.replace(day=1), today
        year, month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
        return start, end, date(year, month, 1), _clamped(year, month, today.day)
    if preset == 'Year to Date':
        start, end = date(today.year, 1, 1), today
        return start, end, date(today.year - 1, 1, 1), _clamped(today.year - 1, today.month, today.day)
    if preset == 'Custom Range':
        if not custom_range or len(custom_range) != 2:
            raise ValueError('Choose both a start and an end date.')
        start, end = custom_range
    elif preset in PRESETS:
        days = {'Last 30 Days': 30, 'Last 3 Months': 90, 'Last 6 Months': 180}[preset]
        start, end = today - timedelta(days=days - 1), today
    else:
        raise ValueError('Choose a valid date preset.')
    if start > end:
        raise ValueError('Start date must be on or before end date.')
    span = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    return start, end, previous_end - timedelta(days=span - 1), previous_end


def validate_filters(filters, min_date, max_date):
    if not filters['tx_types']:
        raise ValueError('Choose at least one transaction type.')
    resolve_date_window(filters['preset'], min_date, max_date, filters['custom_range'])
