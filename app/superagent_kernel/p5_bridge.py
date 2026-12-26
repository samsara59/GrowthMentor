from __future__ import annotations

"""Read-through governance bridge from the existing P5 RSI store to KernelLedger.

P5 remains the authoritative store for strategy candidates, experiments, approvals,
publication and rollback. This bridge never creates or migrates the P5 database. It
copies only event metadata and stable source identifiers into the append-only kernel
ledger so the unified runtime can audit P5 activity without duplicating its state.
"""

from app.core.sqlite_utils import readonly_sqlite
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any


_EVENT_TYPES = {
    "created": "p5.rsi.candidate_created",
    "experiment_generated": "p5.rsi.experiment_generated",
    "blind_review_completed": "p5.rsi.experiment_scored",
    "approve": "p5.rsi.candidate_approved",
    "reject": "p5.rsi.candidate_rejected",
    "published": "p5.rsi.candidate_published",
    "rollback": "p5.rsi.candidate_rolled_back",
}


def _decode_json(value: Any, default: Any) -> Any:
    if not isinstance(value, str) or not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _clip(value: Any, limit: int = 1000) -> str:
    return str(value or "")[:limit]


class P5GovernanceBridge:
    """Expose the existing P5 lifecycle and mirror its audit trail into KernelLedger.

    The bridge is deliberately one-way for synchronization:
      P5 SQLite (source of truth) -> KernelLedger (audit projection)

    Mutating wrappers delegate to NonparametricRSIStore first, then synchronize.
    If audit synchronization fails after a P5 commit, the P5 result is preserved and
    the returned audit_sync field reports that synchronization is pending.
    """

    def __init__(self, project_root: str | Path, ledger):
        self.project_root = Path(project_root).resolve()
        self.db_path = self.project_root / "data" / "superagent_rsi.db"
        self.ledger = ledger
        self.ledger.initialize()
        self._ensure_sync_schema()

    def _ensure_sync_schema(self) -> None:
        with closing(self.ledger._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS kernel_p5_sync_v1 (
                    source_kind TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    source_version TEXT NOT NULL DEFAULT '',
                    kernel_event_id TEXT NOT NULL UNIQUE,
                    synced_at REAL NOT NULL,
                    PRIMARY KEY(source_kind, source_id, source_version)
                );
                CREATE INDEX IF NOT EXISTS idx_kernel_p5_sync_time_v1
                    ON kernel_p5_sync_v1(synced_at);
            """)

    def _readonly_p5(self):
        return readonly_sqlite(self.db_path, timeout=5, query_only=True, missing_ok=True)

    def _last_synced_integer(self, source_kind: str, *, source_id: bool = False) -> int:
        column = "source_id" if source_id else "source_version"
        with closing(self.ledger._connect()) as db:
            row = db.execute(
                f"SELECT MAX(CAST({column} AS INTEGER)) FROM kernel_p5_sync_v1 WHERE source_kind=?",
                (source_kind,),
            ).fetchone()
        return int(row[0] or 0)

    @staticmethod
    def _tables(db) -> set[str]:
        return {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}

    def _record_projection(self, *, source_kind: str, source_id: str,
                           source_version: str = "", event_type: str,
                           payload: dict[str, Any], source_created_at: str = "") -> bool:
        """Atomically insert the kernel event and its dedupe key."""
        event_id = uuid.uuid4().hex
        body = _json({**payload, "source": "superagent_rsi.db",
                      "source_kind": source_kind, "source_id": source_id,
                      "source_version": source_version,
                      "source_created_at": source_created_at})
        with closing(self.ledger._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute(
                "SELECT 1 FROM kernel_p5_sync_v1 WHERE source_kind=? AND source_id=? AND source_version=?",
                (source_kind, source_id, source_version),
            ).fetchone()
            if exists:
                db.rollback()
                return False
            now = time.time()
            db.execute(
                "INSERT INTO kernel_events_v1(event_id,event_type,actor,project_id,request_id,payload_json,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (event_id, event_type, "p5_governance_bridge", "personal", source_id, body, now),
            )
            db.execute(
                "INSERT INTO kernel_p5_sync_v1(source_kind,source_id,source_version,kernel_event_id,synced_at) "
                "VALUES(?,?,?,?,?)",
                (source_kind, source_id, source_version, event_id, now),
            )
            db.commit()
        return True

    def status(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "available": False,
            "source_of_truth": "P5:data/superagent_rsi.db",
            "database_path": str(self.db_path),
            "database_exists": self.db_path.is_file(),
            "feedback_count": 0,
            "candidate_count": 0,
            "experiment_count": 0,
            "active_candidates": [],
            "kernel_synced_events": 0,
            "p4_active_pointer_authoritative_for_p5": False,
        }
        if not self.db_path.is_file():
            result["reason"] = "P5 database does not exist; bridge did not create it."
            return result
        try:
            with self._readonly_p5() as db:
                if db is None:
                    result["reason"] = "P5 database disappeared during inspection."
                    return result
                tables = self._tables(db)
                required = {"rsi_feedback_v1", "rsi_candidates_v1", "rsi_experiments_v1", "rsi_events_v1"}
                missing = sorted(required - tables)
                if missing:
                    result["reason"] = "P5 schema incomplete: " + ", ".join(missing)
                    return result
                result["feedback_count"] = db.execute("SELECT COUNT(*) FROM rsi_feedback_v1").fetchone()[0]
                result["candidate_count"] = db.execute("SELECT COUNT(*) FROM rsi_candidates_v1").fetchone()[0]
                result["experiment_count"] = db.execute("SELECT COUNT(*) FROM rsi_experiments_v1").fetchone()[0]
                rows = db.execute(
                    "SELECT candidate_id,name,category,status,candidate_sha256,previous_candidate_id,updated_at "
                    "FROM rsi_candidates_v1 WHERE status='active' ORDER BY category,candidate_id"
                ).fetchall()
                result["active_candidates"] = [dict(row) for row in rows]
            with closing(self.ledger._connect()) as kernel_db:
                count = kernel_db.execute(
                    "SELECT COUNT(*) FROM kernel_p5_sync_v1"
                ).fetchone()[0]
            result["kernel_synced_events"] = count
            result["available"] = True
            result["reason"] = "P5 is readable; KernelLedger stores an idempotent audit projection."
            return result
        except sqlite3.Error as exc:
            result["reason"] = f"P5 read failed: {type(exc).__name__}: {_clip(exc, 300)}"
            return result

    def sync_events(self, *, limit: int = 2000) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise ValueError("limit 必须为 1–10000")
        report = {
            "available": False,
            "synced": 0,
            "already_synced": 0,
            "by_source": {"p5_event": 0, "feedback": 0, "experiment_snapshot": 0},
            "warnings": [],
        }
        if not self.db_path.is_file():
            report["warnings"].append("P5 database missing; no database was created.")
            return report

        try:
            with self._readonly_p5() as db:
                if db is None:
                    report["warnings"].append("P5 database disappeared during synchronization.")
                    return report
                tables = self._tables(db)
                required = {"rsi_feedback_v1", "rsi_candidates_v1", "rsi_experiments_v1", "rsi_events_v1"}
                missing = sorted(required - tables)
                if missing:
                    report["warnings"].append("P5 schema incomplete: " + ", ".join(missing))
                    return report

                candidate_rows = db.execute(
                    "SELECT candidate_id,name,category,risk,candidate_sha256,source_feedback_ids_json "
                    "FROM rsi_candidates_v1"
                ).fetchall()
                candidates = {row["candidate_id"]: dict(row) for row in candidate_rows}

                # 1. Native P5 lifecycle events (creation, experiment, review, publish, rollback).
                last_event_id = self._last_synced_integer("p5_event", source_id=True)
                events = db.execute(
                    "SELECT event_id,candidate_id,action,previous_status,new_status,details_json,created_at "
                    "FROM rsi_events_v1 WHERE event_id>? ORDER BY event_id LIMIT ?",
                    (last_event_id, limit),
                ).fetchall()
                for row in events:
                    item = dict(row)
                    details = _decode_json(item.pop("details_json"), {})
                    candidate = candidates.get(item["candidate_id"], {})
                    payload = {
                        **item,
                        "details": details,
                        "candidate": {
                            "candidate_id": candidate.get("candidate_id", item["candidate_id"]),
                            "name": candidate.get("name", ""),
                            "category": candidate.get("category", ""),
                            "risk": candidate.get("risk", ""),
                            "candidate_sha256": candidate.get("candidate_sha256", ""),
                            "source_feedback_ids": _decode_json(candidate.get("source_feedback_ids_json"), []),
                        },
                    }
                    action = item["action"]
                    event_type = _EVENT_TYPES.get(action, "p5.rsi.lifecycle_event")
                    created = item.get("created_at", "")
                    inserted = self._record_projection(
                        source_kind="p5_event", source_id=str(item["event_id"]),
                        event_type=event_type, payload=payload,
                        source_created_at=str(created),
                    )
                    report["synced" if inserted else "already_synced"] += 1
                    if inserted:
                        report["by_source"]["p5_event"] += 1

                # 2. Feedback rows have no native rsi_events_v1 entry in the legacy P5 store.
                feedback_rows = db.execute(
                    "SELECT feedback_id,session_id,brain_run_id,issue_category,severity,status,source_ref,created_at "
                    "FROM rsi_feedback_v1 ORDER BY rowid"
                ).fetchall()
                for row in feedback_rows:
                    item = dict(row)
                    inserted = self._record_projection(
                        source_kind="feedback", source_id=item["feedback_id"],
                        source_version=_digest(item),
                        event_type="p5.rsi.feedback_recorded", payload=item,
                        source_created_at=str(item.get("created_at", "")),
                    )
                    report["synced" if inserted else "already_synced"] += 1
                    if inserted:
                        report["by_source"]["feedback"] += 1

                # 3. Experiment snapshots capture running/failed/completed states. A
                #    changed status or result creates a new projection, never overwrites.
                experiment_rows = db.execute(
                    "SELECT experiment_id,candidate_id,status,model_id,baseline_candidate_id,baseline_sha256,"
                    "candidate_sha256,test_set_sha256,case_count,result_json,error_text,created_at,completed_at "
                    "FROM rsi_experiments_v1 ORDER BY rowid"
                ).fetchall()
                for row in experiment_rows:
                    item = dict(row)
                    result = _decode_json(item.pop("result_json"), {})
                    version_payload = {**item, "result": result}
                    version = _digest(version_payload)
                    candidate = candidates.get(item["candidate_id"], {})
                    payload = {
                        **version_payload,
                        "candidate_name": candidate.get("name", ""),
                        "candidate_category": candidate.get("category", ""),
                    }
                    inserted = self._record_projection(
                        source_kind="experiment_snapshot", source_id=item["experiment_id"],
                        source_version=version,
                        event_type="p5.rsi.experiment_status",
                        payload=payload,
                        source_created_at=str(item.get("completed_at") or item.get("created_at") or ""),
                    )
                    report["synced" if inserted else "already_synced"] += 1
                    if inserted:
                        report["by_source"]["experiment_snapshot"] += 1

            report["available"] = True
            return report
        except sqlite3.Error as exc:
            report["warnings"].append(f"P5 sync read failed: {type(exc).__name__}: {_clip(exc, 300)}")
            return report

    def _store(self):
        if not self.db_path.is_file():
            raise FileNotFoundError(f"P5 database does not exist: {self.db_path}")
        from app.superagent.nonparametric_rsi import NonparametricRSIStore
        return NonparametricRSIStore(self.db_path)

    @staticmethod
    def _with_audit_sync(result: dict, sync: dict) -> dict:
        return {**result, "kernel_audit_sync": sync,
                "strategy_source_of_truth": "P5:data/superagent_rsi.db"}

    def add_feedback(self, fields: dict) -> dict:
        result = self._store().add_feedback(fields)
        return self._with_audit_sync(result, self.sync_events())

    def create_candidate(self, fields: dict) -> dict:
        result = self._store().create_candidate(fields)
        return self._with_audit_sync(result, self.sync_events())

    def run_experiment(self, candidate_id: str, *, model_runner: Any = None) -> dict:
        try:
            result = self._store().run_experiment(candidate_id, model_runner=model_runner)
        except Exception:
            # P5 persists failed experiment state before raising. Mirror that state
            # so failures remain visible, but never mask the original experiment error.
            try:
                self.sync_events()
            except Exception:
                pass
            raise
        return self._with_audit_sync(result, self.sync_events())

    def score_blind_output(self, experiment_id: str, case_id: str,
                           scores_x: dict, scores_y: dict, note: str = "") -> dict:
        result = self._store().score_blind_output(
            experiment_id, case_id, scores_x, scores_y, note
        )
        return self._with_audit_sync(result, self.sync_events())

    def review_candidate(self, candidate_id: str, action: str, note: str = "") -> dict:
        result = self._store().review_candidate(candidate_id, action, note)
        return self._with_audit_sync(result, self.sync_events())

    def publish_candidate(self, candidate_id: str) -> dict:
        # P5 enforces blind-evaluation, approval, fingerprint, baseline, test-set,
        # and model-identity gates. Kernel never changes the active P5 pointer itself.
        result = self._store().publish(candidate_id)
        return self._with_audit_sync(result, self.sync_events())

    def rollback_candidate(self, candidate_id: str, note: str = "") -> dict:
        result = self._store().rollback(candidate_id, note)
        return self._with_audit_sync(result, self.sync_events())

    def active_candidates(self) -> list[dict[str, Any]]:
        with self._readonly_p5() as db:
            if db is None or "rsi_candidates_v1" not in self._tables(db):
                return []
            rows = db.execute(
                "SELECT candidate_id,name,category,risk,candidate_sha256,previous_candidate_id,updated_at "
                "FROM rsi_candidates_v1 WHERE status='active' ORDER BY category,candidate_id"
            ).fetchall()
            return [dict(row) for row in rows]
