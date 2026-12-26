"""P4: provenance-checked cross-project experience learning.

P4 reads only accepted P3 evidence cards. It proposes transparent, rule-based
shared-practice signals, then requires a human to author and approve a
transfer hypothesis. It never treats similarity or a project event as proof
of an individual's ability.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from app.core.sqlite_utils import BridgeStore, optional_source_db as _readonly
from app.core.value_codec import canonical_json as _json, sha256_text as _sha_text, clip_text_1800 as _clip, sha256_file_if_exists as _file_sha


CONCEPTS: dict[str, dict[str, Any]] = {
    "problem_decomposition": {
        "label": "问题拆解与边界定义",
        "keywords": ("拆解", "分解", "拆分", "需求分析", "边界定义", "模块划分", "任务分解", "问题定义"),
    },
    "diagnosis_validation": {
        "label": "问题定位与验证",
        "keywords": ("定位", "排查", "根因", "复现", "核查", "验证", "检查", "诊断"),
    },
    "iterative_recovery": {
        "label": "迭代修复与恢复",
        "keywords": ("迭代", "修复", "回归测试", "回滚", "恢复", "异常处理", "重试", "故障处理"),
    },
    "evaluation_comparison": {
        "label": "对照评估与证据判断",
        "keywords": ("对照实验", "比较", "评估", "指标", "消融", "盲评", "基线", "评分"),
    },
    "workflow_integration": {
        "label": "工作流整合与调度",
        "keywords": ("工作流", "流程", "接入", "集成", "节点", "调度", "自动化", "流水线"),
    },
    "knowledge_synthesis": {
        "label": "知识检索与综合",
        "keywords": ("文献", "论文", "批注", "提炼", "检索", "知识库", "rag", "总结"),
    },
    "resource_optimization": {
        "label": "性能与资源优化",
        "keywords": ("性能", "显存", "吞吐", "延迟", "通信", "算力", "资源优化", "加速"),
    },
    "evidence_traceability": {
        "label": "证据溯源与审计",
        "keywords": ("溯源", "引用", "指纹", "来源定位", "审计", "原文核对", "版本追踪", "日志追踪"),
    },
    "human_machine_collaboration": {
        "label": "人机协作与权限控制",
        "keywords": ("人工复核", "人工确认", "审核", "审批", "协作", "授权", "权限控制", "人工介入"),
    },
}

DECISION_WORDS = (
    "经验", "迁移", "复用", "跨项目", "策略", "方法", "怎么做", "下一步",
    "选择", "决策", "方向", "计划", "实践", "项目", "改进", "问题",
    "experience", "transfer", "reuse", "strategy", "decision", "practice",
)
ACTOR_SCOPES = {"user", "team"}
SOURCE_TYPES = {"practice_ab", "experience_record", "practice_project_metadata"}


def _load_projects(root: Path) -> dict[str, dict[str, str]]:
    path = root / "config" / "superagent_projects.json"
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    projects: dict[str, dict[str, str]] = {}
    for item in payload.get("projects", []):
        if not isinstance(item, dict):
            continue
        project_id = str(item.get("id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
            continue
        if item.get("role") != "practice":
            continue
        projects[project_id] = {
            "id": project_id,
            "name": str(item.get("name") or project_id),
            "origin": "registry",
        }

    # Dynamic ScholarRSI research subprojects are sourced only from the local
    # P3 metadata cache. No external database is opened by P4.
    evidence_db = root / "data" / "superagent_evidence.db"
    with _readonly(evidence_db) as db:
        if db is not None:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scholar_project_catalog_v1'"
            ).fetchone()
            if exists is not None:
                rows = db.execute(
                    "SELECT project_id,project_name FROM scholar_project_catalog_v1 WHERE available=1"
                ).fetchall()
                for row in rows:
                    project_id = str(row["project_id"])
                    if re.fullmatch(r"[a-z0-9_-]{1,80}", project_id):
                        projects[project_id] = {
                            "id": project_id,
                            "name": str(row["project_name"] or project_id),
                            "origin": "scholar_rsi_project",
                        }
    return projects


def _concept_hits(text: str) -> dict[str, list[str]]:
    folded = text.casefold()
    hits: dict[str, list[str]] = {}
    for key, item in CONCEPTS.items():
        matched = [word for word in item["keywords"] if word.casefold() in folded]
        if matched:
            hits[key] = matched
    return hits


_CARD_SELECT = (
    "SELECT evidence_id,source_type,source_system,source_project_id,related_project_id,"
    "session_id,source_ref,reporter,actor_attribution,verification_status,review_status,"
    "title,summary,source_fingerprint,source_timestamp,user_note FROM evidence_cards_v1"
)


def _prepare_card(item: dict, projects: dict) -> str | None:
    """Apply the same eligibility checks on scan, review and mentor reads."""
    if item["review_status"] != "accepted":
        return "excluded_pending_or_rejected"
    if item["actor_attribution"] not in ACTOR_SCOPES:
        return "excluded_actor"
    if item["source_type"] not in SOURCE_TYPES:
        return "excluded_source_type"
    if item["source_type"] == "practice_project_metadata" and len(str(item.get("user_note") or "").strip()) < 20:
        return "excluded_metadata_without_user_note"
    project_id = item.get("related_project_id")
    if not project_id:
        return "excluded_unlinked_project"
    if project_id not in projects:
        return "excluded_unregistered_project"
    if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("source_fingerprint", ""))):
        return "excluded_invalid_fingerprint"
    item["project_id"] = project_id
    item["project_name"] = projects[project_id]["name"]
    return None


def _decode_suggestion(row: sqlite3.Row) -> dict:
    item = dict(row)
    for key in ("evidence_ids", "evidence_snapshot", "project_ids"):
        item[key] = json.loads(item.pop(key + "_json"))
    return item


def _matches_suggestion(card: dict | None, old: dict) -> bool:
    return bool(card is not None
                and card["source_fingerprint"] == old.get("fingerprint")
                and card["project_id"] == old.get("project_id")
                and card["actor_attribution"] == old.get("actor_scope")
                and _sha_text(str(card.get("user_note") or "")) == old.get("user_note_fingerprint", _sha_text("")))


def _read_cards(evidence_db: Path, projects: dict[str, dict[str, str]], *, limit: int = 500) -> tuple[list[dict], dict]:
    counts = {
        "scanned": 0, "eligible": 0, "excluded_pending_or_rejected": 0,
        "excluded_actor": 0, "excluded_source_type": 0,
        "excluded_unlinked_project": 0, "excluded_unregistered_project": 0,
        "excluded_invalid_fingerprint": 0, "excluded_metadata_without_user_note": 0,
        "truncated": 0,
    }
    cards: list[dict] = []
    with _readonly(evidence_db) as db:
        if db is None:
            return [], counts
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_cards_v1'"
        ).fetchone()
        if exists is None:
            return [], counts
        rows = db.execute(_CARD_SELECT + " ORDER BY updated_at DESC LIMIT 2000").fetchall()
        counts["scanned"] = len(rows)
        if len(rows) > limit:
            counts["truncated"] = len(rows) - limit
            rows = rows[:limit]
        for row in rows:
            item = dict(row)
            reason = _prepare_card(item, projects)
            if reason:
                counts[reason] += 1
                continue
            # For metadata-only ScholarRSI cards, concept signals must come
            # from the user's attestation, never from a project title/status.
            concept_text = (item.get("user_note", "")
                            if item["source_type"] == "practice_project_metadata"
                            else "\n".join((item.get("title", ""), item.get("summary", ""), item.get("user_note", ""))))
            item["concept_hits"] = _concept_hits(concept_text)
            counts["eligible"] += 1
            cards.append(item)
    return cards, counts


def _make_suggestions(cards: list[dict], run_id: str) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for card in cards:
        for concept_key in card["concept_hits"]:
            groups.setdefault((card["actor_attribution"], concept_key), []).append(card)
    suggestions = []
    for (actor_scope, concept_key), items in groups.items():
        projects = sorted({item["project_id"] for item in items})
        if len(projects) < 2:
            continue
        unique = {item["evidence_id"]: item for item in items}
        items = sorted(unique.values(), key=lambda x: (x["project_id"], x["source_timestamp"] or "", x["evidence_id"]))
        evidence_ids = [item["evidence_id"] for item in items]
        snapshot = {
            item["evidence_id"]: {
                "fingerprint": item["source_fingerprint"],
                "project_id": item["project_id"],
                "actor_scope": item["actor_attribution"],
                "user_note_fingerprint": _sha_text(str(item.get("user_note") or "")),
            }
            for item in items
        }
        raw_id = _sha_text(run_id + "|" + actor_scope + "|" + concept_key + "|" + "|".join(evidence_ids))[:24]
        suggestions.append({
            "suggestion_id": "sug_" + raw_id,
            "run_id": run_id,
            "actor_scope": actor_scope,
            "concept_key": concept_key,
            "concept_label": CONCEPTS[concept_key]["label"],
            "evidence_ids": evidence_ids,
            "evidence_snapshot": snapshot,
            "project_ids": projects,
            "project_names": sorted({item["project_name"] for item in items}),
            "evidence_count": len(items),
            "project_count": len(projects),
            "matched_keywords": sorted({word for item in items for word in item["concept_hits"][concept_key]}),
        })
    suggestions.sort(key=lambda x: (-x["project_count"], -x["evidence_count"], x["concept_label"], x["actor_scope"]))
    return suggestions[:100]


class CrossProjectLearningStore(BridgeStore):
    """P4's own ledger; the P3 evidence database is always a read-only source."""

    def _ensure_schema(self):
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS experience_learning_runs_v1 (
                    run_id TEXT PRIMARY KEY,
                    evidence_db_sha256 TEXT,
                    cards_scanned INTEGER NOT NULL,
                    cards_eligible INTEGER NOT NULL,
                    suggestions_found INTEGER NOT NULL,
                    counts_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS cross_project_suggestions_v1 (
                    suggestion_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    actor_scope TEXT NOT NULL,
                    concept_key TEXT NOT NULL,
                    concept_label TEXT NOT NULL,
                    evidence_ids_json TEXT NOT NULL,
                    evidence_snapshot_json TEXT NOT NULL,
                    project_ids_json TEXT NOT NULL,
                    evidence_count INTEGER NOT NULL,
                    project_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(run_id, actor_scope, concept_key)
                );
                CREATE INDEX IF NOT EXISTS cross_project_suggestions_run_v1
                    ON cross_project_suggestions_v1(run_id, concept_key);
                CREATE TABLE IF NOT EXISTS cross_project_patterns_v1 (
                    pattern_id TEXT PRIMARY KEY,
                    suggestion_id TEXT NOT NULL,
                    actor_scope TEXT NOT NULL,
                    concept_key TEXT NOT NULL,
                    concept_label TEXT NOT NULL,
                    name TEXT NOT NULL,
                    mechanism TEXT NOT NULL,
                    conditions TEXT NOT NULL,
                    boundaries TEXT NOT NULL,
                    transfer_hypothesis TEXT NOT NULL,
                    next_test TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft',
                    review_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS cross_project_patterns_status_v1
                    ON cross_project_patterns_v1(status, actor_scope, updated_at);
                CREATE TABLE IF NOT EXISTS cross_project_pattern_evidence_v1 (
                    pattern_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    evidence_fingerprint TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    actor_scope TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    title_snapshot TEXT NOT NULL,
                    summary_snapshot TEXT NOT NULL,
                    user_note_fingerprint TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(pattern_id, evidence_id),
                    FOREIGN KEY(pattern_id) REFERENCES cross_project_patterns_v1(pattern_id)
                );
                CREATE TABLE IF NOT EXISTS cross_project_pattern_events_v1 (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    previous_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(pattern_id) REFERENCES cross_project_patterns_v1(pattern_id)
                );
            """)
            columns = {row["name"] for row in db.execute(
                "PRAGMA table_info(cross_project_pattern_evidence_v1)"
            ).fetchall()}
            if "user_note_fingerprint" not in columns:
                db.execute(
                    "ALTER TABLE cross_project_pattern_evidence_v1 "
                    "ADD COLUMN user_note_fingerprint TEXT NOT NULL DEFAULT ''"
                )

    def record_scan(self, run_id: str, evidence_sha: str | None, counts: dict, suggestions: list[dict]):
        self._ensure_schema()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO experience_learning_runs_v1 "
                "(run_id,evidence_db_sha256,cards_scanned,cards_eligible,suggestions_found,counts_json) "
                "VALUES (?,?,?,?,?,?)",
                (run_id, evidence_sha, counts["scanned"], counts["eligible"], len(suggestions), _json(counts)),
            )
            for item in suggestions:
                db.execute(
                    "INSERT INTO cross_project_suggestions_v1 "
                    "(suggestion_id,run_id,actor_scope,concept_key,concept_label,evidence_ids_json,"
                    "evidence_snapshot_json,project_ids_json,evidence_count,project_count) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (item["suggestion_id"], run_id, item["actor_scope"], item["concept_key"],
                     item["concept_label"], _json(item["evidence_ids"]), _json(item["evidence_snapshot"]),
                     _json(item["project_ids"]), item["evidence_count"], item["project_count"]),
                )

    def status(self, evidence_db: Path) -> dict:
        result = {
            "database_exists": self.db_path.is_file(),
            "evidence_database_exists": evidence_db.is_file(),
            "runs": 0, "suggestions": 0, "draft_patterns": 0,
            "accepted_patterns": 0, "rejected_patterns": 0,
        }
        if not self.db_path.is_file():
            return result
        with closing(self._connect()) as db:
            runs = db.execute("SELECT COUNT(*) FROM experience_learning_runs_v1").fetchone()[0]
            suggestions = db.execute("SELECT COUNT(*) FROM cross_project_suggestions_v1").fetchone()[0]
            rows = db.execute("SELECT status,COUNT(*) n FROM cross_project_patterns_v1 GROUP BY status").fetchall()
        result["runs"] = runs
        result["suggestions"] = suggestions
        for row in rows:
            if row["status"] in ("draft", "accepted", "rejected", "stale"):
                result[{"draft": "draft_patterns", "accepted": "accepted_patterns", "rejected": "rejected_patterns", "stale": "stale_patterns"}[row["status"]]] = row["n"]
        result.setdefault("stale_patterns", 0)
        return result

    def latest_run_id(self) -> str | None:
        if not self.db_path.is_file():
            return None
        with closing(self._connect()) as db:
            row = db.execute("SELECT run_id FROM experience_learning_runs_v1 ORDER BY created_at DESC,rowid DESC LIMIT 1").fetchone()
        return row[0] if row else None

    def get_suggestion(self, suggestion_id: str) -> dict | None:
        if not self.db_path.is_file():
            return None
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM cross_project_suggestions_v1 WHERE suggestion_id=?", (suggestion_id,)).fetchone()
        if row is None:
            return None
        return _decode_suggestion(row)

    def list_suggestions(self, evidence_db: Path, projects: dict[str, dict[str, str]], run_id: str | None = None) -> list[dict]:
        if not self.db_path.is_file():
            return []
        run_id = run_id or self.latest_run_id()
        if not run_id:
            return []
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM cross_project_suggestions_v1 WHERE run_id=? ORDER BY project_count DESC,evidence_count DESC,concept_label", (run_id,)).fetchall()
        result = [_decode_suggestion(row) for row in rows]
        cards = _read_cards_by_ids(evidence_db, projects, [eid for item in result for eid in item["evidence_ids"]])
        for item in result:
            snapshot = item.pop("evidence_snapshot")
            current = [cards.get(eid) for eid in item["evidence_ids"]]
            valid = True
            evidence = []
            for eid, old in snapshot.items():
                card = cards.get(eid)
                if not _matches_suggestion(card, old):
                    valid = False
                if card:
                    evidence.append(_public_card(card))
            item["evidence"] = evidence
            item["project_names"] = [projects[x]["name"] for x in item["project_ids"] if x in projects]
            item["eligible"] = valid and len({x["project_id"] for x in current if x}) >= 2
            item["stale_reason"] = "来源已变化、审核已撤销或项目归属已变化" if not item["eligible"] else ""
        return result

    def create_pattern(self, suggestion_id: str, fields: dict, evidence_db: Path, projects: dict[str, dict[str, str]]) -> dict:
        suggestion = self.get_suggestion(suggestion_id)
        if suggestion is None:
            raise ValueError("候选组不存在，请重新扫描")
        cards = _read_cards_by_ids(evidence_db, projects, suggestion["evidence_ids"])
        snapshot = suggestion["evidence_snapshot"]
        current = []
        for evidence_id in suggestion["evidence_ids"]:
            card = cards.get(evidence_id)
            old = snapshot.get(evidence_id, {})
            if not _matches_suggestion(card, old):
                raise RuntimeError("候选证据或用户参与说明已变化，请重新扫描")
            current.append(card)
        if len({x["project_id"] for x in current}) < 2:
            raise ValueError("跨项目模式至少需要两个不同的实践项目")
        if len({x["actor_attribution"] for x in current}) != 1:
            raise ValueError("本人证据与团队证据不能混合形成同一个模式")
        required = {
            "name": (2, 100), "mechanism": (10, 1200), "conditions": (5, 600),
            "boundaries": (5, 600), "transfer_hypothesis": (10, 1200), "next_test": (5, 600),
        }
        clean = {}
        for key, (minimum, maximum) in required.items():
            value = fields.get(key)
            if not isinstance(value, str):
                raise ValueError(f"{key} 必须是文本")
            value = value.strip()
            if not minimum <= len(value) <= maximum:
                raise ValueError(f"{key} 长度必须为 {minimum} 到 {maximum} 个字符")
            clean[key] = value
        pattern_id = "pat_" + uuid.uuid4().hex[:24]
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO cross_project_patterns_v1 "
                "(pattern_id,suggestion_id,actor_scope,concept_key,concept_label,name,mechanism,conditions,"
                "boundaries,transfer_hypothesis,next_test,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,'draft')",
                (pattern_id, suggestion_id, suggestion["actor_scope"], suggestion["concept_key"],
                 suggestion["concept_label"], clean["name"], clean["mechanism"], clean["conditions"],
                 clean["boundaries"], clean["transfer_hypothesis"], clean["next_test"]),
            )
            for card in current:
                db.execute(
                    "INSERT INTO cross_project_pattern_evidence_v1 "
                    "(pattern_id,evidence_id,evidence_fingerprint,project_id,actor_scope,source_type,source_ref,title_snapshot,summary_snapshot,user_note_fingerprint) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (pattern_id, card["evidence_id"], card["source_fingerprint"], card["project_id"],
                     card["actor_attribution"], card["source_type"], card["source_ref"],
                     _clip(card["title"], 180), _clip(card["summary"], 1800),
                     _sha_text(str(card.get("user_note") or ""))),
                )
            db.execute(
                "INSERT INTO cross_project_pattern_events_v1 "
                "(pattern_id,action,previous_status,new_status,actor,note) VALUES (?,?,?,?,?,?)",
                (pattern_id, "created", "none", "draft", "user", "由用户根据跨项目证据候选组撰写；尚未确认可迁移性。"),
            )
        return self.get_pattern(pattern_id, evidence_db, projects) or {}

    def get_pattern(self, pattern_id: str, evidence_db: Path | None = None, projects: dict[str, dict[str, str]] | None = None) -> dict | None:
        if pattern_id is None:
            return None
        patterns = self._patterns(evidence_db, projects or {}, pattern_id=pattern_id)
        return patterns[0] if patterns else None

    def list_patterns(self, evidence_db: Path, projects: dict[str, dict[str, str]]) -> list[dict]:
        return self._patterns(evidence_db, projects or {})

    def _patterns(self, evidence_db, projects, *, pattern_id=None) -> list[dict]:
        if not self.db_path.is_file():
            return []
        with closing(self._connect()) as db:
            if pattern_id is None:
                rows = db.execute("SELECT * FROM cross_project_patterns_v1 ORDER BY updated_at DESC,rowid DESC")
            else:
                rows = db.execute("SELECT * FROM cross_project_patterns_v1 WHERE pattern_id=?", (pattern_id,))
            patterns = _with_evidence(db, rows, events=True)
        cards = _pattern_cards(patterns, evidence_db, projects) if evidence_db is not None else None
        for item in patterns:
            item["project_ids"] = sorted({x["project_id"] for x in item["evidence"]})
            item["project_names"] = [projects[x]["name"] for x in item["project_ids"] if x in projects]
            valid = cards is None or _pattern_evidence_valid(item, cards)
            item["evidence_valid"] = valid
            item["effective_status"] = "stale" if not valid and item["status"] in {"draft", "accepted"} else item["status"]
        return patterns

    def review_pattern(self, pattern_id: str, *, action: str, note: str, evidence_db: Path, projects: dict[str, dict[str, str]]) -> dict:
        if action not in {"accept", "reject", "reopen"}:
            raise ValueError("审核动作仅允许 accept/reject/reopen")
        if not isinstance(note, str) or len(note) > 1000:
            raise ValueError("审核备注最多 1000 字符")
        item = self.get_pattern(pattern_id, evidence_db, projects)
        if item is None:
            raise ValueError("跨项目模式不存在")
        old = item["status"]
        valid = item["evidence_valid"]
        if action in {"accept", "reopen"} and not valid:
            new = "stale"
            message = "来源证据已变化或失效；禁止确认，需重新扫描并创建新草案。"
        elif action == "accept":
            new = "accepted"
            message = note.strip()
        elif action == "reject":
            new = "rejected"
            message = note.strip()
        else:
            new = "draft"
            message = note.strip()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE cross_project_patterns_v1 SET status=?,review_note=?,updated_at=CURRENT_TIMESTAMP WHERE pattern_id=?",
                       (new, message, pattern_id))
            db.execute(
                "INSERT INTO cross_project_pattern_events_v1 "
                "(pattern_id,action,previous_status,new_status,actor,note) VALUES (?,?,?,?,?,?)",
                (pattern_id, action if new != "stale" else "blocked_stale_evidence", old, new, "human", message),
            )
        return self.get_pattern(pattern_id, evidence_db, projects) or {}


def _public_card(card: dict) -> dict:
    return {
        "evidence_id": card["evidence_id"], "title": card["title"],
        "summary": _clip(card["summary"], 1200), "source_ref": card["source_ref"],
        "source_type": card["source_type"], "source_fingerprint": card["source_fingerprint"],
        "project_id": card["project_id"], "project_name": card["project_name"],
        "actor_attribution": card["actor_attribution"], "source_timestamp": card["source_timestamp"],
    }


def _read_cards_by_ids(evidence_db: Path, projects: dict[str, dict[str, str]], evidence_ids: list[str]) -> dict[str, dict]:
    if not evidence_ids:
        return {}
    result = {}
    with _readonly(evidence_db) as db:
        if db is None:
            return result
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_cards_v1'").fetchone()
        if exists is None:
            return result
        for ids, placeholders in _id_batches(evidence_ids):
            rows = db.execute(_CARD_SELECT + f" WHERE evidence_id IN ({placeholders})", ids)
            for row in rows:
                item = dict(row)
                if not _prepare_card(item, projects):
                    result[item["evidence_id"]] = item
    return result


def _id_batches(ids):
    # Keep bound parameters below SQLite's older limit even on large histories.
    unique = list(dict.fromkeys(ids))
    for start in range(0, len(unique), 500):
        chunk = unique[start:start + 500]
        yield chunk, ",".join("?" for _ in chunk)


def _with_evidence(db: sqlite3.Connection, rows, *, events: bool = False) -> list[dict]:
    patterns = {row["pattern_id"]: dict(row) for row in rows}
    for pattern in patterns.values():
        pattern["evidence"] = []
        if events:
            pattern["events"] = []
    for ids, placeholders in _id_batches(patterns):
        for row in db.execute(
            "SELECT * FROM cross_project_pattern_evidence_v1 "
            f"WHERE pattern_id IN ({placeholders}) ORDER BY project_id,evidence_id", ids,
        ):
            patterns[row["pattern_id"]]["evidence"].append(dict(row))
        if events:
            for row in db.execute(
                "SELECT pattern_id,action,previous_status,new_status,actor,note,created_at "
                f"FROM cross_project_pattern_events_v1 WHERE pattern_id IN ({placeholders}) ORDER BY event_id", ids,
            ):
                event = dict(row)
                pattern_id = event.pop("pattern_id")
                patterns[pattern_id]["events"].append(event)
    return list(patterns.values())


def _pattern_cards(patterns: list[dict], evidence_db: Path, projects: dict) -> dict:
    ids = [e["evidence_id"] for p in patterns if len(p["evidence"]) >= 2 for e in p["evidence"]]
    return _read_cards_by_ids(evidence_db, projects, ids)


def _pattern_evidence_valid(pattern: dict, cards: dict) -> bool:
    expected = pattern.get("evidence", [])
    if len(expected) < 2:
        return False
    current_projects = set()
    for old in expected:
        card = cards.get(old["evidence_id"])
        if (card is None or card["source_fingerprint"] != old["evidence_fingerprint"]
                or card["project_id"] != old["project_id"]
                or card["actor_attribution"] != old["actor_scope"]
                or card["actor_attribution"] != pattern["actor_scope"]
                or (old.get("user_note_fingerprint") and
                    _sha_text(str(card.get("user_note") or "")) != old["user_note_fingerprint"])):
            return False
        current_projects.add(card["project_id"])
    return len(current_projects) >= 2


def scan_cross_project_evidence(root: str | Path, *, store_path: str | Path | None = None) -> dict:
    """Explicit scan: reads P3 ledger and writes only P4's separate database."""
    root = Path(root).resolve()
    evidence_db = root / "data" / "superagent_evidence.db"
    target_db = Path(store_path) if store_path else root / "data" / "superagent_experience.db"
    projects = _load_projects(root)
    if not evidence_db.is_file():
        return {"status": "blocked", "reason": "P3 证据库不存在；请先在证据桥接页点击同步并审核证据。", "counts": {"scanned": 0, "eligible": 0}, "suggestions": []}
    cards, counts = _read_cards(evidence_db, projects)
    run_id = uuid.uuid4().hex
    suggestions = _make_suggestions(cards, run_id)
    store = CrossProjectLearningStore(target_db, create=True)
    store.record_scan(run_id, _file_sha(evidence_db), counts, suggestions)
    return {
        "status": "completed", "run_id": run_id, "counts": counts,
        "suggestions_found": len(suggestions), "database": str(target_db),
        "suggestions": suggestions,
        "policy": "只分析 P3 已确认、归属明确、关联至少两个真实实践子项目的原始经历/A-B 证据；ScholarRSI 元数据卡还必须包含至少 20 字用户自述；共享标签只是检索线索，不是迁移结论。",
    }


class CrossProjectLearningService:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.evidence_db = self.root / "data" / "superagent_evidence.db"
        self.db_path = self.root / "data" / "superagent_experience.db"

    def _projects(self):
        return _load_projects(self.root)

    def status(self):
        return CrossProjectLearningStore(self.db_path).status(self.evidence_db)

    def scan(self):
        return scan_cross_project_evidence(self.root, store_path=self.db_path)

    def snapshot(self):
        projects = self._projects()
        store = CrossProjectLearningStore(self.db_path)
        return {
            "status": store.status(self.evidence_db),
            "suggestions": store.list_suggestions(self.evidence_db, projects),
            "patterns": store.list_patterns(self.evidence_db, projects),
        }

    def create_pattern(self, suggestion_id: str, fields: dict):
        return CrossProjectLearningStore(self.db_path).create_pattern(
            suggestion_id, fields, self.evidence_db, self._projects()
        )

    def review_pattern(self, pattern_id: str, action: str, note: str = ""):
        return CrossProjectLearningStore(self.db_path).review_pattern(
            pattern_id, action=action, note=note, evidence_db=self.evidence_db, projects=self._projects()
        )


def _question_is_relevant(question: str, pattern: dict) -> bool:
    folded = question.casefold()
    if not any(word.casefold() in folded for word in DECISION_WORDS):
        return False
    concept = CONCEPTS.get(pattern.get("concept_key", ""), {})
    if any(word.casefold() in folded for word in concept.get("keywords", ())):
        return True
    if any(word in folded for word in ("跨项目", "迁移", "复用", "可迁移", "类似项目")):
        return True
    haystack = " ".join((pattern.get("name", ""), pattern.get("mechanism", ""), pattern.get("conditions", ""), pattern.get("transfer_hypothesis", ""))).casefold()
    tokens = {x for x in re.findall(r"[a-z0-9_+#.-]{2,}", haystack)}
    query_tokens = {x for x in re.findall(r"[a-z0-9_+#.-]{2,}", folded)}
    return bool(tokens & query_tokens)


def mentor_context_from_db(pattern_db: str | Path, evidence_db: str | Path, session_id: str,
                           question: str, *, root: str | Path, max_patterns: int = 2) -> list[dict]:
    """Read accepted personal transfer hypotheses only; fail closed on any error."""
    try:
        if not isinstance(question, str) or not question.strip() or not any(word.casefold() in question.casefold() for word in DECISION_WORDS):
            return []
        pattern_path = Path(pattern_db)
        evidence_path = Path(evidence_db)
        if not pattern_path.is_file() or not evidence_path.is_file():
            return []
        projects = _load_projects(Path(root).resolve())
        with _readonly(pattern_path) as db:
            if db is None:
                return []
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cross_project_patterns_v1'").fetchone()
            if exists is None:
                return []
            rows = db.execute(
                "SELECT * FROM cross_project_patterns_v1 WHERE status='accepted' AND actor_scope='user' "
                "ORDER BY updated_at DESC,rowid DESC LIMIT 20"
            ).fetchall()
            patterns = _with_evidence(db, rows)
        relevant = [p for p in patterns if _question_is_relevant(question, p)]
        cards = _pattern_cards(relevant, evidence_path, projects)
        output = []
        for pattern in relevant:
            if not _pattern_evidence_valid(pattern, cards):
                continue
            projects_used = sorted({item["project_id"] for item in pattern["evidence"]})
            names = [projects[x]["name"] for x in projects_used if x in projects]
            sources = [f"{projects.get(item['project_id'], {}).get('name', item['project_id'])} / {item['source_ref']} / {item['title_snapshot']}"
                       for item in pattern["evidence"]]
            text = (
                "跨项目可迁移策略假设（用户已审核；不是能力定论）：\n"
                f"模式：{pattern['name']}\n"
                f"共享信号：{pattern['concept_label']}\n"
                f"归属范围：本人\n"
                f"涉及实践项目：{'、'.join(names)}\n"
                f"机制：{pattern['mechanism']}\n"
                f"适用条件：{pattern['conditions']}\n"
                f"边界：{pattern['boundaries']}\n"
                f"迁移假设：{pattern['transfer_hypothesis']}\n"
                f"下一步验证：{pattern['next_test']}\n"
                "原始证据定位：" + "；".join(sources) + "。\n"
                "解释限制：这是一条由多项目原始记录支持、经用户确认的迁移假设；尚不能据此断言长期能力、因果效果或跨场景普遍有效。"
            )
            output.append({"category": "cross_project_experience", "text": _clip(text, 2600)})
            if len(output) >= max(1, min(int(max_patterns), 4)):
                break
        return output
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, json.JSONDecodeError):
        # A broken P4 sidecar must never block the existing Mentor runtime.
        return []
