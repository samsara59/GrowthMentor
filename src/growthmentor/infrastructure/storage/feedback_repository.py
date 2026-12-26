"""SQLite repository for canonical feedback records; stores references, not duplicate project data."""
from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any
from growthmentor.domain.feedback import DOMAINS, ErrorRecord, ReflectionRecord


def _insert_sql(table: str, model: type) -> str:
    """Only the two declared record types define SQL identifiers."""
    names = [field.name for field in fields(model)]
    columns = ", ".join(names)
    parameters = ", ".join(f":{name}" for name in names)
    return f"INSERT INTO {table} ({columns}) VALUES ({parameters})"


_INSERT_ERROR = _insert_sql("gm_feedback_errors_v23", ErrorRecord)
_INSERT_REFLECTION = _insert_sql("gm_feedback_reflections_v23", ReflectionRecord)


class FeedbackRepository:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)

    def _connect(self):
        if not self.db_path.exists():
            raise FileNotFoundError(f"Authoritative database not found: {self.db_path}")
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    @contextmanager
    def _connection(self):
        """Commit/rollback transaction and ALWAYS close the SQLite handle.

        sqlite3.Connection's context manager does not close the connection; it
        only manages the transaction. Explicit close is required on Windows so
        temporary DB files and backups can be removed or replaced safely.
        """
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def close(self) -> None:
        """Repository keeps no persistent connection; provided for lifecycle symmetry."""
        return None

    def ensure_schema(self) -> None:
        with self._connection() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS gm_feedback_errors_v23 (
                error_id TEXT PRIMARY KEY, domain_type TEXT NOT NULL CHECK(domain_type IN ('personal','project','skill')),
                domain_id TEXT NOT NULL, title TEXT NOT NULL, error_category TEXT NOT NULL,
                expected_result TEXT NOT NULL DEFAULT '', actual_result TEXT NOT NULL DEFAULT '',
                error_description TEXT NOT NULL DEFAULT '', severity TEXT NOT NULL DEFAULT 'medium',
                source_refs TEXT NOT NULL DEFAULT '[]', evidence_refs TEXT NOT NULL DEFAULT '[]',
                task_id TEXT NOT NULL DEFAULT '', run_id TEXT NOT NULL DEFAULT '', skill_version TEXT NOT NULL DEFAULT '',
                root_cause_hypothesis TEXT NOT NULL DEFAULT '', repair_candidate TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS gm_feedback_reflections_v23 (
                reflection_id TEXT PRIMARY KEY, domain_type TEXT NOT NULL CHECK(domain_type IN ('personal','project','skill')),
                domain_id TEXT NOT NULL, title TEXT NOT NULL, reflection_type TEXT NOT NULL DEFAULT 'general',
                context TEXT NOT NULL DEFAULT '', observation TEXT NOT NULL DEFAULT '', what_worked TEXT NOT NULL DEFAULT '',
                what_failed TEXT NOT NULL DEFAULT '', why_hypothesis TEXT NOT NULL DEFAULT '', lessons_candidate TEXT NOT NULL DEFAULT '',
                next_actions TEXT NOT NULL DEFAULT '', trigger_refs TEXT NOT NULL DEFAULT '[]', evidence_refs TEXT NOT NULL DEFAULT '[]',
                confidence REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'candidate', created_at TEXT NOT NULL)""")
            c.execute("CREATE INDEX IF NOT EXISTS idx_gm_fb_err_domain ON gm_feedback_errors_v23(domain_type, domain_id, created_at)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_gm_fb_ref_domain ON gm_feedback_reflections_v23(domain_type, domain_id, created_at)")

    def _insert(self, sql: str, record: ErrorRecord | ReflectionRecord) -> None:
        with self._connection() as conn:
            conn.execute(sql, asdict(record))

    def add_error(self, record: ErrorRecord) -> str:
        normalized = record.normalized()
        self._insert(_INSERT_ERROR, normalized)
        return normalized.error_id

    def add_reflection(self, record: ReflectionRecord) -> str:
        normalized = record.normalized()
        self._insert(_INSERT_REFLECTION, normalized)
        return normalized.reflection_id

    def list_errors(self, domain_type: str | None = None, limit: int = 500, *, domain_id: str | None = None) -> list[dict[str, Any]]:
        return self._list("gm_feedback_errors_v23", domain_type, limit, domain_id)

    def list_reflections(self, domain_type: str | None = None, limit: int = 500, *, domain_id: str | None = None) -> list[dict[str, Any]]:
        return self._list("gm_feedback_reflections_v23", domain_type, limit, domain_id)

    def _list(self, table: str, domain_type: str | None, limit: int, domain_id: str | None):
        if domain_type is not None and domain_type not in DOMAINS:
            raise ValueError("invalid domain_type")
        limit = max(1, min(int(limit), 2000))
        if domain_id is not None and (not domain_type or not domain_id.strip()):
            raise ValueError("domain_id requires a domain and a nonempty target")
        where = " WHERE domain_type=?" if domain_type else ""
        if domain_id is not None:
            where += " AND domain_id=?"
        params = tuple(v for v in (domain_type, domain_id, limit) if v is not None)
        with self._connection() as conn:
            rows = conn.execute(f"SELECT * FROM {table}{where} ORDER BY created_at DESC LIMIT ?", params)
            return [dict(row) for row in rows]

    def counts(self) -> dict[str, int]:
        with self._connection() as c:
            return {"errors": c.execute("SELECT COUNT(*) FROM gm_feedback_errors_v23").fetchone()[0],
                    "reflections": c.execute("SELECT COUNT(*) FROM gm_feedback_reflections_v23").fetchone()[0],
                    "skill_errors": c.execute("SELECT COUNT(*) FROM gm_feedback_errors_v23 WHERE domain_type='skill'").fetchone()[0],
                    "skill_reflections": c.execute("SELECT COUNT(*) FROM gm_feedback_reflections_v23 WHERE domain_type='skill'").fetchone()[0]}
