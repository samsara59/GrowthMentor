"""P3: provenance-aware practice-to-cognition evidence bridge.

The bridge reads existing GrowthMentor and project-event databases in SQLite
read-only mode. It writes only a separate local evidence index. It does not
infer strengths, alter source records, or modify external project directories.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from app.core.sqlite_utils import BridgeStore, readonly_sqlite
from app.core.value_codec import canonical_json as _json, sha256_json as _sha, clip_text_1800 as _clip


ACTORS = {"user", "team", "agent", "unknown"}
REVIEW_STATES = {"pending", "accepted", "rejected"}
SOURCE_TYPES = {"practice_ab", "experience_record", "project_event", "practice_project_metadata"}
DECISION_WORDS = (
    "下一步", "继续", "复盘", "回顾", "总结", "比较", "对比", "实践",
    "经验", "目标", "计划", "选择", "方向", "投入", "适合", "兴趣",
    "优势", "职业", "决策", "经历", "能力", "recommend", "compare",
    "decision", "practice", "experience", "strength", "career",
)


def _table_exists(db: sqlite3.Connection, table: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


@contextmanager
def _readonly_db(path: str | Path):
    """Open an existing SQLite file read-only; never initialize source tables."""
    with readonly_sqlite(path, timeout=10, missing_ok=True) as db:
        yield db


def extract_practice_records(db_path: str | Path, session_id: str) -> tuple[list[dict], str]:
    """Extract only eligible completed A/B cards from the original PracticeStore."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id or ""):
        raise ValueError("无效会话 ID")
    records: list[dict] = []
    with _readonly_db(db_path) as db:
        if db is None:
            return records, "source_missing"
        required = ("adaptive_practice_plans_v1", "adaptive_practice_logs_v1")
        if not all(_table_exists(db, name) for name in required):
            return records, "tables_missing"
        plans = db.execute(
            "SELECT plan_id,session_id,protocol_json,status,created_at,updated_at "
            "FROM adaptive_practice_plans_v1 WHERE session_id=? ORDER BY plan_id",
            (session_id,),
        ).fetchall()
        from app.agent.experience_learning import make_card
        for row in plans:
            if row["status"] != "completed":
                continue
            try:
                protocol = json.loads(row["protocol_json"])
            except (TypeError, ValueError):
                continue
            logs = [dict(item) for item in db.execute(
                "SELECT arm,minutes,willingness,engagement "
                "FROM adaptive_practice_logs_v1 WHERE session_id=? AND plan_id=? "
                "ORDER BY log_id",
                (session_id, row["plan_id"]),
            ).fetchall()]
            plan = {"plan_id": int(row["plan_id"]), "status": row["status"], "protocol": protocol}
            try:
                card = make_card(session_id, plan, logs)
            except (TypeError, ValueError, KeyError):
                # Misaligned or malformed historical plans are not evidence.
                continue
            if card is None:
                continue
            a, b = card["options"]["A"], card["options"]["B"]
            sa, sb = card["scores"]["A"], card["scores"]["B"]
            summary = (
                f"A：{a}（n={sa['n']}，再投入意愿={sa['willingness_mean']}/5，"
                f"过程投入感={sa['engagement_mean']}/5）；"
                f"B：{b}（n={sb['n']}，再投入意愿={sb['willingness_mean']}/5，"
                f"过程投入感={sb['engagement_mean']}/5）。"
                f"观察：{card['pattern']}。限制：{card['limitation']}。"
                f"建议：{card['next_action']}。"
            )
            records.append({
                "source_key": card["source_id"],
                "source_type": "practice_ab",
                "source_system": "user_memory.db",
                "source_project_id": "growthmentor",
                "related_project_id": None,
                "session_id": session_id,
                "source_ref": f"adaptive_practice_plans_v1:{row['plan_id']}",
                "reporter": "user",
                "verification_status": "user_self_report_only",
                "title": _clip(f"A/B 实践：{a} vs {b}", 180),
                "summary": _clip(summary, 1800),
                "source_fingerprint": card["fingerprint"],
                "source_timestamp": row["updated_at"] or row["created_at"],
            })
    return records, "ok"


def extract_experience_records(db_path: str | Path, session_id: str) -> tuple[list[dict], str]:
    """Extract original interview experiences, excluding model-generated assessments."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id or ""):
        raise ValueError("无效会话 ID")
    records: list[dict] = []
    with _readonly_db(db_path) as db:
        if db is None:
            return records, "source_missing"
        if not _table_exists(db, "agent_sessions"):
            return records, "tables_missing"
        row = db.execute(
            "SELECT snapshot_json,updated_at FROM agent_sessions WHERE session_id=?",
            (session_id,),
        ).fetchone()
        if row is None:
            return records, "empty"
        try:
            snapshot = json.loads(row["snapshot_json"])
        except (TypeError, ValueError):
            return records, "invalid_snapshot"
        experiences = snapshot.get("experiences", []) if isinstance(snapshot, dict) else []
        if not isinstance(experiences, list):
            return records, "invalid_experiences"
        for index, experience in enumerate(experiences, start=1):
            if not isinstance(experience, dict):
                continue
            situation = _clip(experience.get("situation"), 500)
            action = _clip(experience.get("action"), 700)
            outcome = _clip(experience.get("outcome"), 500)
            if not any((situation, action, outcome)):
                continue
            summary = (
                f"情境：{situation or '未记录'}\n"
                f"行动：{action or '未记录'}\n"
                f"结果：{outcome or '未记录'}\n"
                "来源为用户在原经历访谈中的记录；未把模型评估或跨经历报告复制为事实。"
            )
            records.append({
                "source_key": f"experience:{session_id}:{index}",
                "source_type": "experience_record",
                "source_system": "user_memory.db",
                "source_project_id": "growthmentor",
                "related_project_id": None,
                "session_id": session_id,
                "source_ref": f"agent_sessions:{session_id}:experiences[{index - 1}]",
                "reporter": "user",
                "verification_status": "user_self_report_only",
                "title": f"原始经历记录 #{index}",
                "summary": _clip(summary, 1800),
                "source_fingerprint": _sha({"session_id": session_id, "index": index, "experience": experience}),
                "source_timestamp": row["updated_at"],
            })
    return records, "ok"


def extract_project_event_records(db_path: str | Path, limit: int = 200) -> tuple[list[dict], str]:
    """Extract bounded project-state events; an event never establishes its actor."""
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit 必须为 1 到 500")
    records: list[dict] = []
    with _readonly_db(db_path) as db:
        if db is None:
            return records, "source_missing"
        if not _table_exists(db, "project_events_v1"):
            return records, "tables_missing"
        rows = db.execute(
            "SELECT id,project_id,sequence,changed_signals,state,created_at "
            "FROM project_events_v1 ORDER BY created_at DESC,sequence DESC LIMIT ?",
            (limit,),
        ).fetchall()
        for row in rows:
            project_id = str(row["project_id"])
            payload = {
                "id": str(row["id"]),
                "project_id": project_id,
                "sequence": int(row["sequence"]),
                "changed_signals": str(row["changed_signals"]),
                "state": str(row["state"]),
                "created_at": row["created_at"],
            }
            summary = (
                f"项目：{project_id}；事件序号：{payload['sequence']}；"
                f"状态：{payload['state']}；变化信号：{payload['changed_signals']}。"
                "该记录只证明系统观察到项目状态变化，不证明由谁完成、具体贡献量或成果质量。"
            )
            records.append({
                "source_key": f"project_event:{payload['id']}",
                "source_type": "project_event",
                "source_system": "superagent_engine.db",
                "source_project_id": project_id,
                "related_project_id": project_id,
                "session_id": None,
                "source_ref": f"project_events_v1:{payload['id']}",
                "reporter": "system",
                "verification_status": "project_state_observed",
                "title": _clip(f"项目状态变化 · {project_id} · #{payload['sequence']}", 180),
                "summary": _clip(summary, 1200),
                "source_fingerprint": _sha(payload),
                "source_timestamp": row["created_at"],
            })
    return records, "ok"


def _quote_identifier(value: str) -> str:
    """Quote an identifier selected from a fixed internal allowlist."""
    return '"' + value.replace('"', '""') + '"'


def scholar_project_local_id(external_project_id: str) -> str:
    """Stable local ID for one ScholarRSI project; does not expose source IDs."""
    value = str(external_project_id or "").strip()
    if not value or len(value) > 256:
        raise ValueError("ScholarRSI project ID is missing or too long")
    return "scholar_rsi_proj_" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def extract_scholar_project_records(
    db_path: str | Path, *, parent_project_id: str = "scholar_rsi", limit: int = 500
) -> tuple[list[dict], str, list[dict]]:
    """Read only the ScholarRSI `projects` table's allowlisted metadata columns.

    Never reads manuscript bodies, literature chunks, annotations, critic notes,
    model prompts/outputs, or task payloads. The source connection is read-only
    and query_only; the returned records are pending evidence, not skill claims.
    """
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit 必须为 1 到 500")
    source = Path(db_path)
    if not source.is_file():
        return [], "source_missing", []

    records: list[dict] = []
    catalog: list[dict] = []
    with readonly_sqlite(source, timeout=10, query_only=True) as db:
        if db.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RuntimeError("ScholarRSI SQLite query_only could not be enabled")
        if not _table_exists(db, "projects"):
            return [], "projects_table_missing", []
        columns = {row["name"] for row in db.execute('PRAGMA table_info("projects")').fetchall()}
        id_col = next((name for name in ("project_id", "id", "uuid") if name in columns), None)
        name_col = next((name for name in ("name", "project_name", "title") if name in columns), None)
        if not id_col or not name_col:
            return [], "schema_incompatible", []

        optional = {
            "status": next((x for x in ("status", "state") if x in columns), None),
            "created_at": next((x for x in ("created_at", "created_on") if x in columns), None),
            "updated_at": next((x for x in ("updated_at", "updated_on") if x in columns), None),
        }
        selected = [id_col, name_col] + [x for x in optional.values() if x]
        select_sql = ", ".join(_quote_identifier(x) for x in selected)
        rows = db.execute(
            f"SELECT {select_sql} FROM \"projects\" "
            f"ORDER BY {_quote_identifier(name_col)}, {_quote_identifier(id_col)} LIMIT ?",
            (limit,),
        ).fetchall()
        for row in rows:
            external_id = str(row[id_col] or "").strip()
            project_name = _clip(row[name_col], 180)
            if not external_id or not project_name:
                continue
            local_id = scholar_project_local_id(external_id)
            metadata = {
                "external_project_id": external_id,
                "project_id": local_id,
                "project_name": project_name,
                "status": _clip(row[optional["status"]], 80) if optional["status"] else "",
                "created_at": _clip(row[optional["created_at"]], 80) if optional["created_at"] else "",
                "updated_at": _clip(row[optional["updated_at"]], 80) if optional["updated_at"] else "",
                "parent_project_id": parent_project_id,
            }
            fingerprint = _sha(metadata)
            catalog.append({**metadata, "source_fingerprint": fingerprint})
            summary_parts = ["只读取 ScholarRSI projects 表的项目元数据；未读取论文正文、私人批注、文献内容、提示词或模型输出。"]
            if metadata["status"]:
                summary_parts.append("状态：" + metadata["status"] + "。")
            if metadata["created_at"]:
                summary_parts.append("创建时间：" + metadata["created_at"] + "。")
            if metadata["updated_at"]:
                summary_parts.append("更新时间：" + metadata["updated_at"] + "。")
            records.append({
                "source_key": "scholar_rsi_project:" + hashlib.sha256(external_id.encode("utf-8")).hexdigest()[:32],
                "source_type": "practice_project_metadata",
                "source_system": "ScholarRSI-Agent",
                "source_project_id": parent_project_id,
                "related_project_id": local_id,
                "session_id": None,
                "source_ref": "projects:" + external_id,
                "reporter": "system",
                "verification_status": "project_metadata_only",
                "title": _clip("ScholarRSI 项目：" + project_name, 180),
                "summary": _clip(" ".join(summary_parts), 1800),
                "source_fingerprint": fingerprint,
                "source_timestamp": metadata["updated_at"] or metadata["created_at"] or None,
            })
    return records, "ok", catalog


def _resolve_scholar_project_db(root: Path) -> tuple[Path | None, str, str]:
    """Resolve the one registered ScholarRSI read-only source; never scan directories."""
    try:
        from app.superagent.registry import load_projects, resolve_project_path
        registry_path = root / "config" / "superagent_projects.json"
        projects = load_projects(registry_path)
        item = next((x for x in projects if x.get("integration") == "scholar_rsi_readonly"), None)
        if item is None:
            return None, "not_registered", "scholar_rsi"
        project_root, _, issue = resolve_project_path(item, root=root)
        if issue or project_root is None:
            return None, "project_unavailable", str(item.get("id", "scholar_rsi"))
        return project_root / "data" / "core" / "scholar_rsi.sqlite3", "resolved", str(item["id"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, "registry_error", "scholar_rsi"


class EvidenceBridgeStore(BridgeStore):
    """Separate local ledger; source databases remain untouched."""

    def __init__(self, db_path: str | Path, *, create: bool = True):
        super().__init__(db_path, create=create)

    def _ensure_schema(self):
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS evidence_cards_v1 (
                    evidence_id TEXT PRIMARY KEY,
                    source_key TEXT NOT NULL UNIQUE,
                    source_type TEXT NOT NULL,
                    source_system TEXT NOT NULL,
                    source_project_id TEXT,
                    related_project_id TEXT,
                    session_id TEXT,
                    source_ref TEXT NOT NULL,
                    reporter TEXT NOT NULL,
                    actor_attribution TEXT NOT NULL DEFAULT 'unknown',
                    attribution_basis TEXT NOT NULL DEFAULT 'source_default',
                    verification_status TEXT NOT NULL,
                    review_status TEXT NOT NULL DEFAULT 'pending',
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    source_fingerprint TEXT NOT NULL,
                    source_timestamp TEXT,
                    user_note TEXT NOT NULL DEFAULT '',
                    first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS evidence_cards_session_v1
                ON evidence_cards_v1(session_id, review_status, created_at);
                CREATE INDEX IF NOT EXISTS evidence_cards_project_v1
                ON evidence_cards_v1(related_project_id, review_status, created_at);
                CREATE TABLE IF NOT EXISTS evidence_card_versions_v1 (
                    version_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    evidence_id TEXT NOT NULL,
                    source_fingerprint TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    source_timestamp TEXT,
                    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(evidence_id, source_fingerprint),
                    FOREIGN KEY(evidence_id) REFERENCES evidence_cards_v1(evidence_id)
                );
                CREATE TABLE IF NOT EXISTS evidence_review_events_v1 (
                    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    evidence_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    previous_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    previous_actor TEXT NOT NULL,
                    new_actor TEXT NOT NULL,
                    previous_project_id TEXT,
                    new_project_id TEXT,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(evidence_id) REFERENCES evidence_cards_v1(evidence_id)
                );
                CREATE TABLE IF NOT EXISTS evidence_sync_runs_v1 (
                    run_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    source_results_json TEXT NOT NULL,
                    seen INTEGER NOT NULL,
                    inserted INTEGER NOT NULL,
                    updated INTEGER NOT NULL,
                    unchanged INTEGER NOT NULL,
                    errors_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS scholar_project_catalog_v1 (
                    project_id TEXT PRIMARY KEY,
                    external_project_id TEXT NOT NULL UNIQUE,
                    parent_project_id TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT '',
                    source_fingerprint TEXT NOT NULL,
                    available INTEGER NOT NULL DEFAULT 1,
                    last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def sync_scholar_project_catalog(self, items: list[dict]) -> None:
        """Refresh only the local metadata cache; the external DB stays read-only."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE scholar_project_catalog_v1 SET available=0")
            for item in items:
                db.execute(
                    "INSERT INTO scholar_project_catalog_v1 "
                    "(project_id,external_project_id,parent_project_id,project_name,status,source_fingerprint,available,last_seen_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP) "
                    "ON CONFLICT(project_id) DO UPDATE SET "
                    "external_project_id=excluded.external_project_id,parent_project_id=excluded.parent_project_id,"
                    "project_name=excluded.project_name,status=excluded.status,"
                    "source_fingerprint=excluded.source_fingerprint,available=1,"
                    "last_seen_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP",
                    (item["project_id"], item["external_project_id"], item["parent_project_id"],
                     item["project_name"], item.get("status", ""), item["source_fingerprint"]),
                )

    def deactivate_scholar_project_catalog(self) -> None:
        """Fail closed when the registered source is unavailable or its schema changes."""
        if not self.db_path.is_file():
            return
        with closing(self._connect()) as db, db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scholar_project_catalog_v1'"
            ).fetchone()
            if exists is not None:
                db.execute("UPDATE scholar_project_catalog_v1 SET available=0")

    def list_scholar_project_options(self) -> list[dict]:
        if not self.db_path.is_file():
            return []
        with closing(self._connect()) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scholar_project_catalog_v1'"
            ).fetchone()
            if exists is None:
                return []
            rows = db.execute(
                "SELECT project_id,project_name,parent_project_id FROM scholar_project_catalog_v1 "
                "WHERE available=1 ORDER BY project_name,project_id"
            ).fetchall()
        return [
            {"id": row["project_id"], "name": row["project_name"], "role": "practice",
             "project_type": "research_subproject", "integration": "scholar_rsi_readonly",
             "parent_project_id": row["parent_project_id"]}
            for row in rows
        ]

    @staticmethod
    def _evidence_id(source_key: str) -> str:
        return "ev_" + hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:24]

    def upsert_source_record(self, record: dict) -> str:
        required = (
            "source_key", "source_type", "source_system", "source_ref",
            "reporter", "verification_status", "title", "summary", "source_fingerprint",
        )
        if not isinstance(record, dict) or any(not record.get(key) for key in required):
            raise ValueError("证据来源记录缺少必需字段")
        if record["source_type"] not in SOURCE_TYPES:
            raise ValueError("未知证据来源类型")
        if not re.fullmatch(r"[0-9a-f]{64}", str(record["source_fingerprint"])):
            raise ValueError("来源指纹必须是 SHA-256")
        evidence_id = self._evidence_id(record["source_key"])
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT * FROM evidence_cards_v1 WHERE source_key=?",
                (record["source_key"],),
            ).fetchone()
            if old is None:
                db.execute(
                    "INSERT INTO evidence_cards_v1 (evidence_id,source_key,source_type,source_system,"
                    "source_project_id,related_project_id,session_id,source_ref,reporter,"
                    "verification_status,title,summary,source_fingerprint,source_timestamp) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (evidence_id, record["source_key"], record["source_type"], record["source_system"],
                     record.get("source_project_id"), record.get("related_project_id"),
                     record.get("session_id"), record["source_ref"], record["reporter"],
                     record["verification_status"], _clip(record["title"], 180),
                     _clip(record["summary"], 1800), record["source_fingerprint"],
                     record.get("source_timestamp")),
                )
                db.execute(
                    "INSERT INTO evidence_card_versions_v1 "
                    "(evidence_id,source_fingerprint,title,summary,source_timestamp) VALUES (?,?,?,?,?)",
                    (evidence_id, record["source_fingerprint"], _clip(record["title"], 180),
                     _clip(record["summary"], 1800), record.get("source_timestamp")),
                )
                return "inserted"
            if old["source_fingerprint"] == record["source_fingerprint"]:
                db.execute(
                    "UPDATE evidence_cards_v1 SET last_seen_at=CURRENT_TIMESTAMP,"
                    "source_timestamp=COALESCE(?,source_timestamp) WHERE evidence_id=?",
                    (record.get("source_timestamp"), evidence_id),
                )
                return "unchanged"
            db.execute(
                "INSERT OR IGNORE INTO evidence_card_versions_v1 "
                "(evidence_id,source_fingerprint,title,summary,source_timestamp) VALUES (?,?,?,?,?)",
                (evidence_id, record["source_fingerprint"], _clip(record["title"], 180),
                 _clip(record["summary"], 1800), record.get("source_timestamp")),
            )
            # Any source change invalidates the prior human review and attribution.
            db.execute(
                "UPDATE evidence_cards_v1 SET source_type=?,source_system=?,source_project_id=?,"
                "related_project_id=?,session_id=?,source_ref=?,reporter=?,actor_attribution='unknown',"
                "attribution_basis='source_default',verification_status=?,review_status='pending',"
                "title=?,summary=?,source_fingerprint=?,source_timestamp=?,user_note='',"
                "last_seen_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE evidence_id=?",
                (record["source_type"], record["source_system"], record.get("source_project_id"),
                 record.get("related_project_id"), record.get("session_id"), record["source_ref"],
                 record["reporter"], record["verification_status"], _clip(record["title"], 180),
                 _clip(record["summary"], 1800), record["source_fingerprint"],
                 record.get("source_timestamp"), evidence_id),
            )
            db.execute(
                "INSERT INTO evidence_review_events_v1 "
                "(evidence_id,action,previous_status,new_status,previous_actor,new_actor,"
                "previous_project_id,new_project_id,note) VALUES (?,?,?,?,?,?,?,?,?)",
                (evidence_id, "source_changed", old["review_status"], "pending",
                 old["actor_attribution"], "unknown", old["related_project_id"],
                 record.get("related_project_id"), "来源指纹变化，旧审核与归属确认自动失效。"),
            )
            return "updated"

    def record_sync(self, session_id: str, source_results: dict, counts: dict, errors: list[str]) -> str:
        run_id = uuid.uuid4().hex
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO evidence_sync_runs_v1 "
                "(run_id,session_id,source_results_json,seen,inserted,updated,unchanged,errors_json) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (run_id, session_id, _json(source_results), counts["seen"], counts["inserted"],
                 counts["updated"], counts["unchanged"], _json(errors)),
            )
        return run_id

    def status(self) -> dict:
        if not self.db_path.is_file():
            return {"database_exists": False, "total": 0, "pending": 0, "accepted": 0,
                    "rejected": 0, "last_sync": None}
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT review_status,COUNT(*) AS n FROM evidence_cards_v1 GROUP BY review_status"
            ).fetchall()
            counts = {row["review_status"]: row["n"] for row in rows}
            last = db.execute(
                "SELECT created_at,seen,inserted,updated,unchanged,errors_json "
                "FROM evidence_sync_runs_v1 ORDER BY created_at DESC,rowid DESC LIMIT 1"
            ).fetchone()
        return {
            "database_exists": True,
            "total": sum(counts.values()),
            "pending": counts.get("pending", 0),
            "accepted": counts.get("accepted", 0),
            "rejected": counts.get("rejected", 0),
            "last_sync": dict(last) if last else None,
        }

    def list_cards(self, session_id: str | None = None, limit: int = 200) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit 必须为 1 到 500")
        if not self.db_path.is_file():
            return []
        with closing(self._connect()) as db:
            if session_id:
                rows = db.execute(
                    "SELECT * FROM evidence_cards_v1 WHERE session_id=? OR source_type='project_event' "
                    "ORDER BY CASE review_status WHEN 'pending' THEN 0 WHEN 'accepted' THEN 1 ELSE 2 END,"
                    "COALESCE(source_timestamp,created_at) DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM evidence_cards_v1 ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
        result = [dict(row) for row in rows]
        with closing(self._connect()) as db:
            for item in result:
                item["versions"] = [dict(x) for x in db.execute(
                    "SELECT source_fingerprint,captured_at FROM evidence_card_versions_v1 "
                    "WHERE evidence_id=? ORDER BY version_id", (item["evidence_id"],)
                ).fetchall()]
                item["review_history"] = [dict(x) for x in db.execute(
                    "SELECT action,previous_status,new_status,previous_actor,new_actor,note,created_at "
                    "FROM evidence_review_events_v1 WHERE evidence_id=? ORDER BY review_id",
                    (item["evidence_id"],)
                ).fetchall()]
        return result

    def get_card(self, evidence_id: str) -> dict | None:
        if not isinstance(evidence_id, str) or not re.fullmatch(r"ev_[0-9a-f]{24}", evidence_id):
            raise ValueError("无效证据 ID")
        if not self.db_path.is_file():
            return None
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM evidence_cards_v1 WHERE evidence_id=?", (evidence_id,)).fetchone()
            if row is None:
                return None
            item = dict(row)
            item["versions"] = [dict(x) for x in db.execute(
                "SELECT source_fingerprint,title,source_timestamp,captured_at FROM evidence_card_versions_v1 "
                "WHERE evidence_id=? ORDER BY version_id", (evidence_id,)
            ).fetchall()]
            item["review_history"] = [dict(x) for x in db.execute(
                "SELECT action,previous_status,new_status,previous_actor,new_actor,note,created_at "
                "FROM evidence_review_events_v1 WHERE evidence_id=? ORDER BY review_id", (evidence_id,)
            ).fetchall()]
            return item

    def review(self, evidence_id: str, *, action: str, expected_fingerprint: str,
               actor: str = "unknown", related_project_id: str | None = None,
               note: str = "") -> dict:
        if action not in {"accept", "reject", "reopen"}:
            raise ValueError("审核动作仅允许 accept/reject/reopen")
        if actor not in ACTORS:
            raise ValueError("行为归属仅允许 user/team/agent/unknown")
        if related_project_id is not None and (
            not isinstance(related_project_id, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", related_project_id)
        ):
            raise ValueError("项目 ID 格式无效")
        if not isinstance(note, str) or len(note) > 1000:
            raise ValueError("审核备注最多 1000 字符")
        if not self.db_path.is_file():
            raise FileNotFoundError("证据库不存在，请先同步来源")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM evidence_cards_v1 WHERE evidence_id=?", (evidence_id,)
            ).fetchone()
            if row is None:
                raise ValueError("证据卡不存在")
            if row["source_fingerprint"] != expected_fingerprint:
                raise RuntimeError("证据来源已变化，请刷新后重新审核")
            if action == "accept" and row["source_type"] == "practice_project_metadata":
                if actor not in {"user", "team"}:
                    raise ValueError("ScholarRSI 项目元数据只能由本人或团队确认参与归属")
                if len(note.strip()) < 20:
                    raise ValueError("请补充至少 20 字，说明本人/团队在该项目中的实际工作；元数据本身不是能力证据")
                if related_project_id != row["related_project_id"]:
                    raise ValueError("ScholarRSI 项目元数据只能关联其来源项目")
            old_status, old_actor, old_project = (
                row["review_status"], row["actor_attribution"], row["related_project_id"]
            )
            if action == "accept":
                new_status = "accepted"
                new_actor = actor
                new_project = related_project_id
                basis = "user_confirmed" if actor != "unknown" else "user_confirmed_unknown"
            elif action == "reject":
                new_status, new_actor, new_project, basis = "rejected", old_actor, old_project, "user_rejected"
            else:
                if row["source_type"] == "project_event":
                    default_project = row["source_project_id"]
                elif row["source_type"] == "practice_project_metadata":
                    default_project = row["related_project_id"]
                else:
                    default_project = None
                new_status, new_actor, new_project, basis = "pending", "unknown", default_project, "source_default"
            db.execute(
                "UPDATE evidence_cards_v1 SET review_status=?,actor_attribution=?,attribution_basis=?,"
                "related_project_id=?,user_note=?,updated_at=CURRENT_TIMESTAMP WHERE evidence_id=?",
                (new_status, new_actor, basis, new_project, note.strip(), evidence_id),
            )
            db.execute(
                "INSERT INTO evidence_review_events_v1 "
                "(evidence_id,action,previous_status,new_status,previous_actor,new_actor,"
                "previous_project_id,new_project_id,note) VALUES (?,?,?,?,?,?,?,?,?)",
                (evidence_id, action, old_status, new_status, old_actor, new_actor,
                 old_project, new_project, note.strip()),
            )
        return self.get_card(evidence_id) or {}


def sync_evidence(root: str | Path, session_id: str, *, store_path: str | Path | None = None) -> dict:
    """Read source databases and update the dedicated evidence ledger."""
    root = Path(root).resolve()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id or ""):
        raise ValueError("无效会话 ID")
    user_db = root / "data" / "user_memory.db"
    engine_db = root / "data" / "superagent_engine.db"
    target_db = Path(store_path) if store_path else root / "data" / "superagent_evidence.db"
    extractors = {
        "practice_ab": lambda: extract_practice_records(user_db, session_id),
        "experience_record": lambda: extract_experience_records(user_db, session_id),
        "project_event": lambda: extract_project_event_records(engine_db),
    }
    store = EvidenceBridgeStore(target_db, create=True)
    counts = {"seen": 0, "inserted": 0, "updated": 0, "unchanged": 0}
    source_results: dict[str, str] = {}
    errors: list[str] = []
    for source_type, extractor in extractors.items():
        try:
            records, status = extractor()
            source_results[source_type] = status
            for record in records:
                counts["seen"] += 1
                outcome = store.upsert_source_record(record)
                counts[outcome] += 1
        except Exception as exc:
            source_results[source_type] = "error"
            errors.append(f"{source_type}: {type(exc).__name__}: {_clip(exc, 300)}")

    # ScholarRSI integration is explicit-sync only and reads only projects metadata.
    scholar_db, resolve_status, scholar_project_id = _resolve_scholar_project_db(root)
    if scholar_db is None:
        source_results["scholar_project_metadata"] = resolve_status
        store.deactivate_scholar_project_catalog()
    else:
        try:
            scholar_records, scholar_status, catalog = extract_scholar_project_records(
                scholar_db, parent_project_id=scholar_project_id
            )
            source_results["scholar_project_metadata"] = scholar_status
            if scholar_status == "ok":
                store.sync_scholar_project_catalog(catalog)
                for record in scholar_records:
                    counts["seen"] += 1
                    outcome = store.upsert_source_record(record)
                    counts[outcome] += 1
            else:
                store.deactivate_scholar_project_catalog()
        except Exception as exc:
            store.deactivate_scholar_project_catalog()
            source_results["scholar_project_metadata"] = "error"
            errors.append(f"scholar_project_metadata: {type(exc).__name__}: {_clip(exc, 300)}")

    store.record_sync(session_id, source_results, counts, errors)
    return {
        "status": "completed" if not errors else "completed_with_errors",
        "session_id": session_id,
        "counts": counts,
        "sources": source_results,
        "errors": errors,
        "database": str(target_db),
        "policy": "来源数据库只读；证据卡默认为 pending；不推断个人优势或行为归属。",
    }


def _project_names(root: Path) -> dict[str, str]:
    path = root / "config" / "superagent_projects.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return {str(x.get("id")): str(x.get("name", x.get("id")))
                for x in payload.get("projects", []) if isinstance(x, dict)}
    except (OSError, ValueError, TypeError):
        return {}


def mentor_context_from_db(db_path: str | Path, session_id: str, question: str,
                           *, root: str | Path | None = None, max_cards: int = 4) -> list[dict[str, str]]:
    """Return only accepted, relevant evidence. This read path never creates a DB."""
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
        return []
    if not isinstance(question, str) or not question.strip() or not 1 <= max_cards <= 6:
        return []
    if not Path(db_path).is_file():
        return []
    query = question.casefold()
    decision_context = any(word.casefold() in query for word in DECISION_WORDS)
    names = _project_names(Path(root).resolve()) if root else {}
    project_mentions = {
        project_id for project_id, name in names.items()
        if project_id.casefold() in query or name.casefold() in query
    }
    with _readonly_db(db_path) as db:
        if db is None or not _table_exists(db, "evidence_cards_v1"):
            return []
        rows = db.execute(
            "SELECT * FROM evidence_cards_v1 WHERE review_status='accepted' "
            "AND source_type IN ('experience_record','project_event') "
            "ORDER BY updated_at DESC,created_at DESC LIMIT 100"
        ).fetchall()
    selected = []
    for row in rows:
        if row["source_type"] == "experience_record":
            if row["session_id"] != session_id or not decision_context:
                continue
            if project_mentions and row["related_project_id"] and row["related_project_id"] not in project_mentions:
                continue
        elif row["source_type"] == "project_event":
            project_id = row["related_project_id"] or row["source_project_id"]
            if not project_id or project_id not in project_mentions:
                continue
        selected.append(dict(row))
        if len(selected) >= max_cards:
            break
    result = []
    actor_labels = {"user": "用户本人（用户确认归属，非独立核验）", "team": "团队（用户确认归属，非独立核验）",
                    "agent": "Agent/自动化（用户确认归属）", "unknown": "未知（未归属到具体行为主体）"}
    for item in selected:
        if item["verification_status"] == "project_state_observed":
            limit = "项目状态事件不证明具体代码作者、个人贡献量或成果质量。"
        else:
            limit = "这是用户访谈自述，未经独立核验；不能据此认定固定能力、天赋或优势。"
        text = (
            f"【已审核的来源证据｜{item['source_key']}】"
            f"标题：{item['title']}。行为归属：{actor_labels.get(item['actor_attribution'], '未知')}。"
            f"来源：{item['source_system']} / {item['source_ref']}。"
            f"内容：{item['summary']}。限制：{limit}"
            + (f"用户补充说明：{item['user_note']}。" if item.get("user_note") else "")
            + "该证据只提供可追溯的经历/项目上下文，不是个人能力结论，也不能替用户作最终决定。"
        )
        result.append({"category": "experience_evidence", "text": _clip(text, 1500)})
    return result


class EvidenceBridgeService:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / "superagent_evidence.db"

    def status(self) -> dict:
        if not self.db_path.is_file():
            return EvidenceBridgeStore(self.db_path, create=False).status()
        return EvidenceBridgeStore(self.db_path, create=False).status()

    def project_options(self) -> list[dict]:
        from app.superagent.registry import load_projects
        static = load_projects(self.root / "config" / "superagent_projects.json")
        options = [
            {"id": str(item["id"]), "name": str(item["name"]), "role": str(item["role"])}
            for item in static
        ]
        dynamic = EvidenceBridgeStore(self.db_path, create=False).list_scholar_project_options()
        known = {item["id"] for item in options}
        options.extend(item for item in dynamic if item["id"] not in known)
        return options

    def sync(self, session_id: str) -> dict:
        return sync_evidence(self.root, session_id, store_path=self.db_path)

    def list(self, session_id: str | None = None, limit: int = 200) -> list[dict]:
        return EvidenceBridgeStore(self.db_path, create=False).list_cards(session_id, limit)

    def detail(self, evidence_id: str) -> dict | None:
        return EvidenceBridgeStore(self.db_path, create=False).get_card(evidence_id)

    def review(self, evidence_id: str, *, action: str, expected_fingerprint: str,
               actor: str = "unknown", related_project_id: str | None = None,
               note: str = "") -> dict:
        return EvidenceBridgeStore(self.db_path, create=False).review(
            evidence_id, action=action, expected_fingerprint=expected_fingerprint,
            actor=actor, related_project_id=related_project_id, note=note,
        )
