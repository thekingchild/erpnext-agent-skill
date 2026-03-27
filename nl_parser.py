"""
Natural-language filter parser for ERPNext skill.

Parses natural language date ranges, status phrases, and combined filters
into Frappe-compatible filter lists.

Supported date inputs:
  "today", "yesterday"
  "this week", "last week"
  "this month", "last month"
  "this quarter", "last quarter"
  "last 7 days", "last 30 days", "last N days"
  "Q1 2024", "Q4 2025" (quarter + year)
  "FY 2024" (fiscal year, configurable start month)
  "between 2024-01-01 and 2024-03-31"
  "from March 1 2024 to March 31 2024"
  "March 2024" (single month)
  "2024" (full year)

Supported status patterns:
  "open" -> status in (Open, Draft, Pending, ...)
  "closed" -> status in (Closed, Completed, Cancelled, ...)
  "pending" -> status in (Pending, To Deliver, To Bill, ...)
  exact: "status=Submitted" or "status:Draft"

Combined filters:
  "last month status:open" -> date range + status filter
"""

from __future__ import annotations
import re
import datetime
from typing import Tuple, Optional, List, Any

try:
    from dateutil import parser as dateparser
except ImportError:
    dateparser = None


# ---------------------------------------------------------------------------
# Status keyword mappings
# ---------------------------------------------------------------------------

STATUS_OPEN = [
    "Open",
    "Draft",
    "Pending",
    "Unpaid",
    "Not Delivered",
    "To Deliver",
    "To Bill",
    "To Pay",
]
STATUS_CLOSED = [
    "Closed",
    "Completed",
    "Cancelled",
    "Paid",
    "Delivered",
    "Submitted",
    "Converted",
]
STATUS_PENDING = ["Pending", "To Deliver", "To Bill", "To Receive", "To Pay", "Overdue"]

STATUS_MAP = {
    "open": STATUS_OPEN,
    "closed": STATUS_CLOSED,
    "completed": STATUS_CLOSED,
    "pending": STATUS_PENDING,
    "overdue": ["Overdue"],
    "unpaid": ["Unpaid"],
    "paid": ["Paid"],
    "draft": ["Draft"],
    "submitted": ["Submitted"],
    "cancelled": ["Cancelled"],
}


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------


def _today(ref: Optional[datetime.date] = None) -> datetime.date:
    return ref or datetime.date.today()


def _month_range(year: int, month: int) -> Tuple[datetime.date, datetime.date]:
    start = datetime.date(year, month, 1)
    if month == 12:
        end = datetime.date(year, 12, 31)
    else:
        end = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)
    return start, end


def _quarter_range(year: int, quarter: int) -> Tuple[datetime.date, datetime.date]:
    if not 1 <= quarter <= 4:
        raise ValueError(f"Quarter must be 1-4, got {quarter}")
    start_month = 3 * (quarter - 1) + 1
    start = datetime.date(year, start_month, 1)
    end_month = start_month + 2
    _, end = _month_range(year, end_month)
    return start, end


def _year_range(year: int) -> Tuple[datetime.date, datetime.date]:
    return datetime.date(year, 1, 1), datetime.date(year, 12, 31)


def _parse_flexible_date(text: str, ref: datetime.date) -> datetime.date:
    """Parse a date string flexibly using dateutil or manual fallback."""
    text = text.strip()
    if dateparser:
        dt = dateparser.parse(
            text, default=datetime.datetime(ref.year, ref.month, ref.day)
        )
        return dt.date()
    # Manual fallback for common formats
    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%m/%d/%Y",
        "%B %d %Y",
        "%b %d %Y",
        "%d %B %Y",
        "%d %b %Y",
    ):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date: '{text}'")


# ---------------------------------------------------------------------------
# Main parser
# ---------------------------------------------------------------------------


def parse_nl_date_range(
    text: str,
    ref_date: Optional[datetime.date] = None,
    fiscal_year_start: int = 1,
    week_mode: str = "to_today",
) -> Tuple[str, str]:
    """Parse natural language date phrase into (start_iso, end_iso).

    Args:
        text: Natural language date phrase.
        ref_date: Reference date for relative phrases (default: today).
        fiscal_year_start: Month number (1-12) for fiscal year start.
        week_mode: "to_today" (Mon..today) or "full_week" (Mon..Sun).

    Returns:
        Tuple of (start_date_str, end_date_str) in ISO format.
    """
    ref = _today(ref_date)
    t = text.strip().lower()

    # --- Exact day keywords ---
    if t in ("today", "tod"):
        return ref.isoformat(), ref.isoformat()
    if t in ("yesterday",):
        d = ref - datetime.timedelta(days=1)
        return d.isoformat(), d.isoformat()
    if t in ("tomorrow",):
        d = ref + datetime.timedelta(days=1)
        return d.isoformat(), d.isoformat()

    # --- Last N days ---
    m = re.match(r"last\s+(\d+)\s+days?", t)
    if m:
        n = int(m.group(1))
        start = ref - datetime.timedelta(days=n - 1)
        return start.isoformat(), ref.isoformat()

    # --- Between / from ... to ... ---
    m = re.match(r"between\s+(.+?)\s+and\s+(.+)$", t)
    if m:
        d1 = _parse_flexible_date(m.group(1), ref)
        d2 = _parse_flexible_date(m.group(2), ref)
        return d1.isoformat(), d2.isoformat()

    m = re.match(r"from\s+(.+?)\s+to\s+(.+)$", t)
    if m:
        d1 = _parse_flexible_date(m.group(1), ref)
        d2 = _parse_flexible_date(m.group(2), ref)
        return d1.isoformat(), d2.isoformat()

    # --- Week ---
    if t in ("this week", "current week", "week"):
        start = ref - datetime.timedelta(days=ref.weekday())
        end = start + datetime.timedelta(days=6) if week_mode == "full_week" else ref
        return start.isoformat(), end.isoformat()

    if t in ("last week",):
        start = ref - datetime.timedelta(days=ref.weekday() + 7)
        end = start + datetime.timedelta(days=6)
        return start.isoformat(), end.isoformat()

    # --- Month ---
    if t in ("this month", "current month"):
        start = datetime.date(ref.year, ref.month, 1)
        end = _month_range(ref.year, ref.month)[1] if week_mode == "full_week" else ref
        return start.isoformat(), end.isoformat()

    if t in ("last month",):
        y, mth = ref.year, ref.month - 1
        if mth == 0:
            mth, y = 12, y - 1
        start, end = _month_range(y, mth)
        return start.isoformat(), end.isoformat()

    # --- Quarter ---
    m = re.match(r"q(\d)\s*(\d{4})?", t)
    if m:
        q = int(m.group(1))
        year = int(m.group(2)) if m.group(2) else ref.year
        start, end = _quarter_range(year, q)
        return start.isoformat(), end.isoformat()

    if t in ("this quarter", "current quarter"):
        q = (ref.month - 1) // 3 + 1
        start, end = _quarter_range(ref.year, q)
        if week_mode == "to_today":
            end = ref
        return start.isoformat(), end.isoformat()

    if t in ("last quarter",):
        q = (ref.month - 1) // 3 + 1
        q -= 1
        year = ref.year
        if q == 0:
            q, year = 4, year - 1
        start, end = _quarter_range(year, q)
        return start.isoformat(), end.isoformat()

    # --- Fiscal year: FY 2024 ---
    m = re.match(r"fy\s*(\d{4})", t)
    if m:
        fy = int(m.group(1))
        start_year = fy - 1 if fiscal_year_start > 1 else fy
        start = datetime.date(start_year, fiscal_year_start, 1)
        end = datetime.date(start.year + 1, fiscal_year_start, 1) - datetime.timedelta(
            days=1
        )
        return start.isoformat(), end.isoformat()

    # --- Year: just "2024" ---
    m = re.match(r"^(\d{4})$", t)
    if m:
        year = int(m.group(1))
        start, end = _year_range(year)
        return start.isoformat(), end.isoformat()

    # --- Month + Year: "march 2024", "mar 2024" ---
    m = re.match(r"(\w+)\s+(\d{4})", t)
    if m:
        try:
            d = _parse_flexible_date(f"1 {m.group(1)} {m.group(2)}", ref)
            start, end = _month_range(d.year, d.month)
            return start.isoformat(), end.isoformat()
        except (ValueError, OverflowError):
            pass

    # --- Last N months ---
    m = re.match(r"last\s+(\d+)\s+months?", t)
    if m:
        n = int(m.group(1))
        end = ref
        y, mth = ref.year, ref.month - n
        while mth <= 0:
            mth += 12
            y -= 1
        start = datetime.date(y, mth, 1)
        return start.isoformat(), end.isoformat()

    # --- Fallback: try to parse as a single date ---
    try:
        d = _parse_flexible_date(t, ref)
        return d.isoformat(), d.isoformat()
    except (ValueError, OverflowError):
        pass

    raise ValueError(f"Unrecognized date phrase: '{text}'")


def parse_status_filter(text: str, field: str = "status") -> Optional[List[Any]]:
    """Parse status keywords from text and return Frappe filter.

    Returns None if no status pattern found.
    """
    t = text.strip().lower()

    # Explicit status=value or status:value
    m = re.search(r"status\s*[=:]\s*(\w+)", t)
    if m:
        return [[field, "=", m.group(1).capitalize()]]

    # Keyword lookup
    for keyword, values in STATUS_MAP.items():
        if keyword in t:
            if len(values) == 1:
                return [[field, "=", values[0]]]
            return [[field, "in", values]]

    return None


def parse_nl_filters(
    text: str,
    field: str = "posting_date",
    fiscal_year_start: int = 1,
    week_mode: str = "to_today",
) -> List[List[Any]]:
    """Parse natural language text into Frappe-style filter list.

    Handles both date ranges and status patterns.

    Args:
        text: Natural language filter text.
        field: Date field name for date filters.
        fiscal_year_start: Fiscal year start month.
        week_mode: Week handling mode.

    Returns:
        Frappe-style filter list: [["field","op","value"], ...]

    Examples:
        parse_nl_filters("last month")
        # [["posting_date",">=","2024-02-01"],["posting_date","<=","2024-02-29"]]

        parse_nl_filters("Q1 2024 status:open")
        # [["posting_date",">=","2024-01-01"],["posting_date","<=","2024-03-31"],
        #  ["status","=","Open"]]
    """
    filters: List[List[Any]] = []

    # Try to extract status first (it may appear alongside date text)
    status_f = parse_status_filter(text, "status")
    if status_f:
        filters.extend(status_f)

    # Try to extract date range
    try:
        start, end = parse_nl_date_range(
            text, fiscal_year_start=fiscal_year_start, week_mode=week_mode
        )
        if start == end:
            filters.append([field, "=", start])
        else:
            filters.append([field, ">=", start])
            filters.append([field, "<=", end])
    except ValueError:
        # No date pattern found; that's OK if we have status filters
        if not filters:
            raise ValueError(f"Could not parse any filters from: '{text}'")

    return filters
