from __future__ import annotations

from datetime import datetime, time, timezone
from typing import Optional, Tuple

from dateutil import parser


def parse_datetime(value: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not value:
        return None

    dt = parser.parse(value)
    if dt.tzinfo is None:
        if len(value) <= 10:
            dt = datetime.combine(dt.date(), time.max if end_of_day else time.min)
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_window(start_date: Optional[str], end_date: Optional[str]) -> Tuple[Optional[datetime], Optional[datetime]]:
    return parse_datetime(start_date), parse_datetime(end_date, end_of_day=True)


def to_iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def in_window(value: Optional[str], start: Optional[datetime], end: Optional[datetime]) -> bool:
    if not value:
        return True
    try:
        dt = parser.parse(value)
    except (TypeError, ValueError, OverflowError):
        return True

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    if start and dt < start:
        return False
    if end and dt > end:
        return False
    return True
