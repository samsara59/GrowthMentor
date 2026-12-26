"""P10 unified data center for GrowthMentor-Agent.

Uses the existing superagent_engine.db as the canonical metadata/event database.
Existing domain stores and Chroma remain source-of-truth systems until a separately
approved, row-verified migration is performed. This module never copies raw user
messages, book text, prompts, credentials, embeddings, or model weights.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from app.core.value_codec import canonical_json as _json, sha256_json as _sha, sha256_file_if_exists as _file_sha
from app.core.sqlite_utils import open_query_only as _readonly

SOURCE_SPECS = (
    ("user_memory", "data/user_memory.db", "personal_memory", "authoritative"),
    ("knowledge_reviews", "data/knowledge.db", "knowledge_review", "authoritative"),
    ("engine", "data/superagent_engine.db", "brain_governance", "primary"),
    ("chroma", "data/chroma/chroma.sqlite3", "vector_index", "index"),
    ("evidence", "data/superagent_evidence.db", "practice_evidence", "domain_store"),
    ("experience", "data/superagent_experience.db", "cross_project_experience", "domain_store"),
    ("p5", "data/superagent_rsi.db", "nonparametric_rsi", "domain_store"),
    ("p6", "data/superagent_parameter_rsi.db", "parameter_rsi", "domain_store"),
    ("p7", "data/superagent_architecture_rsi.db", "architecture_rsi", "domain_store"),
    ("autonomous_rsi", "data/superagent_autonomous_rsi.db", "autonomous_rsi", "domain_store"),
    ("historical", "data/historical_mentors.db", "historical_knowledge", "domain_store"),
    ("mao", "data/mao_cognition_rsi.db", "historical_method_feedback", "domain_store"),
    ("checkpoints_multiagent", "data/multiagent76_checkpoints.sqlite", "workflow_checkpoint", "operational"),
    ("checkpoints_supervisor", "data/supervisor75_checkpoints.sqlite", "workflow_checkpoint", "operational"),
    ("checkpoints_workflow", "data/workflow74_checkpoints.sqlite", "workflow_checkpoint", "operational"),
    ("user_memory_archive_57", "data/user_memory_before_lesson57.db", "legacy_backup", "archive"),
    ("user_memory_archive_65", "data/user_memory_before_lesson65.db", "legacy_backup", "archive"),
)

# Only metadata columns are copied into the central catalog. Source content stays
# in its original domain store and is retrieved through the existing service.
SAFE_METADATA_COLUMNS = {
    "evidence_cards_v1": {"evidence_id", "source_type", "source_system", "related_project_id",
        "session_id", "review_status", "actor_attribution", "source_fingerprint", "created_at", "updated_at"},
    "cross_project_patterns_v1": {"pattern_id", "name", "actor_scope", "status", "created_at", "updated_at"},
    "rsi_feedback_v1": {"feedback_id", "session_id", "issue_category", "severity", "status", "source_ref", "created_at"},
    "rsi_candidates_v1": {"candidate_id", "category", "status", "created_at", "updated_at"},
    "parameter_datasets_v1": {"dataset_id", "name", "status", "example_count", "created_at"},
    "parameter_adapters_v1": {"adapter_id", "model_id", "status", "created_at"},
    "architecture_candidates_v1": {"candidate_id", "profile", "status", "created_at"},
    "rsi_cycles_v1": {"cycle_id", "status", "created_at"},
    "historical_people_v1": {"person_id", "name", "created_at"},
    "historical_sources_v1": {"source_id", "person_id", "source_type", "created_at"},
    "mao_rsi_metadata_v1": {"person_id", "knowledge_category", "created_at"},
    "mao_method_versions_v1": {"version_id", "status", "created_at"},
    "adaptive_mentor_sessions_v1": {"session_id", "created_at", "updated_at"},
    "adaptive_practice_plans_v1": {"plan_id", "session_id", "status", "created_at", "updated_at"},
    "adaptive_practice_logs_v1": {"log_id", "plan_id", "session_id", "arm"},
    "agent_sessions": {"session_id", "created_at", "updated_at"},
    "knowledge_reviews": {"review_id", "source_id", "status", "created_at"},
    "brain_runs_v1": {"run_id", "request_id", "session_id", "project_id", "source",
        "route", "action", "outcome", "error_type", "created_at"},
    "project_events_v1": {"id", "project_id", "event_type", "state", "created_at"},
    "tickets": {"id", "project_id", "state", "created_at", "updated_at"},
}

CONTRACTS = {
    "research": {
        "allowed_evidence": ["registered_status_json", "explicit_user_review", "approved_evidence_cards"],
        "read_only": True,
        "forbidden": ["raw_dataset_contents", "credentials", "model_weights", "private_records", "unreviewed_claims"],
        "attribution_default": "unknown",
    },
    "software": {
        "allowed_evidence": ["registered_status_json", "explicit_test_summary", "explicit_user_review"],
        "read_only": True,
        "forbidden": ["source_code_execution", "credentials", "external_writes", "unreviewed_claims"],
        "attribution_default": "unknown",
    },
    "general": {
        "allowed_evidence": ["registered_status_json", "explicit_user_review"],
        "read_only": True,
        "forbidden": ["recursive_directory_scan", "credentials", "private_records", "external_writes"],
        "attribution_default": "unknown",
    },
    "unknown": {
        "allowed_evidence": ["registered_project_metadata_only"],
        "read_only": True,
        "forbidden": ["file_scan", "code_execution", "external_writes", "personal_attribution"],
        "attribution_default": "unknown",
    },
}


class UnifiedDataCenter:
    """Logical unified data plane backed by the existing Brain/Governance DB."""

    def __init__(self, root: str | Path, *, db_path: str | Path | None = None):
        self.root = Path(root).resolve()
        self.db_path = Path(db_path).resolve() if db_path else self.root / "data" / "superagent_engine.db"
        self.registry_path = self.root / "config" / "superagent_projects.json"

    def _connect(self):
        if not self.db_path.is_file():
            raise FileNotFoundError(f"主数据库不存在：{self.db_path}")
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _ensure_schema(self, db: sqlite3.Connection):
        db.executescript("""
        CREATE TABLE IF NOT EXISTS gm_data_sources_v1(
            source_id TEXT PRIMARY KEY, relative_path TEXT NOT NULL, source_type TEXT NOT NULL,
            storage_role TEXT NOT NULL, exists_flag INTEGER NOT NULL, size_bytes INTEGER,
            sha256 TEXT, integrity_status TEXT, table_count INTEGER NOT NULL DEFAULT 0,
            metadata_json TEXT NOT NULL DEFAULT '{}', last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_data_objects_v1(
            object_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, object_name TEXT NOT NULL,
            row_count INTEGER, schema_sha256 TEXT, metadata_json TEXT NOT NULL DEFAULT '{}',
            last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_id, object_name)
        );
        CREATE TABLE IF NOT EXISTS gm_data_records_v1(
            record_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, table_name TEXT NOT NULL,
            source_pk TEXT NOT NULL, record_type TEXT NOT NULL, project_id TEXT,
            actor_attribution TEXT, review_status TEXT, metadata_json TEXT NOT NULL,
            record_fingerprint TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_id, table_name, source_pk)
        );
        CREATE INDEX IF NOT EXISTS gm_data_records_type_v1 ON gm_data_records_v1(record_type, project_id);
        CREATE TABLE IF NOT EXISTS gm_registered_projects_v1(
            project_id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
            project_type TEXT NOT NULL, integration TEXT, metadata_json TEXT NOT NULL,
            last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_evidence_contracts_v1(
            project_type TEXT PRIMARY KEY, contract_json TEXT NOT NULL,
            contract_sha256 TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_data_sync_runs_v1(
            sync_id TEXT PRIMARY KEY, status TEXT NOT NULL, sources_seen INTEGER NOT NULL,
            objects_seen INTEGER NOT NULL, records_seen INTEGER NOT NULL,
            summary_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_rsi_runs_v1(
            run_id TEXT PRIMARY KEY, trigger_type TEXT NOT NULL, status TEXT NOT NULL,
            diagnosis_json TEXT NOT NULL, cycle_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_rsi_candidates_v1(
            candidate_id TEXT PRIMARY KEY, level TEXT NOT NULL, target_layer TEXT NOT NULL,
            source_refs_json TEXT NOT NULL, rationale TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS gm_rsi_decisions_v1(
            decision_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, action TEXT NOT NULL,
            reviewer TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)

    def _source_inventory(self):
        result = []
        for source_id, rel, source_type, role in SOURCE_SPECS:
            path = self.root / Path(rel)
            item = {
                "source_id": source_id, "relative_path": rel.replace("\\", "/"),
                "source_type": source_type, "storage_role": role,
                "exists": path.is_file(), "size_bytes": path.stat().st_size if path.is_file() else None,
                "sha256": None if source_id == "engine" else _file_sha(path),
                "integrity_status": "not_checked", "table_count": 0, "objects": [],
            }
            if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                try:
                    with closing(_readonly(path)) as source:
                        if source_id == "engine":
                            item["integrity_status"] = "primary_database_not_self_hashed"
                        else:
                            item["integrity_status"] = source.execute("PRAGMA integrity_check").fetchone()[0]
                        tables = source.execute(
                            "SELECT name, sql FROM sqlite_master WHERE type='table' "
                            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                        ).fetchall()
                        item["table_count"] = len(tables)
                        for table in tables:
                            name = str(table["name"])
                            # Chroma internals and checkpoint blobs are catalogued only.
                            try:
                                count = int(source.execute(f'SELECT COUNT(*) FROM "{name.replace(chr(34), chr(34)*2)}"').fetchone()[0])
                            except sqlite3.Error:
                                count = None
                            schema_sha = _sha(table["sql"] or "")
                            item["objects"].append({
                                "name": name, "row_count": count, "schema_sha256": schema_sha,
                            })
                except Exception as exc:
                    item["integrity_status"] = f"read_error:{type(exc).__name__}"
            result.append(item)
        return result

    def _safe_record_refs(self, source_id: str, rel: str):
        path = self.root / Path(rel)
        if not path.is_file() or path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
            return []
        if source_id in {"chroma", "checkpoints_multiagent", "checkpoints_supervisor", "checkpoints_workflow",
                         "user_memory_archive_57", "user_memory_archive_65"}:
            return []
        output = []
        try:
            with closing(_readonly(path)) as db:
                tables = {r["name"] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()}
                for table, allowed in SAFE_METADATA_COLUMNS.items():
                    if table not in tables:
                        continue
                    columns = db.execute(f'PRAGMA table_info("{table}")').fetchall()
                    names = [c["name"] for c in columns]
                    pk = next((c["name"] for c in columns if c["pk"]), None)
                    if not pk:
                        pk = "rowid"
                    selected = [pk] + [c for c in allowed if c in names and c != pk]
                    select_sql = ", ".join(f'"{c}"' if c != "rowid" else "rowid" for c in selected)
                    rows = db.execute(
                        f'SELECT {select_sql} FROM "{table}" ORDER BY {pk if pk == "rowid" else chr(34)+pk+chr(34)} DESC LIMIT 2000'
                    ).fetchall()
                    for row in rows:
                        raw = dict(row)
                        source_pk = str(raw.pop(pk, ""))
                        meta = {k: raw[k] for k in raw if k in allowed and raw[k] is not None}
                        project_id = meta.get("related_project_id") or meta.get("project_id")
                        actor = meta.get("actor_attribution") or meta.get("actor_scope")
                        review = meta.get("review_status") or meta.get("status")
                        record_id = _sha([source_id, table, source_pk])
                        output.append({
                            "record_id": record_id, "source_id": source_id, "table_name": table,
                            "source_pk": source_pk, "record_type": table, "project_id": project_id,
                            "actor_attribution": actor, "review_status": review,
                            "metadata_json": _json(meta), "record_fingerprint": _sha(meta),
                        })
        except (sqlite3.Error, OSError):
            return output
        return output

    def _sync_projects(self, db: sqlite3.Connection):
        if not self.registry_path.is_file():
            return 0
        try:
            payload = json.loads(self.registry_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return 0
        projects = payload.get("projects", []) if isinstance(payload, dict) else []
        count = 0
        for project in projects:
            if not isinstance(project, dict) or not project.get("id"):
                continue
            ptype = str(project.get("project_type") or "unknown").strip().lower()
            contract = CONTRACTS.get(ptype, CONTRACTS["unknown"])
            db.execute(
                "INSERT INTO gm_registered_projects_v1(project_id,name,role,project_type,integration,metadata_json) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET "
                "name=excluded.name,role=excluded.role,project_type=excluded.project_type,"
                "integration=excluded.integration,metadata_json=excluded.metadata_json,last_seen_at=CURRENT_TIMESTAMP",
                (str(project["id"]), str(project.get("name") or project["id"]),
                 str(project.get("role") or "practice"), ptype,
                 project.get("integration"), _json({
                     "path": project.get("path"), "path_env": project.get("path_env"),
                     "description": project.get("description"),
                 })),
            )
            db.execute(
                "INSERT INTO gm_evidence_contracts_v1(project_type,contract_json,contract_sha256) "
                "VALUES(?,?,?) ON CONFLICT(project_type) DO UPDATE SET "
                "contract_json=excluded.contract_json,contract_sha256=excluded.contract_sha256,"
                "updated_at=CURRENT_TIMESTAMP",
                (ptype, _json(contract), _sha(contract)),
            )
            count += 1
        for ptype, contract in CONTRACTS.items():
            db.execute(
                "INSERT INTO gm_evidence_contracts_v1(project_type,contract_json,contract_sha256) "
                "VALUES(?,?,?) ON CONFLICT(project_type) DO NOTHING",
                (ptype, _json(contract), _sha(contract)),
            )
        return count

    def sync(self) -> dict[str, Any]:
        """Explicitly refresh catalog, safe metadata references and project contracts."""
        inventory = self._source_inventory()
        refs = []
        for item in inventory:
            refs.extend(self._safe_record_refs(item["source_id"], item["relative_path"]))
        sync_id = "sync_" + uuid.uuid4().hex[:20]
        if not self.db_path.is_file():
            raise FileNotFoundError(f"必须复用已有主数据库，拒绝新建：{self.db_path}")
        with closing(self._connect()) as db, db:
            self._ensure_schema(db)
            db.execute("UPDATE gm_data_records_v1 SET active=0")
            for item in inventory:
                db.execute(
                    "INSERT INTO gm_data_sources_v1(source_id,relative_path,source_type,storage_role,"
                    "exists_flag,size_bytes,sha256,integrity_status,table_count,metadata_json) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET "
                    "relative_path=excluded.relative_path,source_type=excluded.source_type,"
                    "storage_role=excluded.storage_role,exists_flag=excluded.exists_flag,"
                    "size_bytes=excluded.size_bytes,sha256=excluded.sha256,"
                    "integrity_status=excluded.integrity_status,table_count=excluded.table_count,"
                    "metadata_json=excluded.metadata_json,last_seen_at=CURRENT_TIMESTAMP",
                    (item["source_id"], item["relative_path"], item["source_type"], item["storage_role"],
                     int(item["exists"]), item["size_bytes"], item["sha256"], item["integrity_status"],
                     item["table_count"], _json({"objects": item["objects"]})),
                )
                for obj in item["objects"]:
                    object_id = _sha([item["source_id"], obj["name"]])
                    db.execute(
                        "INSERT INTO gm_data_objects_v1(object_id,source_id,object_name,row_count,schema_sha256,metadata_json) "
                        "VALUES(?,?,?,?,?,?) ON CONFLICT(source_id,object_name) DO UPDATE SET "
                        "row_count=excluded.row_count,schema_sha256=excluded.schema_sha256,"
                        "metadata_json=excluded.metadata_json,last_seen_at=CURRENT_TIMESTAMP",
                        (object_id, item["source_id"], obj["name"], obj["row_count"],
                         obj["schema_sha256"], _json({})),
                    )
            for ref in refs:
                db.execute(
                    "INSERT INTO gm_data_records_v1(record_id,source_id,table_name,source_pk,record_type,"
                    "project_id,actor_attribution,review_status,metadata_json,record_fingerprint,active) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,1) ON CONFLICT(source_id,table_name,source_pk) DO UPDATE SET "
                    "project_id=excluded.project_id,actor_attribution=excluded.actor_attribution,"
                    "review_status=excluded.review_status,metadata_json=excluded.metadata_json,"
                    "record_fingerprint=excluded.record_fingerprint,active=1,last_seen_at=CURRENT_TIMESTAMP",
                    (ref["record_id"], ref["source_id"], ref["table_name"], ref["source_pk"],
                     ref["record_type"], ref["project_id"], ref["actor_attribution"],
                     ref["review_status"], ref["metadata_json"], ref["record_fingerprint"]),
                )
            projects = self._sync_projects(db)
            summary = {
                "sources": len(inventory), "existing_sources": sum(x["exists"] for x in inventory),
                "objects": sum(len(x["objects"]) for x in inventory),
                "records": len(refs), "projects": projects,
                "missing_sources": [x["relative_path"] for x in inventory if not x["exists"]],
                "integrity_errors": [x["relative_path"] for x in inventory
                                     if x["exists"] and str(x["integrity_status"]).startswith("read_error")],
            }
            db.execute(
                "INSERT INTO gm_data_sync_runs_v1(sync_id,status,sources_seen,objects_seen,records_seen,summary_json) "
                "VALUES(?,?,?,?,?,?)",
                (sync_id, "completed", summary["sources"], summary["objects"],
                 summary["records"], _json(summary)),
            )
        return {"sync_id": sync_id, **summary}

    def status(self) -> dict[str, Any]:
        if not self.db_path.is_file():
            return {"database_exists": False, "database_path": str(self.db_path),
                    "message": "主数据库不存在；status 不会自动创建数据库"}
        with closing(self._connect()) as db:
            tables = {r["name"] for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'gm_%'"
            )}
            def count(table):
                return db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] if table in tables else 0
            return {
                "database_exists": True, "database_path": str(self.db_path),
                "sources": count("gm_data_sources_v1"),
                "existing_sources": db.execute(
                    "SELECT COUNT(*) FROM gm_data_sources_v1 WHERE exists_flag=1"
                ).fetchone()[0] if "gm_data_sources_v1" in tables else 0,
                "objects": count("gm_data_objects_v1"),
                "records": count("gm_data_records_v1"),
                "active_records": db.execute(
                    "SELECT COUNT(*) FROM gm_data_records_v1 WHERE active=1"
                ).fetchone()[0] if "gm_data_records_v1" in tables else 0,
                "projects": count("gm_registered_projects_v1"),
                "contracts": count("gm_evidence_contracts_v1"),
                "last_sync": dict(db.execute(
                    "SELECT * FROM gm_data_sync_runs_v1 ORDER BY created_at DESC LIMIT 1"
                ).fetchone() or {}) if "gm_data_sync_runs_v1" in tables else None,
            }

    def project_dashboard(self) -> list[dict[str, Any]]:
        """Return per-project evidence counts and the applicable read-only contract."""
        if not self.db_path.is_file():
            return []
        with closing(self._connect()) as db:
            projects = db.execute(
                "SELECT project_id,name,role,project_type,integration,metadata_json "
                "FROM gm_registered_projects_v1 ORDER BY role, name"
            ).fetchall() if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gm_registered_projects_v1'"
            ).fetchone() else []
            dashboard = []
            for project in projects:
                contract_row = db.execute(
                    "SELECT contract_json FROM gm_evidence_contracts_v1 WHERE project_type=?",
                    (project["project_type"],),
                ).fetchone()
                records = db.execute(
                    "SELECT COUNT(*) AS total, "
                    "SUM(CASE WHEN review_status='pending' THEN 1 ELSE 0 END) AS pending, "
                    "SUM(CASE WHEN review_status='accepted' THEN 1 ELSE 0 END) AS accepted "
                    "FROM gm_data_records_v1 WHERE active=1 AND project_id=?",
                    (project["project_id"],),
                ).fetchone() if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gm_data_records_v1'"
                ).fetchone() else {"total": 0, "pending": 0, "accepted": 0}
                dashboard.append({
                    "project_id": project["project_id"],
                    "name": project["name"],
                    "role": project["role"],
                    "project_type": project["project_type"],
                    "integration": project["integration"],
                    "record_count": int(records["total"] or 0),
                    "pending_review": int(records["pending"] or 0),
                    "accepted_review": int(records["accepted"] or 0),
                    "contract": json.loads(contract_row["contract_json"]) if contract_row else CONTRACTS["unknown"],
                    "project_metadata": json.loads(project["metadata_json"] or "{}"),
                })
            return dashboard

    def recent_records(self, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit 必须为 1–500")
        if not self.db_path.is_file():
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT record_id,source_id,table_name,source_pk,record_type,project_id,"
                "actor_attribution,review_status,metadata_json,record_fingerprint "
                "FROM gm_data_records_v1 WHERE active=1 ORDER BY last_seen_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) | {"metadata": json.loads(r["metadata_json"])} for r in rows]
