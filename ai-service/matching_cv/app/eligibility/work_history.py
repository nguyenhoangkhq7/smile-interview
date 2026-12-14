"""Ground employment intervals in CV text. A missing end is not a current job."""
import re
from calendar import month_abbr, month_name
from datetime import datetime, timedelta, timezone

from .models import Period

_MONTHS = {label.casefold(): i for labels in (month_abbr, month_name)
           for i, label in enumerate(labels) if i}
_MONTHS["sept"] = 9
_MONTH = r"(?:0?[1-9]|1[0-2])"
_YEAR = r"(?:19|20)\d{2}"
_ENGLISH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE = rf"(?:{_YEAR}[-/.]{_MONTH}|(?:tháng\s*)?{_MONTH}[-/.]{_YEAR}|(?:{_ENGLISH})\.?\s+{_YEAR})"
_OPEN = r"(?:present|current(?:ly)?|ongoing|now|to date|đến nay|nay|hiện tại|hiện nay)"
_INTERVAL = re.compile(
    rf"(?<!\w)(?P<start>{_DATE})\s*(?:[-–—−]|to\b|until\b|đến\b|tới\b)\s*"
    rf"(?P<end>{_DATE}|{_OPEN})(?!\w)", re.I,
)
_BREAK = re.compile(r"(?:^|\n)(?:education|projects|certifications|skills|học vấn|kỹ năng|dự án)\b", re.I)


def analysis_month() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m")


def _year_month(text: str) -> str:
    parts = re.findall(r"\d+|[a-z]+", text.casefold().replace("tháng", ""))
    month, year = parts if len(parts[0]) != 4 or parts[0].isalpha() else reversed(parts)
    number = int(month) if month.isdigit() else _MONTHS[month]
    return f"{year}-{number:02d}"


def _nearby_header(cv: str, row: Period) -> str:
    """Recover a clipped heading only for a unique quote within that same job."""
    if not row.start or _INTERVAL.search(row.quote):
        return row.quote
    quote = " ".join(row.quote.split())
    source = " ".join(cv.split())
    if source.count(quote) != 1:
        return row.quote
    before = source[:source.index(quote)]
    ranges = list(_INTERVAL.finditer(before))
    if not ranges or _year_month(ranges[-1]["start"]) != row.start:
        return row.quote
    date = ranges[-1]
    between = before[date.end():]
    if len(between) > 900 or re.search(r"\b(?:education|projects|skills|học vấn|kỹ năng|dự án)\b", between, re.I):
        return row.quote
    return before[date.start():] + quote


def grounded_role(row: Period, cv: str, as_of: str) -> Period:
    """Only source dates can establish tenure. Retain unverifiable rows for explanation."""
    quote = _nearby_header(cv, row)
    intervals = list(_INTERVAL.finditer(quote))
    if not intervals and not row.start and not row.end:
        return row
    if len(intervals) != 1 or _BREAK.search(quote):
        return row.model_copy(update={"relevance": "unknown", "start": None, "end": None})
    raw = intervals[0]
    start = _year_month(raw["start"])
    ongoing = bool(re.fullmatch(_OPEN, raw["end"], re.I))
    end = as_of if ongoing else _year_month(raw["end"])
    if start > end or end > as_of or row.start not in (None, start) or (not ongoing and row.end not in (None, end)):
        return row.model_copy(update={"relevance": "unknown", "start": None, "end": None})
    return row.model_copy(update={"quote": quote, "start": start, "end": end, "months": None})


def is_ongoing(row: Period) -> bool:
    match = _INTERVAL.search(row.quote)
    return bool(match and re.fullmatch(_OPEN, match["end"], re.I))
