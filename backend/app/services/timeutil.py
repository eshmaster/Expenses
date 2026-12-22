"""Datetime helpers.

`txn_date` holds LOCAL wall-clock time (tagged UTC only because SQLite drops
offsets): a 2am charge must land on the day, and in the month, you spent it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def to_local(dt: datetime) -> datetime:
    return as_utc(dt) + timedelta(hours=get_settings().utc_offset_hours)


def local_now() -> datetime:
    return to_local(datetime.now(timezone.utc))


def month_key(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def recent_months(last: str, count: int) -> list[str]:
    """`count` month keys ending at `last`, oldest first."""
    index = int(last[:4]) * 12 + int(last[5:7]) - 1
    return [f"{i // 12:04d}-{i % 12 + 1:02d}" for i in range(index - count + 1, index + 1)]
