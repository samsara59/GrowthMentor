"""Read-only extraction of historical experience candidates.

This module never writes to source databases. It creates reviewable staging
artifacts under reports/ only. It does not call an LLM and does not infer
personal attribution from project activity.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing, contextmanager
from itertools import groupby
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from app.core.sqlite_utils import connect_sqlite_readonly, readonly_sqlite
from app.core.value_codec import sha256_text_replace as _sha256_text


SOURCE_DATABASES = [
    ("personal_memory", "data/user_memory.db"),
    ("memory_archive_57", "data/user_memory_before_lesson57.db"),
    ("memory_archive_65", "data/user_memory_before_lesson65.db"),
    ("brain_governance", "data/superagent_engine.db"),
    ("knowledge", "data/knowledge.db"),
    ("p5_rsi", "data/superagent_rsi.db"),
    ("autonomous_rsi", "data/superagent_autonomous_rsi.db"),
    ("evidence", "data/superagent_evidence.db"),
    ("experience", "data/superagent_experience.db"),
    ("historical", "data/historical_mentors.db"),
    ("mao", "data/mao_cognition_rsi.db"),
    ("parameter_rsi", "data/superagent_parameter_rsi.db"),
    ("chroma", "data/chroma/chroma.sqlite3"),
]

DOC_KEY_EXACT = {
    "chroma:document", "document", "page_content", "text", "content"
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any) -> Any:
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except Exception:
        return None


def _connect_readonly(path: Path) -> sqlite3.Connection:
    return connect_sqlite_readonly(path, timeout=10, query_only=True)


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    return {str(row["name"]) for row in rows}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    safe = table.replace('"', '""')
    rows = conn.execute(f'PRAGMA table_info("{safe}")').fetchall()
    return {str(row["name"]) for row in rows}


def _rows(conn: sqlite3.Connection, table: str) -> sqlite3.Cursor:
    safe = table.replace('"', '""')
    return conn.execute(f'SELECT * FROM "{safe}"')


@contextmanager
def _source_table(path: Path, table: str, *, required=()):
    """Stream an optional source. Keep its read-only handle scoped to the consumer."""
    with readonly_sqlite(path, timeout=10, query_only=True, missing_ok=True) as db:
        if db is None or table not in _table_names(db):
            yield set(), ()
            return
        columns = _columns(db, table)
        yield columns, _rows(db, table) if columns.issuperset(required) else ()


def _embedding_metadata(conn: sqlite3.Connection, columns: set[str]):
    """Stream one embedding at a time. Older schemas can omit typed values."""
    values = ("string_value", "int_value", "float_value", "bool_value")
    fields = ", ".join(name for name in values if name in columns)
    rows = conn.execute(f"SELECT id, key, {fields} FROM embedding_metadata ORDER BY id")
    for embedding_id, entries in groupby(rows, key=lambda row: int(row["id"])):
        metadata = {}
        for row in entries:
            metadata[str(row["key"] or "")] = next((v for v in row[2:] if v is not None), None)
        yield embedding_id, metadata


def _session_class(session_id: str) -> str:
    value = (session_id or "").lower()
    markers = ("demo", "test", "acceptance", "fixture", "sample", "mock")
    if any(marker in value for marker in markers):
        return "demo_or_test_unverified"
    return "unverified_session"


def _record_id(record_type: str, canonical: str) -> str:
    return _sha256_text(record_type + "\n" + canonical)[:24]


def _canonical_experience(experience: dict[str, Any]) -> str:
    fields = {
        key: str(experience.get(key) or "").strip()
        for key in ("situation", "action", "outcome")
    }
    return json.dumps(fields, ensure_ascii=False, sort_keys=True)


class HistoricalExperienceExtractor:
    """Extract evidence candidates without changing source data."""

    def __init__(
        self,
        project_root: str | Path,
        output_dir: str | Path | None = None,
        include_chroma: bool = True,
    ) -> None:
        self.root = Path(project_root).resolve()
        self.include_chroma = include_chroma
        self.output_dir = (
            Path(output_dir).resolve()
            if output_dir
            else None
        )
        self.records: list[dict[str, Any]] = []
        self.experience_index: dict[str, dict[str, Any]] = {}
        self.record_index: dict[str, dict[str, Any]] = {}
        self.knowledge_documents: list[dict[str, Any]] = []
        self.inventory: list[dict[str, Any]] = []
        self.warnings: list[str] = []

    def _add_record(self, record: dict[str, Any], dedupe_experience: bool = False) -> None:
        if dedupe_experience and record.get("record_type") == "experience_candidate":
            key = record["content_fingerprint"]
            existing = self.experience_index.get(key)
            if existing:
                refs = existing.setdefault("source_refs", [])
                for ref in record.get("source_refs", []):
                    if ref not in refs:
                        refs.append(ref)
                classes = existing.setdefault("provenance_classes_seen", [])
                provenance_class = record.get("provenance_class")
                if provenance_class and provenance_class not in classes:
                    classes.append(provenance_class)
                return
            self.experience_index[key] = record
        else:
            record_id = str(record.get("record_id") or "")
            existing = self.record_index.get(record_id) if record_id else None
            if existing:
                refs = existing.setdefault("source_refs", [])
                for ref in record.get("source_refs", []):
                    if ref not in refs:
                        refs.append(ref)
                return
            if record_id:
                self.record_index[record_id] = record
        self.records.append(record)

    def _inventory_database(self, source_id: str, relative: str) -> dict[str, Any]:
        path = self.root / relative
        item: dict[str, Any] = {
            "source_id": source_id,
            "relative_path": relative,
            "exists": path.is_file(),
            "size_bytes": path.stat().st_size if path.is_file() else None,
            "tables": {},
            "quick_check": None,
        }
        if not path.is_file():
            self.inventory.append(item)
            self.warnings.append(f"missing_source:{relative}")
            return item
        try:
            with closing(_connect_readonly(path)) as conn:
                item["quick_check"] = conn.execute("PRAGMA quick_check").fetchone()[0]
                for table in sorted(_table_names(conn)):
                    safe = table.replace('"', '""')
                    count = conn.execute(
                        f'SELECT COUNT(*) FROM "{safe}"'
                    ).fetchone()[0]
                    item["tables"][table] = int(count)
        except Exception as exc:
            item["error"] = f"{type(exc).__name__}: {exc}"
            self.warnings.append(f"inventory_error:{relative}:{type(exc).__name__}")
        self.inventory.append(item)
        return item

    def _extract_agent_sessions(self, path: Path, source_id: str) -> None:
        if not path.is_file():
            return
        try:
            conn = _connect_readonly(path)
        except Exception as exc:
            self.warnings.append(f"open_error:{source_id}:{exc}")
            return
        with closing(conn):
            if "agent_sessions" not in _table_names(conn):
                return
            cols = _columns(conn, "agent_sessions")
            if not {"session_id", "snapshot_json"}.issubset(cols):
                self.warnings.append(f"schema_mismatch:{source_id}:agent_sessions")
                return
            for row in _rows(conn, "agent_sessions"):
                session_id = str(row["session_id"] or "")
                snapshot = _json_load(row["snapshot_json"])
                if not isinstance(snapshot, dict):
                    continue
                provenance_class = _session_class(session_id)
                experiences = snapshot.get("experiences", [])
                if isinstance(experiences, list):
                    for index, item in enumerate(experiences):
                        if not isinstance(item, dict):
                            continue
                        experience = {
                            "situation": str(item.get("situation") or "").strip(),
                            "action": str(item.get("action") or "").strip(),
                            "outcome": str(item.get("outcome") or "").strip(),
                        }
                        if not any(experience.values()):
                            continue
                        canonical = _canonical_experience(experience)
                        fingerprint = _sha256_text(canonical)
                        ref = {
                            "database": str(path.relative_to(self.root)),
                            "table": "agent_sessions",
                            "primary_key": session_id,
                            "json_path": f"experiences[{index}]",
                        }
                        self._add_record({
                            "record_id": _record_id("experience_candidate", canonical),
                            "record_type": "experience_candidate",
                            "experience": experience,
                            "content_fingerprint": fingerprint,
                            "source_refs": [ref],
                            "session_id": session_id,
                            "provenance_class": provenance_class,
                            "actor_attribution": "unknown_not_verified",
                            "eligibility": "manual_provenance_review_required",
                            "personal_experience_confirmed": False,
                            "created_at": row["updated_at"] if "updated_at" in cols else None,
                            "limitations": [
                                "Session snapshot does not by itself prove that the described event happened to the user.",
                                "Demo/test/acceptance session names are treated as unverified, not as personal history.",
                            ],
                        }, dedupe_experience=True)

                assessments = snapshot.get("assessments", [])
                if isinstance(assessments, list):
                    for index, assessment in enumerate(assessments):
                        if not isinstance(assessment, dict):
                            continue
                        selected = {
                            key: assessment.get(key)
                            for key in (
                                "hypotheses", "observations",
                                "follow_up_question", "limitation",
                                "cross_report", "verification",
                            )
                            if key in assessment
                        }
                        if not selected:
                            continue
                        self._add_record({
                            "record_id": _record_id(
                                "model_assessment",
                                json.dumps(selected, ensure_ascii=False, sort_keys=True, default=str),
                            ),
                            "record_type": "model_assessment",
                            "assessment": selected,
                            "source_refs": [{
                                "database": str(path.relative_to(self.root)),
                                "table": "agent_sessions",
                                "primary_key": session_id,
                                "json_path": f"assessments[{index}]",
                            }],
                            "session_id": session_id,
                            "actor_attribution": "assistant_generated_or_unverified",
                            "eligibility": "not_a_personal_experience_record",
                        })

    def _extract_adaptive_sessions(self, path: Path) -> None:
        with _source_table(path, "adaptive_mentor_sessions_v1", required=("session_id", "state_json")) as (_, rows):
            for row in rows:
                session_id = str(row["session_id"] or "")
                state = _json_load(row["state_json"])
                if not isinstance(state, dict):
                    continue
                history = state.get("history", [])
                if not isinstance(history, list):
                    continue
                for index, item in enumerate(history):
                    if not isinstance(item, dict):
                        continue
                    content = str(item.get("content") or "").strip()
                    if not content:
                        continue
                    role = str(item.get("role") or item.get("type") or "").lower()
                    if role in {"user", "human"}:
                        record_type = "user_interaction_candidate"
                        attribution = "explicit_user_role_in_history"
                    elif role in {"assistant", "ai"}:
                        record_type = "assistant_response"
                        attribution = "assistant_role_in_history"
                    else:
                        record_type = "unattributed_history_message"
                        attribution = "role_missing_or_unrecognized"
                    self._add_record({
                        "record_id": _record_id(record_type, content),
                        "record_type": record_type,
                        "content": content,
                        "source_refs": [{
                            "database": "data/user_memory.db",
                            "table": "adaptive_mentor_sessions_v1",
                            "primary_key": session_id,
                            "json_path": f"history[{index}]",
                        }],
                        "session_id": session_id,
                        "role": role or None,
                        "actor_attribution": attribution,
                        "eligibility": (
                            "interaction_only_not_experience"
                            if record_type != "unattributed_history_message"
                            else "manual_role_review_required"
                        ),
                    })

    def _extract_practice_plans(self, path: Path) -> None:
        with _source_table(path, "adaptive_practice_plans_v1") as (cols, rows):
            for row in rows:
                protocol = _json_load(row["protocol_json"]) if "protocol_json" in cols else None
                if not isinstance(protocol, dict):
                    continue
                plan_id = str(row["plan_id"]) if "plan_id" in cols else "unknown"
                status = str(row["status"]) if "status" in cols else "unknown"
                self._add_record({
                    "record_id": _record_id(
                        "planned_practice",
                        json.dumps({"plan_id": plan_id, "protocol": protocol}, ensure_ascii=False, sort_keys=True),
                    ),
                    "record_type": "planned_practice",
                    "plan_id": plan_id,
                    "status": status,
                    "task_a": protocol.get("task_a"),
                    "task_b": protocol.get("task_b"),
                    "output_a": protocol.get("output_a"),
                    "output_b": protocol.get("output_b"),
                    "limitations": protocol.get("limitations"),
                    "source_refs": [{
                        "database": "data/user_memory.db",
                        "table": "adaptive_practice_plans_v1",
                        "primary_key": plan_id,
                        "json_path": "protocol_json",
                    }],
                    "actor_attribution": "plan_record_not_execution_evidence",
                    "eligibility": "not_completed_practice_evidence",
                })

    def _extract_p5(self, path: Path) -> None:
        if not path.is_file():
            return
        with closing(_connect_readonly(path)) as conn:
            tables = _table_names(conn)
            if "rsi_observations_v1" in tables:
                cols = _columns(conn, "rsi_observations_v1")
                for row in _rows(conn, "rsi_observations_v1"):
                    question = str(row["question"] or "") if "question" in cols else ""
                    answer = str(row["answer"] or "") if "answer" in cols else ""
                    if not question and not answer:
                        continue
                    observation_id = str(row["observation_id"]) if "observation_id" in cols else "unknown"
                    self._add_record({
                        "record_id": _record_id("interaction_observation", question + "\n" + answer),
                        "record_type": "interaction_observation",
                        "observation_id": observation_id,
                        "session_id": row["session_id"] if "session_id" in cols else None,
                        "question": question,
                        "answer": answer,
                        "quality": _json_load(row["quality_json"]) if "quality_json" in cols else None,
                        "status": row["status"] if "status" in cols else None,
                        "source_refs": [{
                            "database": "data/superagent_rsi.db",
                            "table": "rsi_observations_v1",
                            "primary_key": observation_id,
                        }],
                        "actor_attribution": "question_field_not_independent_role_verification",
                        "eligibility": "interaction_only_not_personal_experience",
                    })
            if "rsi_test_cases_v1" in tables:
                cols = _columns(conn, "rsi_test_cases_v1")
                for row in _rows(conn, "rsi_test_cases_v1"):
                    case_id = str(row["case_id"]) if "case_id" in cols else "unknown"
                    self._add_record({
                        "record_id": _record_id(
                            "rsi_test_case",
                            str(row["user_message"] if "user_message" in cols else case_id),
                        ),
                        "record_type": "rsi_test_case",
                        "case_id": case_id,
                        "user_message": row["user_message"] if "user_message" in cols else None,
                        "expected_criteria": row["expected_criteria"] if "expected_criteria" in cols else None,
                        "forbidden_behaviors": row["forbidden_behaviors"] if "forbidden_behaviors" in cols else None,
                        "enabled": row["enabled"] if "enabled" in cols else None,
                        "source_refs": [{
                            "database": "data/superagent_rsi.db",
                            "table": "rsi_test_cases_v1",
                            "primary_key": case_id,
                        }],
                        "actor_attribution": "test_fixture_or_regression_case",
                        "eligibility": "not_a_new_user_experience",
                    })

    def _extract_autonomous_cycles(self, path: Path) -> None:
        with _source_table(path, "rsi_cycles_v1") as (cols, rows):
            for row in rows:
                cycle_id = str(row["cycle_id"]) if "cycle_id" in cols else "unknown"
                summary = _json_load(row["summary_json"]) if "summary_json" in cols else None
                self._add_record({
                    "record_id": _record_id("rsi_cycle_event", cycle_id),
                    "record_type": "rsi_cycle_event",
                    "cycle_id": cycle_id,
                    "status": row["status"] if "status" in cols else None,
                    "summary": summary,
                    "error_text": row["error_text"] if "error_text" in cols else None,
                    "source_refs": [{
                        "database": "data/superagent_autonomous_rsi.db",
                        "table": "rsi_cycles_v1",
                        "primary_key": cycle_id,
                    }],
                    "actor_attribution": "system_operation",
                    "eligibility": "not_personal_experience",
                })

    def _extract_knowledge_review(self, path: Path) -> None:
        with _source_table(path, "knowledge_reviews") as (cols, rows):
            for row in rows:
                item_id = str(row["item_id"]) if "item_id" in cols else "unknown"
                knowledge = _json_load(row["knowledge_json"]) if "knowledge_json" in cols else None
                self._add_record({
                    "record_id": _record_id("approved_knowledge", item_id),
                    "record_type": "approved_knowledge",
                    "item_id": item_id,
                    "concept": row["concept"] if "concept" in cols else None,
                    "review_status": row["review_status"] if "review_status" in cols else None,
                    "review_reason": row["review_reason"] if "review_reason" in cols else None,
                    "knowledge": knowledge,
                    "source_refs": [{
                        "database": "data/knowledge.db",
                        "table": "knowledge_reviews",
                        "primary_key": item_id,
                    }],
                    "actor_attribution": "knowledge_source_not_personal_experience",
                    "eligibility": "knowledge_rag_only",
                })

    def _extract_chroma(self, path: Path) -> None:
        if not path.is_file():
            return
        with closing(_connect_readonly(path)) as conn:
            tables = _table_names(conn)
            if "embedding_metadata" not in tables:
                self.warnings.append("chroma_missing_embedding_metadata")
                return
            meta_cols = _columns(conn, "embedding_metadata")
            required = {"id", "key", "string_value"}
            if not required.issubset(meta_cols):
                self.warnings.append("chroma_embedding_metadata_schema_mismatch")
                return

            key_counts = conn.execute("""
                SELECT key, COUNT(*) AS n
                FROM embedding_metadata
                WHERE string_value IS NOT NULL
                GROUP BY key
                ORDER BY n DESC, key
            """).fetchall()

            doc_keys = set()
            for row in key_counts:
                key = str(row["key"] or "")
                low = key.lower()
                if low in DOC_KEY_EXACT or "document" in low or "page_content" in low:
                    doc_keys.add(key)

            if not doc_keys:
                self.warnings.append("chroma_document_key_not_identified")
                return

            collection_by_embedding: dict[int, str] = {}
            if {"embeddings", "segments", "collections"}.issubset(tables):
                try:
                    mapping = conn.execute("""
                        SELECT e.id AS embedding_row_id, c.name AS collection_name
                        FROM embeddings e
                        LEFT JOIN segments s ON s.id = e.segment_id
                        LEFT JOIN collections c ON c.id = s.collection
                    """)
                    collection_by_embedding = {
                        int(row["embedding_row_id"]): str(row["collection_name"] or "")
                        for row in mapping
                    }
                except Exception:
                    self.warnings.append("chroma_collection_mapping_unavailable")

            for embedding_row_id, metadata in _embedding_metadata(conn, meta_cols):
                document = None
                document_key = None
                for key, value in metadata.items():
                    if key in doc_keys and isinstance(value, str) and value.strip():
                        document = value
                        document_key = key
                        break
                if not document:
                    continue
                source_meta = {
                    key: value for key, value in metadata.items()
                    if key != document_key
                }
                canonical = _sha256_text(document)
                self.knowledge_documents.append({
                    "record_id": _record_id("knowledge_document", canonical),
                    "record_type": "knowledge_document",
                    "document_sha256": canonical,
                    "document_text": document,
                    "document_length": len(document),
                    "document_key": document_key,
                    "collection": collection_by_embedding.get(embedding_row_id),
                    "metadata": source_meta,
                    "source_refs": [{
                        "database": "data/chroma/chroma.sqlite3",
                        "table": "embedding_metadata",
                        "primary_key": str(embedding_row_id),
                    }],
                    "actor_attribution": "not_applicable_knowledge_corpus",
                    "eligibility": "knowledge_rag_only_not_personal_experience",
                })

    def run(self) -> dict[str, Any]:
        self.root.mkdir(parents=True, exist_ok=True)
        for source_id, relative in SOURCE_DATABASES:
            if source_id == "chroma" and not self.include_chroma:
                continue
            self._inventory_database(source_id, relative)

        paths = {source_id: self.root / relative for source_id, relative in SOURCE_DATABASES}
        for source in ("personal_memory", "memory_archive_57", "memory_archive_65"):
            self._extract_agent_sessions(paths[source], source)
        self._extract_adaptive_sessions(paths["personal_memory"])
        self._extract_practice_plans(paths["personal_memory"])
        self._extract_p5(paths["p5_rsi"])
        self._extract_autonomous_cycles(paths["autonomous_rsi"])
        self._extract_knowledge_review(paths["knowledge"])
        if self.include_chroma:
            self._extract_chroma(paths["chroma"])

        if self.output_dir is None:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_dir = self.root / "reports" / "historical_experience_extractor_v1" / stamp
        else:
            output_dir = self.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)

        experiences = [
            item for item in self.records
            if item.get("record_type") == "experience_candidate"
        ]
        type_counts = Counter(item.get("record_type", "unknown") for item in self.records)
        provenance_counts = Counter(item.get("provenance_class", "not_applicable") for item in experiences)

        self._write_jsonl(output_dir / "all_records.jsonl", self.records)
        self._write_jsonl(output_dir / "candidate_experiences.jsonl", experiences)
        self._write_jsonl(output_dir / "knowledge_documents.jsonl", self.knowledge_documents)
        (output_dir / "source_inventory.json").write_text(
            json.dumps(self.inventory, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

        review_path = output_dir / "experience_review_queue.csv"
        with review_path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "record_id", "session_id", "provenance_class",
                    "actor_attribution", "eligibility", "situation",
                    "action", "outcome", "source_refs",
                ],
            )
            writer.writeheader()
            for item in experiences:
                exp = item.get("experience", {})
                writer.writerow({
                    "record_id": item.get("record_id"),
                    "session_id": item.get("session_id"),
                    "provenance_class": item.get("provenance_class"),
                    "actor_attribution": item.get("actor_attribution"),
                    "eligibility": item.get("eligibility"),
                    "situation": exp.get("situation"),
                    "action": exp.get("action"),
                    "outcome": exp.get("outcome"),
                    "source_refs": json.dumps(item.get("source_refs", []), ensure_ascii=False),
                })

        summary = {
            "generated_at": _now(),
            "project_root": str(self.root),
            "output_dir": str(output_dir),
            "mode": "read_only_source_extraction",
            "source_database_writes": 0,
            "llm_calls": 0,
            "automatic_personal_attribution": False,
            "experience_candidate_count": len(experiences),
            "experience_provenance_counts": dict(provenance_counts),
            "record_type_counts": dict(type_counts),
            "knowledge_document_count": len(self.knowledge_documents),
            "missing_sources": [
                item["relative_path"] for item in self.inventory
                if not item.get("exists")
            ],
            "warnings": self.warnings,
            "important_policy": (
                "No candidate is promoted to confirmed personal experience. "
                "Human provenance review is required."
            ),
        }
        (output_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        return summary

    @staticmethod
    def _write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as handle:
            for item in records:
                handle.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract historical experience candidates in read-only mode."
    )
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--skip-chroma", action="store_true")
    args = parser.parse_args(argv)

    try:
        extractor = HistoricalExperienceExtractor(
            project_root=args.project_root,
            output_dir=args.output_dir,
            include_chroma=not args.skip_chroma,
        )
        summary = extractor.run()
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as exc:
        print(
            json.dumps({
                "ok": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
            }, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
