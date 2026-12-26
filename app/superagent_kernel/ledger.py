from __future__ import annotations
import json, time, uuid
from contextlib import closing
from typing import Any

from app.core.sqlite_utils import SQLiteFile, connect_sqlite

SCHEMA_VERSION = 1

class KernelLedger(SQLiteFile):
    """Append-only governance ledger; separate from personal-memory source databases."""

    def _connect(self):
        db = connect_sqlite(self.path, timeout=15, create_parent=True)
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def initialize(self):
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS kernel_meta_v1 (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS kernel_events_v1 (
                event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL,
                actor TEXT NOT NULL, project_id TEXT NOT NULL DEFAULT '',
                request_id TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_kernel_events_time
                ON kernel_events_v1(created_at);
            CREATE TABLE IF NOT EXISTS rsi_proposals_v1 (
                proposal_id TEXT PRIMARY KEY, level TEXT NOT NULL, target TEXT NOT NULL,
                baseline_version TEXT NOT NULL, candidate_version TEXT NOT NULL,
                change_summary TEXT NOT NULL, dataset_id TEXT NOT NULL, risk TEXT NOT NULL,
                state TEXT NOT NULL, evaluation_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rsi_transitions_v1 (
                transition_id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL,
                from_state TEXT NOT NULL, to_state TEXT NOT NULL, actor TEXT NOT NULL,
                reason TEXT NOT NULL, created_at REAL NOT NULL,
                FOREIGN KEY(proposal_id) REFERENCES rsi_proposals_v1(proposal_id)
            );
            """)
            db.execute("INSERT OR IGNORE INTO kernel_meta_v1(key,value) VALUES('schema_version',?)",
                       (str(SCHEMA_VERSION),))

    def event(self, event_type: str, *, actor: str, project_id: str = "",
              request_id: str = "", payload: dict[str, Any] | None = None) -> str:
        if not event_type or len(event_type) > 100:
            raise ValueError("event_type 无效")
        event_id = uuid.uuid4().hex
        body = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, default=str)
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO kernel_events_v1 VALUES(?,?,?,?,?,?,?)",
                       (event_id, event_type, actor, project_id, request_id, body, time.time()))
        return event_id

    def recent_events(self, limit: int = 50):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit 必须为 1–500")
        if not self.path.exists():
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM kernel_events_v1 ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]
