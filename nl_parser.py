"""
Natural-language date range parser for ERPNext skill

Functions:
- parse_nl_date_range(text, ref_date=None, fiscal_year_start=1, week_mode='to_today') -> (start_date_str, end_date_str)
- parse_nl_filters(text, field='posting_date', fiscal_year_start=1, week_mode='to_today') -> filters list

Supported inputs (examples):
- "today", "yesterday"
- "this week", "last week"
- "this month", "last month"
- "last 7 days", "last 30 days"
- "Q1 2024", "Q4 2025"
- "FY 2024" (uses fiscal_year_start)
- "between 2024-01-01 and 2024-03-31"
- "from March 1 2024 to March 31 2024"

This implementation uses dateutil.parser for flexible date parsing.
"""

from __future__ import annotations
import re
import datetime
from dateutil import parser as dateparser
from typing import Tuple, Optional, List


def _parse_date(text: str, ref_date: Optional[datetime.date] = None) -> datetime.date:
    """Parse a single date string into a date object. If only a year or month-year is provided,
    try to interpret reasonably (e.g., 'March 2024' -> first of March).
    """
    if ref_date is None:
        ref_date = datetime.date.today()
    # dateutil.parser.parse returns datetime; ensure we get a date
    dt = dateparser.parse(text, default=datetime.datetime(ref_date.year, ref_date.month, ref_date.day))
    return dt.date()


def _month_range(year: int, month: int) -> Tuple[datetime.date, datetime.date]:
    start = datetime.date(year, month, 1)
    if month == 12:
        end = datetime.date(year, 12, 31)
    else:
        next_month = datetime.date(year, month + 1, 1)
        end = next_month - datetime.timedelta(days=1)
    return start, end


def _quarter_range(year: int, quarter: int) -> Tuple[datetime.date, datetime.date]:
    assert 1 <= quarter <= 4
    start_month = 3 * (quarter - 1) + 1
    start = datetime.date(year, start_month, 1)
    end_month = start_month + 2
    _, end_day = _month_range(year, end_month)
    return start, end_day


def parse_nl_date_range(text: str, ref_date: Optional[datetime.date] = None, fiscal_year_start: int = 1, week_mode: str = "to_today") -> Tuple[str, str]:
    """Parse natural language date range into (start_iso, end_iso).

    week_mode: 'to_today' means this week = Monday..today; 'full_week' means Monday..Sunday for the full week.
    fiscal_year_start: month number (1-12) for fiscal year parsing.
    """
    if ref_date is None:
        ref_date = datetime.date.today()
    text_clean = text.strip().lower()

    # direct keywords
    if text_clean in ("today", "tod"):
        return ref_date.isoformat(), ref_date.isoformat()
    if text_clean in ("yesterday",):
        dt = ref_date - datetime.timedelta(days=1)
        return dt.isoformat(), dt.isoformat()

    m = re.match(r"last\s+(\d+)\s+days", text_clean)
    if m:
        n = int(m.group(1))
        start = ref_date - datetime.timedelta(days=n - 1)
        return start.isoformat(), ref_date.isoformat()

    # between / from ... to ...
    m = re.match(r"between\s+(.+)\s+and\s+(.+)", text_clean)
    if m:
        d1 = _parse_date(m.group(1), ref_date)
        d2 = _parse_date(m.group(2), ref_date)
        return d1.isoformat(), d2.isoformat()
    m = re.match(r"from\s+(.+)\s+to\s+(.+)", text_clean)
    if m:
        d1 = _parse_date(m.group(1), ref_date)
        d2 = _parse_date(m.group(2), ref_date)
        return d1.isoformat(), d2.isoformat()

    # specific phrases
    if text_clean in ("this week", "current week", "week"):
        # week starts Monday
        start = ref_date - datetime.timedelta(days=ref_date.weekday())
        if week_mode == "to_today":
            end = ref_date
        else:
            end = start + datetime.timedelta(days=6)
        return start.isoformat(), end.isoformat()
    if text_clean in ("last week",):
        # previous week Monday..Sunday
        start = ref_date - datetime.timedelta(days=ref_date.weekday() + 7)
        end = start + datetime.timedelta(days=6)
        return start.isoformat(), end.isoformat()

    if text_clean in ("this month", "current month"):
        start = datetime.date(ref_date.year, ref_date.month, 1)
        if week_mode == "to_today":
            end = ref_date
        else:
            end = _month_range(ref_date.year, ref_date.month)[1]
        return start.isoformat(), end.isoformat()
    if text_clean in ("last month",):
        y = ref_date.year
        mth = ref_date.month - 1
        if mth == 0:
            mth = 12
            y -= 1
        start, end = _month_range(y, mth)
        return start.isoformat(), end.isoformat()

    # quarters e.g., q1 2024 or q3
    m = re.match(r"q(\d)\s*(\d{4})?", text_clean)
    if m:
        q = int(m.group(1))
        year = int(m.group(2)) if m.group(2) else ref_date.year
        start, end = _quarter_range(year, q)
        return start.isoformat(), end.isoformat()

    # this quarter / last quarter
    if text_clean in ("this quarter",):
        # determine current quarter
        q = (ref_date.month - 1) // 3 + 1
        start, end = _quarter_range(ref_date.year, q)
        if week_mode == "to_today":
            end = ref_date
        return start.isoformat(), end.isoformat()
    if text_clean in ("last quarter",):
        q = (ref_date.month - 1) // 3 + 1
        q -= 1
        year = ref_date.year
        if q == 0:
            q = 4
            year -= 1
        start, end = _quarter_range(year, q)
        return start.isoformat(), end.isoformat()

    # fiscal year e.g., FY 2024
    m = re.match(r"fy\s*(\d{4})", text_clean)
    if m:
        fy = int(m.group(1))
        start_year = fy - 1 if fiscal_year_start > 1 else fy
        # fiscal year defined as: start = (start_year, fiscal_year_start, 1) to end = start + 1 year -1 day
        start = datetime.date(start_year, fiscal_year_start, 1)
        try:
            end = datetime.date(start.year + 1, fiscal_year_start, 1) - datetime.timedelta(days=1)
        except ValueError:
            # handle month wrap
            end = datetime.date(start.year + 1, 12, 31)
        return start.isoformat(), end.isoformat()

    # last N months? not implemented directly - try to parse as date or month-year
    # try formats like 'march 2024' or pure date
    try:
        d = _parse_date(text_clean, ref_date)
        return d.isoformat(), d.isoformat()
    except Exception:
        pass

    raise ValueError(f"Unrecognized date phrase: '{text}'")


def parse_nl_filters(text: str, field: str = "posting_date", fiscal_year_start: int = 1, week_mode: str = "to_today") -> List[List]:
    """Return Frappe-style filters list for the given NL text and field.

    Example return: [["posting_date","=","2024-01-01"]] or
    [["posting_date",">=","2024-01-01"],["posting_date","<=","2024-01-31"]]
    """
    start, end = parse_nl_date_range(text, fiscal_year_start=fiscal_year_start, week_mode=week_mode)
    if start == end:
        return [[field, "=", start]]
    return [[field, ">=", start], [field, "<=", end]]
