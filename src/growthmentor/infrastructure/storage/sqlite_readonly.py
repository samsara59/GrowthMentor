from __future__ import annotations

import sqlite3
from pathlib import Path


def connect_read_only(path: str | Path) -> sqlite3.Connection:
    """Open an existing SQLite database in read-only/query-only mode."""
    target = Path(path).expanduser().resolve()
    if not target.is_file():
        raise FileNotFoundError(target)
    uri = target.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    connection.execute("PRAGMA query_only = ON")
    return connection
