"""UTC helpers for JWTs and the existing timezone-naive database schema."""
from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_db() -> datetime:
    """Persist UTC in legacy DateTime columns without changing stored timestamps."""
    return utc_now().replace(tzinfo=None)
