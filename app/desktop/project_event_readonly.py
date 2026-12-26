"""Read authoritative project events without starting scanners or mutating SQLite.

The existing project_events_v1 table is the sole source. No synthetic events,
no ProjectEventEngine() construction (that class performs schema writes), and
no new storage layer.
"""
from __future__ import annotations

from app.core.sqlite_utils import connect_sqlite_readonly
from pathlib import Path
from typing import Any


def read_project_events(db_path: str | Path, project_id: str, limit: int = 150) -> list[dict[str, Any]]:
    if not isinstance(project_id, str) or not project_id.strip():
        return []
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit must be an integer from 1 to 500")
    db_path = Path(db_path)
    if not db_path.is_file():
        return []
    connection = connect_sqlite_readonly(db_path, timeout=0.5, query_only=True)
    try:
        if not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_events_v1'"
        ).fetchone():
            return []
        columns = {row[1] for row in connection.execute('PRAGMA table_info("project_events_v1")')}
        required = {"id", "project_id", "created_at"}
        if not required.issubset(columns):
            return []
        chosen = [c for c in ("id", "project_id", "changed_signals", "state", "created_at", "ticket_id", "sequence") if c in columns]
        sql = f'SELECT {", ".join(chosen)} FROM "project_events_v1" WHERE project_id=? ORDER BY created_at DESC, id DESC LIMIT ?'
        rows = [dict(r) for r in connection.execute(sql, (project_id, limit)).fetchall()]
        for row in rows:
            row["source_ref"] = "project_events_v1:" + str(row["id"])
        return rows
    finally:
        connection.close()
