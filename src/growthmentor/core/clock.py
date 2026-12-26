"""UTC timestamps shared by the domain package and the application."""
from datetime import datetime, timezone


def utc_iso_seconds() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
