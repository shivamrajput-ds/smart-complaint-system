"""Small shared helpers: time handling, formatting, ID generation."""
from __future__ import annotations

import secrets
import string
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from config.settings import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(get_settings().app_timezone)
    except Exception:  # unknown tz name -> fall back to UTC
        return ZoneInfo("UTC")


def to_local(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(_tz())


def fmt_dt(dt: datetime | None, with_time: bool = True) -> str:
    local = to_local(dt)
    if local is None:
        return "-"
    return local.strftime("%d %b %Y, %I:%M %p" if with_time else "%d %b %Y")


def fmt_duration(hours: float | None) -> str:
    if hours is None or hours != hours:  # None or NaN
        return "-"
    if hours < 1:
        return f"{int(round(hours * 60))} min"
    if hours < 48:
        return f"{hours:.1f} h"
    return f"{hours / 24:.1f} days"


def time_left(due_at: datetime | None, now: datetime | None = None) -> str:
    if due_at is None:
        return "-"
    delta = due_at - (now or utcnow())
    hours = abs(delta.total_seconds()) / 3600
    return f"{fmt_duration(hours)} overdue" if delta < timedelta(0) else f"{fmt_duration(hours)} left"


def generate_complaint_code() -> str:
    """CMP-YYYYMMDD-XXXXXX (uniqueness is enforced by the database and checked by the service)."""
    alphabet = string.ascii_uppercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"CMP-{utcnow():%Y%m%d}-{suffix}"
