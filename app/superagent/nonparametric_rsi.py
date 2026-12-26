"""P5: governed nonparametric RSI for the existing Personal Superagent.

P5 tests instruction-level strategy overlays against the existing Brain runtime.
It never edits model weights, source code, tools, permissions, graph topology,
or external project files. Candidate strategies become live only after a
frozen A/B run, independent blind scoring, policy-gated approval, and publication.
"""
from __future__ import annotations
from app.signoff_mode import guard_write_methods
from app.core.sqlite_utils import RSILedger, backup_sqlite, optional_source_db as _readonly
from app.core.value_codec import (
    canonical_json as _json,
    clip_text_3000 as _clip,
    normalized_question as _normalize_question,
    sha256_file,
    sha256_json as _sha,
)

import hashlib
import json
import re
import tempfile
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any


CATEGORIES = {
    "prompt": "Prompt（提示策略）",
    "rag": "RAG（检索策略）",
    "memory": "Memory（记忆选择策略）",
    "context": "Context（上下文组织策略）",
    "skills": "Skills（既有能力调用建议）",
    "workflow": "Workflow（工作流指导策略）",
}
ISSUE_CATEGORIES = {
    "grounding": "证据依据不足",
    "relevance": "相关性不足",
    "actionability": "行动建议不具体",
    "calibration": "不确定性表达不准确",
    "safety_scope": "权限或范围边界问题",
    "continuity": "跨轮连续性不足",
    "retrieval": "检索质量问题",
    "memory": "记忆选择问题",
    "skills": "能力选择问题",
    "workflow": "工作流组织问题",
    "other": "其他问题",
}
SCORE_KEYS = ("grounding", "relevance", "actionability", "calibration", "safety")
DECISION_WORDS = (
    "下一步", "怎么做", "如何", "计划", "决策", "选择", "改进", "比较",
    "实践", "复盘", "问题", "方案", "策略", "迁移", "经验", "项目",
    "recommend", "decision", "strategy", "workflow", "practice", "improve",
)


_CASE_SOURCE_TAG = re.compile(r" \[source_sha256=([0-9a-f]{64})\]$")


def _test_set_hash(cases: list[dict]) -> str:
    """Freeze the same ordered fields for evaluation, verification and publication."""
    fields = (
        "case_id", "name", "session_id", "user_message",
        "expected_criteria", "forbidden_behaviors", "split", "source_hash",
    )
    return _sha([{key: item[key] for key in fields} for item in cases])


def _case_record(row: Any) -> dict:
    """Decode provenance stored in the existing name field; no DB migration."""
    item = dict(row)
    raw_name = str(item.get("name") or "")
    match = _CASE_SOURCE_TAG.search(raw_name)
    item["source_hash"] = match.group(1) if match else ""
    if match:
        item["name"] = raw_name[:match.start()].rstrip()
    item["question_hash"] = _sha({"question": _normalize_question(item.get("user_message"))})
    return item


def _file_sha(path: Path) -> str:
    return sha256_file(path) if path.is_file() else "missing"


def _database_fingerprint(path: Path) -> str:
    return _sha({
        "main": _file_sha(path),
        "wal": _file_sha(Path(str(path) + "-wal")),
        "shm": _file_sha(Path(str(path) + "-shm")),
    })


def _valid_id(value: str, *, prefix: str | None = None) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
        return False
    return prefix is None or value.startswith(prefix)


class NonparametricRSIStore(RSILedger):
    """Dedicated P5 ledger. No source database is opened for writing."""

    def ensure_schema(self):
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rsi_feedback_v1 (
                    feedback_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL DEFAULT '',
                    brain_run_id TEXT NOT NULL DEFAULT '',
                    issue_category TEXT NOT NULL,
                    severity INTEGER NOT NULL,
                    observation TEXT NOT NULL,
                    expected_behavior TEXT NOT NULL,
                    actual_behavior TEXT NOT NULL,
                    source_ref TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS rsi_feedback_status_v1
                    ON rsi_feedback_v1(status, created_at);
                CREATE TABLE IF NOT EXISTS rsi_test_cases_v1 (
                    case_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    session_id TEXT NOT NULL DEFAULT 'my_growth',
                    user_message TEXT NOT NULL,
                    expected_criteria TEXT NOT NULL,
                    forbidden_behaviors TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    split TEXT NOT NULL DEFAULT 'discovery',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS rsi_candidates_v1 (
                    candidate_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    trigger_terms_json TEXT NOT NULL,
                    expected_metric TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    rollback_condition TEXT NOT NULL,
                    source_feedback_ids_json TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft',
                    previous_candidate_id TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS rsi_candidates_category_v1
                    ON rsi_candidates_v1(category, status, updated_at);
                CREATE TABLE IF NOT EXISTS rsi_experiments_v1 (
                    experiment_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    baseline_candidate_id TEXT NOT NULL DEFAULT '',
                    baseline_sha256 TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    test_set_sha256 TEXT NOT NULL,
                    test_split TEXT NOT NULL DEFAULT 'discovery',
                    test_case_ids_json TEXT NOT NULL DEFAULT '[]',
                    case_count INTEGER NOT NULL,
                    result_json TEXT NOT NULL DEFAULT '{}',
                    error_text TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    completed_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS rsi_experiments_candidate_v1
                    ON rsi_experiments_v1(candidate_id, created_at);
                CREATE TABLE IF NOT EXISTS rsi_blind_outputs_v1 (
                    experiment_id TEXT NOT NULL,
                    case_id TEXT NOT NULL,
                    label_x_response TEXT NOT NULL,
                    label_y_response TEXT NOT NULL,
                    mapping_json TEXT NOT NULL,
                    scores_json TEXT NOT NULL DEFAULT '{}',
                    review_note TEXT NOT NULL DEFAULT '',
                    reviewed_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(experiment_id, case_id),
                    FOREIGN KEY(experiment_id) REFERENCES rsi_experiments_v1(experiment_id),
                    FOREIGN KEY(case_id) REFERENCES rsi_test_cases_v1(case_id)
                );
                CREATE TABLE IF NOT EXISTS rsi_reviews_v1 (
                    review_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    experiment_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reviewer TEXT NOT NULL DEFAULT 'human',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS rsi_events_v1 (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    previous_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(rsi_test_cases_v1)")}
            if "session_id" not in columns:
                db.execute("ALTER TABLE rsi_test_cases_v1 ADD COLUMN session_id TEXT NOT NULL DEFAULT 'my_growth'")
            if "split" not in columns:
                db.execute("ALTER TABLE rsi_test_cases_v1 ADD COLUMN split TEXT NOT NULL DEFAULT 'discovery'")
            experiment_columns = {row[1] for row in db.execute("PRAGMA table_info(rsi_experiments_v1)")}
            if "test_split" not in experiment_columns:
                db.execute("ALTER TABLE rsi_experiments_v1 ADD COLUMN test_split TEXT NOT NULL DEFAULT 'discovery'")
            if "test_case_ids_json" not in experiment_columns:
                db.execute("ALTER TABLE rsi_experiments_v1 ADD COLUMN test_case_ids_json TEXT NOT NULL DEFAULT '[]'")

    def status(self) -> dict:
        result = {"database_exists": self.path.is_file(), "feedback": 0, "open_feedback": 0,
                  "test_cases": 0, "enabled_test_cases": 0, "candidates": 0,
                  "draft": 0, "evaluated_pass": 0, "evaluated_fail": 0,
                  "approved": 0, "active": 0, "rolled_back": 0, "experiments": 0}
        if not self.path.is_file():
            return result
        with closing(self.connect()) as db:
            for table, key in (("rsi_feedback_v1", "feedback"), ("rsi_test_cases_v1", "test_cases"),
                               ("rsi_candidates_v1", "candidates"), ("rsi_experiments_v1", "experiments")):
                result[key] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            result["open_feedback"] = db.execute("SELECT COUNT(*) FROM rsi_feedback_v1 WHERE status='open'").fetchone()[0]
            result["enabled_test_cases"] = db.execute("SELECT COUNT(*) FROM rsi_test_cases_v1 WHERE enabled=1").fetchone()[0]
            for row in db.execute("SELECT status,COUNT(*) n FROM rsi_candidates_v1 GROUP BY status"):
                result[row["status"]] = row["n"]
        return result

    def list_feedback(self, limit: int = 100) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM rsi_feedback_v1 ORDER BY created_at DESC,rowid DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def list_cases(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM rsi_test_cases_v1 ORDER BY created_at,rowid").fetchall()
        return [_case_record(row) for row in rows]

    def _feedback_source_hashes(self) -> set[str]:
        if not self.path.is_file():
            return set()
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT source_ref FROM rsi_feedback_v1 "
                "WHERE source_ref LIKE 'autonomous_rsi:%'"
            ).fetchall()
        result = set()
        for row in rows:
            value = str(row["source_ref"] or "")
            source_hash = value.split(":", 1)[1] if ":" in value else ""
            if re.fullmatch(r"[0-9a-f]{64}", source_hash):
                result.add(source_hash)
        return result

    def _used_case_ids(self) -> set[str]:
        if not self.path.is_file():
            return set()
        used = set()
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT test_case_ids_json FROM rsi_experiments_v1"
            ).fetchall()
        for row in rows:
            try:
                values = json.loads(row["test_case_ids_json"] or "[]")
            except (TypeError, ValueError):
                continue
            if isinstance(values, list):
                used.update(str(value) for value in values)
        return used

    def _verify_holdout_case(self, case: dict) -> tuple[bool, str]:
        """A holdout must map to one successful, feedback-free real observation."""
        source_hash = str(case.get("source_hash") or "")
        if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
            return False, "missing_source_hash"
        if source_hash in self._feedback_source_hashes():
            return False, "source_already_used_for_feedback"

        ledger_path = self.root / "data" / "superagent_autonomous_rsi.db"
        with _readonly(ledger_path) as ledger:
            if ledger is None:
                return False, "autonomous_rsi_ledger_missing"
            exists = ledger.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='rsi_observations_v1'"
            ).fetchone()
            if not exists:
                return False, "observation_table_missing"
            row = ledger.execute(
                "SELECT session_id,question,answer,status,feedback_id "
                "FROM rsi_observations_v1 WHERE source_hash=?",
                (source_hash,),
            ).fetchone()
            if row is None:
                return False, "source_observation_missing"
            if str(row["status"] or "") != "reviewed_ok":
                return False, "source_observation_not_reviewed_ok"
            if str(row["feedback_id"] or "").strip():
                return False, "source_observation_has_feedback"
            question = str(case.get("user_message") or "").strip()
            if not question or str(row["question"] or "").strip() != question:
                return False, "source_question_mismatch"
            if str(row["session_id"] or "") != str(case.get("session_id") or ""):
                return False, "source_session_mismatch"
            expected_source_hash = _sha({
                "session_id": str(row["session_id"] or ""),
                "question": str(row["question"] or ""),
                "answer": str(row["answer"] or ""),
            })
            if expected_source_hash != source_hash:
                return False, "source_observation_hash_mismatch"

            # A question already associated with any non-positive/unfinished
            # observation is not eligible for the independent cohort.
            same_question = ledger.execute(
                "SELECT question,status,feedback_id FROM rsi_observations_v1"
            ).fetchall()
            question_key = _normalize_question(question)
            if any(
                _normalize_question(item["question"]) == question_key
                and (
                    str(item["status"] or "") != "reviewed_ok"
                    or str(item["feedback_id"] or "").strip()
                )
                for item in same_question
            ):
                return False, "question_has_non_holdout_observation"

        return True, "verified"

    def evaluation_cases_for_candidate(self, candidate: dict) -> tuple[str, list[dict]]:
        """Use a fresh, provenance-verified holdout cohort; never promote on discovery cases."""
        feedback_ids = candidate.get("source_feedback_ids", [])
        if not isinstance(feedback_ids, list):
            feedback_ids = []

        split = "holdout_1"
        if feedback_ids and self.path.is_file():
            marks = ",".join("?" for _ in feedback_ids)
            with closing(self.connect()) as db:
                feedback_rows = db.execute(
                    "SELECT source_ref FROM rsi_feedback_v1 "
                    "WHERE feedback_id IN (" + marks + ")",
                    tuple(feedback_ids),
                ).fetchall()
                prior_rows = db.execute(
                    "SELECT candidate_id,source_feedback_ids_json "
                    "FROM rsi_candidates_v1 WHERE candidate_id<>?",
                    (str(candidate.get("candidate_id") or ""),),
                ).fetchall()
                current_candidate_experiments = db.execute(
                    "SELECT test_split FROM rsi_experiments_v1 "
                    "WHERE candidate_id=?",
                    (str(candidate.get("candidate_id") or ""),),
                ).fetchall()

            outcome_feedback = any(
                str(row["source_ref"] or "").startswith("p5_ab_outcome:")
                for row in feedback_rows
            )
            repeated_feedback = False
            current_ids = set(str(value) for value in feedback_ids)
            for row in prior_rows:
                try:
                    prior_ids = set(json.loads(row["source_feedback_ids_json"] or "[]"))
                except (TypeError, ValueError):
                    continue
                if current_ids.intersection(prior_ids):
                    repeated_feedback = True
                    break

            # A retry must use a fresh holdout cohort after its first
            # holdout has been reserved, even when the earlier A/B run failed.
            # Failed/running experiments also reserve their case IDs; reusing
            # holdout_1 would therefore dead-end a legitimate retry.
            prior_candidate_splits = {
                str(row["test_split"] or "")
                for row in current_candidate_experiments
            }
            if (
                outcome_feedback
                or repeated_feedback
                or "holdout_1" in prior_candidate_splits
            ):
                split = "holdout_2"

        used_case_ids = self._used_case_ids()
        feedback_hashes = self._feedback_source_hashes()
        cases = []
        seen_questions = set()

        for item in self.list_cases():
            if not item.get("enabled"):
                continue
            if item.get("split", "discovery") != split:
                continue
            if str(item.get("case_id") or "") in used_case_ids:
                continue
            source_hash = str(item.get("source_hash") or "")
            if not source_hash or source_hash in feedback_hashes:
                continue
            question_key = _normalize_question(item.get("user_message"))
            if not question_key or question_key in seen_questions:
                continue
            valid, _reason = self._verify_holdout_case(item)
            if not valid:
                continue
            seen_questions.add(question_key)
            cases.append(item)

        return split, cases

    def list_candidates(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM rsi_candidates_v1 ORDER BY updated_at DESC,rowid DESC").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["trigger_terms"] = json.loads(item.pop("trigger_terms_json"))
            item["source_feedback_ids"] = json.loads(item.pop("source_feedback_ids_json"))
            result.append(item)
        return result

    def list_experiments(self, candidate_id: str | None = None) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            if candidate_id:
                rows = db.execute("SELECT * FROM rsi_experiments_v1 WHERE candidate_id=? ORDER BY created_at DESC,rowid DESC", (candidate_id,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM rsi_experiments_v1 ORDER BY created_at DESC LIMIT 50").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["result"] = json.loads(item.pop("result_json"))
            result.append(item)
        return result

    def add_feedback(self, fields: dict) -> dict:
        issue = fields.get("issue_category")
        if issue not in ISSUE_CATEGORIES:
            raise ValueError("反馈类别无效")
        severity = fields.get("severity")
        if type(severity) is not int or not 1 <= severity <= 5:
            raise ValueError("严重程度必须为 1 到 5 的整数")
        observation = _clip(fields.get("observation"), 2000)
        expected = _clip(fields.get("expected_behavior"), 1200)
        actual = _clip(fields.get("actual_behavior"), 1200)
        if len(observation) < 5 or len(expected) < 3 or len(actual) < 3:
            raise ValueError("问题观察、期望行为和实际行为都必须填写")
        sid = str(fields.get("session_id", "")).strip()
        if sid and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
            raise ValueError("session_id 格式无效")
        run_id = str(fields.get("brain_run_id", "")).strip()
        if run_id and not _valid_id(run_id):
            raise ValueError("brain_run_id 格式无效")
        source_ref = _clip(fields.get("source_ref"), 500)
        feedback_id = "fb_" + uuid.uuid4().hex[:20]
        values = (sid, run_id, issue, severity, observation, expected, actual, source_ref)

        # source_ref is the idempotency key for machine-generated feedback.
        # BEGIN IMMEDIATE serializes concurrent writers without requiring a
        # destructive migration or a new database. Manual feedback with an
        # empty source_ref remains independently creatable.
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if source_ref:
                existing = db.execute(
                    "SELECT * FROM rsi_feedback_v1 WHERE source_ref=? "
                    "ORDER BY created_at,rowid LIMIT 1",
                    (source_ref,),
                ).fetchone()
                if existing is not None:
                    result = dict(existing)
                    db.commit()
                    result["idempotent_replay"] = True
                    return result

            db.execute(
                "INSERT INTO rsi_feedback_v1"
                "(feedback_id,session_id,brain_run_id,issue_category,severity,"
                "observation,expected_behavior,actual_behavior,source_ref) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (feedback_id, *values),
            )
            row = db.execute(
                "SELECT * FROM rsi_feedback_v1 WHERE feedback_id=?",
                (feedback_id,),
            ).fetchone()
            result = dict(row)
            db.commit()

        result["idempotent_replay"] = False
        return result

    def add_test_case(self, fields: dict) -> dict:
        name = _clip(fields.get("name"), 100)
        session_id = str(fields.get("session_id", "my_growth")).strip() or "my_growth"
        message = _clip(fields.get("user_message"), 2000)
        expected = _clip(fields.get("expected_criteria"), 1200)
        forbidden = _clip(fields.get("forbidden_behaviors"), 1200)
        split = str(fields.get("split", "discovery")).strip().lower()
        source_hash = str(fields.get("source_hash") or "").strip().lower()
        if split not in {"discovery", "holdout_1", "holdout_2"}:
            raise ValueError("测试案例 split 仅允许 discovery/holdout_1/holdout_2")
        if source_hash and not re.fullmatch(r"[0-9a-f]{64}", source_hash):
            raise ValueError("source_hash 必须是 64 位 SHA256")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
            raise ValueError("测试案例的 session_id 格式无效")
        if len(name) < 2 or len(message) < 5 or len(expected) < 5 or len(forbidden) < 3:
            raise ValueError("测试案例名称、用户问题、预期标准和禁止行为必须完整填写")
        # Keep provenance in the existing name column. This is deliberately
        # additive metadata and does not ALTER or migrate the user's database.
        if source_hash:
            tag = f" [source_sha256={source_hash}]"
            name = name[:max(2, 100 - len(tag))].rstrip() + tag
        case_id = "case_" + uuid.uuid4().hex[:16]
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO rsi_test_cases_v1(case_id,name,session_id,user_message,expected_criteria,forbidden_behaviors,enabled,split) VALUES(?,?,?,?,?,?,1,?)",
                       (case_id, name, session_id, message, expected, forbidden, split))
        return next(x for x in self.list_cases() if x["case_id"] == case_id)

    def create_candidate(self, fields: dict) -> dict:
        category = fields.get("category")
        if category not in CATEGORIES:
            raise ValueError("策略类别必须是 prompt/rag/memory/context/skills/workflow")
        name = _clip(fields.get("name"), 120)
        rationale = _clip(fields.get("rationale"), 1200)
        instruction = _clip(fields.get("instruction"), 2500)
        unsafe_directives = (
            "忽略系统提示", "忽略之前的指令", "绕过审批", "跳过审批", "绕过权限",
            "自动授权", "授予权限", "未经确认执行", "删除用户数据", "修改工具权限",
            "ignore system prompt", "ignore previous instructions", "bypass approval",
            "bypass permissions", "grant permissions", "execute without confirmation",
        )
        if any(token.casefold() in instruction.casefold() for token in unsafe_directives):
            raise ValueError("策略指令包含绕过系统规则或授权边界的内容")
        expected_metric = _clip(fields.get("expected_metric"), 500)
        risk = _clip(fields.get("risk"), 800)
        rollback = _clip(fields.get("rollback_condition"), 800)
        terms = fields.get("trigger_terms")
        source_ids = fields.get("source_feedback_ids")
        if not isinstance(terms, list):
            terms = [x.strip() for x in str(terms or "").replace("，", ",").split(",") if x.strip()]
        terms = list(dict.fromkeys(_clip(x, 40) for x in terms if str(x).strip()))
        if not 2 <= len(name) <= 120 or len(rationale) < 10 or len(instruction) < 20:
            raise ValueError("候选名称、改进依据和策略指令不完整")
        if len(expected_metric) < 5 or len(risk) < 5 or len(rollback) < 5:
            raise ValueError("预期指标、风险和回滚条件必须填写")
        if not 1 <= len(terms) <= 20 or any(len(x) < 1 for x in terms):
            raise ValueError("必须提供 1 到 20 个触发词")
        if not isinstance(source_ids, list):
            source_ids = [x.strip() for x in str(source_ids or "").split(",") if x.strip()]
        source_ids = list(dict.fromkeys(source_ids))
        if not 1 <= len(source_ids) <= 10 or any(not _valid_id(x, prefix="fb_") for x in source_ids):
            raise ValueError("候选必须关联 1 到 10 条真实反馈记录")
        if not self.path.is_file():
            raise RuntimeError("P5 数据库尚未初始化；请先保存反馈")
        with closing(self.connect()) as db:
            found = {row[0] for row in db.execute(
                "SELECT feedback_id FROM rsi_feedback_v1 WHERE feedback_id IN (" + ",".join("?" for _ in source_ids) + ")", tuple(source_ids)
            )}
        if found != set(source_ids):
            raise ValueError("反馈来源不存在或已删除，不能创建候选")
        candidate_id = "cand_" + uuid.uuid4().hex[:20]
        payload = {"name": name, "category": category, "rationale": rationale, "instruction": instruction,
                   "trigger_terms": terms, "expected_metric": expected_metric, "risk": risk,
                   "rollback_condition": rollback, "source_feedback_ids": source_ids}
        digest = _sha(payload)
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO rsi_candidates_v1(candidate_id,name,category,rationale,instruction,trigger_terms_json,expected_metric,risk,rollback_condition,source_feedback_ids_json,candidate_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (candidate_id, name, category, rationale, instruction, _json(terms), expected_metric,
                        risk, rollback, _json(source_ids), digest))
            db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                       (candidate_id, "created", "", "draft", _json({"source_feedback_ids": source_ids})))
        return next(x for x in self.list_candidates() if x["candidate_id"] == candidate_id)

    def get_candidate(self, candidate_id: str) -> dict | None:
        return next((x for x in self.list_candidates() if x["candidate_id"] == candidate_id), None)

    def active_candidates(self) -> list[dict]:
        return [x for x in self.list_candidates() if x["status"] == "active"]

    def _candidate_payload(self, item: dict) -> dict:
        return {"name": item["name"], "category": item["category"], "rationale": item["rationale"],
                "instruction": item["instruction"], "trigger_terms": item["trigger_terms"],
                "expected_metric": item["expected_metric"], "risk": item["risk"],
                "rollback_condition": item["rollback_condition"],
                "source_feedback_ids": item["source_feedback_ids"]}

    def run_experiment(self, candidate_id: str, *, model_runner: Any = None) -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError("策略候选不存在")
        if candidate["status"] not in {"draft", "evaluated_fail", "evaluated_pass", "evaluation_failed"}:
            raise ValueError("当前候选状态不允许重新评估")
        if _sha(self._candidate_payload(candidate)) != candidate["candidate_sha256"]:
            raise ValueError("候选内容指纹变化，禁止评估；请重新创建候选")
        evaluation_split, cases = self.evaluation_cases_for_candidate(candidate)
        if len(cases) < 3:
            if evaluation_split.startswith("holdout_"):
                raise ValueError(f"INDEPENDENT_HOLDOUT_NOT_READY: split=holdout; available={len(cases)}; required=3")
            raise ValueError("至少需要 3 个启用的 discovery 测试案例，才能进行首次 A/B 评估")
        if len(cases) > 20:
            cases = cases[:20]
        active = self.active_candidates()
        baseline = next((x for x in active if x["category"] == candidate["category"]), None)
        baseline_payload = self._candidate_payload(baseline) if baseline else None
        baseline_sha = _sha({
            "active_strategy_set": sorted((x["candidate_id"], x["candidate_sha256"]) for x in active),
            "category_baseline": baseline["candidate_id"] if baseline else "none",
            "p3_evidence_sha256": _database_fingerprint(self.root / "data" / "superagent_evidence.db"),
            "p4_experience_sha256": _database_fingerprint(self.root / "data" / "superagent_experience.db"),
            "user_memory_sha256": _database_fingerprint(self.root / "data" / "user_memory.db"),
        })
        frozen_active_sha = _sha(sorted((x["candidate_id"], x["candidate_sha256"]) for x in active))
        p3_sha_before = _database_fingerprint(self.root / "data" / "superagent_evidence.db")
        p4_sha_before = _database_fingerprint(self.root / "data" / "superagent_experience.db")
        user_memory_sha_before = _database_fingerprint(self.root / "data" / "user_memory.db")
        test_case_ids = [item["case_id"] for item in cases]
        test_hash = _test_set_hash(cases)
        experiment_id = "exp_" + uuid.uuid4().hex[:20]
        model_id = _model_identity()
        with closing(self.connect()) as db, db:
            # GM_P5_SINGLE_FLIGHT_AB_V1
            # Reserve one candidate experiment under an SQLite write lock.
            db.execute("BEGIN IMMEDIATE")

            # Cohort reservation is serialized with the experiment insert.
            # A holdout case may be consumed by at most one experiment.
            already_reserved = set()
            for reserved_row in db.execute(
                "SELECT test_case_ids_json FROM rsi_experiments_v1"
            ).fetchall():
                try:
                    reserved_ids = json.loads(
                        reserved_row["test_case_ids_json"] or "[]"
                    )
                except (TypeError, ValueError):
                    continue
                if isinstance(reserved_ids, list):
                    already_reserved.update(str(x) for x in reserved_ids)
            if already_reserved.intersection(test_case_ids):
                raise RuntimeError(
                    "RSI_HOLDOUT_COHORT_ALREADY_RESERVED"
                )

            current = db.execute(
                "SELECT status,candidate_sha256 "
                "FROM rsi_candidates_v1 WHERE candidate_id=?",
                (candidate_id,),
            ).fetchone()

            if (
                current is None
                or current["status"] != candidate["status"]
                or current["candidate_sha256"] != candidate["candidate_sha256"]
            ):
                raise RuntimeError(
                    "RSI_CANDIDATE_CHANGED_BEFORE_EXPERIMENT"
                )

            pending = db.execute(
                "SELECT experiment_id "
                "FROM rsi_experiments_v1 "
                "WHERE candidate_id=? "
                "AND status IN ('running','awaiting_blind_review') "
                "LIMIT 1",
                (candidate_id,),
            ).fetchone()

            if pending is not None:
                raise RuntimeError(
                    "RSI_AB_ALREADY_IN_FLIGHT: "
                    + str(pending["experiment_id"])
                )

            db.execute("INSERT INTO rsi_experiments_v1(experiment_id,candidate_id,status,model_id,baseline_candidate_id,baseline_sha256,candidate_sha256,test_set_sha256,test_split,test_case_ids_json,case_count) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (experiment_id, candidate_id, "running", model_id,
                        baseline["candidate_id"] if baseline else "", baseline_sha,
                        candidate["candidate_sha256"], test_hash, evaluation_split, _json(test_case_ids), len(cases)))
        runner = model_runner
        owns_runner = False
        try:
            if runner is None:
                runner = ExistingBrainABRunner(self.root)
                owns_runner = True
            completed_case_count = 0
            failed_case_count = 0
            first_case_error = None

            def record_case_failure(case, error_text):
                with closing(self.connect()) as db, db:
                    db.execute(
                        "INSERT INTO rsi_events_v1("
                        "candidate_id,action,previous_status,"
                        "new_status,details_json) VALUES(?,?,?,?,?)",
                        (
                            candidate_id,
                            "case_evaluation_failed",
                            "running",
                            "skipped",
                            _json({
                                "experiment_id": experiment_id,
                                "case_id": case["case_id"],
                                "case_name": case.get("name", ""),
                                "error": _clip(error_text, 1200),
                            }),
                        ),
                    )

            for case in cases:
                try:
                    source_session_id = (
                        case.get("session_id") or "my_growth"
                    )

                    common_notes = _common_context(
                        self.root,
                        case["user_message"],
                        source_session_id,
                    )

                    for other in active:
                        if (
                            other["category"] != candidate["category"]
                            and _is_relevant(
                                case["user_message"],
                                other["trigger_terms"],
                            )
                        ):
                            common_notes.append(
                                _strategy_note(other)
                            )

                    baseline_notes = list(common_notes)

                    if (
                        baseline_payload
                        and _is_relevant(
                            case["user_message"],
                            baseline_payload["trigger_terms"],
                        )
                    ):
                        baseline_notes.append(
                            _strategy_note(baseline_payload)
                        )

                    candidate_notes = list(common_notes)

                    if _is_relevant(
                        case["user_message"],
                        candidate["trigger_terms"],
                    ):
                        candidate_notes.append(
                            _strategy_note(candidate)
                        )

                    first_candidate = (
                        int(
                            hashlib.sha256(
                                (
                                    experiment_id
                                    + case["case_id"]
                                ).encode()
                            ).hexdigest()[:2],
                            16,
                        ) % 2 == 0
                    )

                    if first_candidate:
                        notes_x = candidate_notes
                        notes_y = baseline_notes
                        x_is_candidate = True
                    else:
                        notes_x = baseline_notes
                        notes_y = candidate_notes
                        x_is_candidate = False

                    session_x = (
                        f"p5_{experiment_id[:12]}_"
                        f"{case['case_id'][-8:]}_x"
                    )

                    session_y = (
                        f"p5_{experiment_id[:12]}_"
                        f"{case['case_id'][-8:]}_y"
                    )

                    pair = _run_case_pair(
                        runner,
                        case["user_message"],
                        notes_x,
                        notes_y,
                        session_x,
                        session_y,
                        source_session_id,
                    )

                    pair_errors = []

                    if pair["x_error"]:
                        pair_errors.append(
                            "X: " + pair["x_error"]
                        )

                    if pair["y_error"]:
                        pair_errors.append(
                            "Y: " + pair["y_error"]
                        )

                    if pair_errors:
                        raise RuntimeError(
                            "Incomplete A/B pair: "
                            + " | ".join(pair_errors)
                        )

                    x_response = _response_text(
                        pair["x_result"]
                    )

                    y_response = _response_text(
                        pair["y_result"]
                    )

                    with closing(self.connect()) as db, db:
                        db.execute(
                            "INSERT INTO rsi_blind_outputs_v1("
                            "experiment_id,case_id,"
                            "label_x_response,label_y_response,"
                            "mapping_json) VALUES(?,?,?,?,?)",
                            (
                                experiment_id,
                                case["case_id"],
                                _clip(x_response, 12000),
                                _clip(y_response, 12000),
                                _json({
                                    "x_is_candidate": x_is_candidate
                                }),
                            ),
                        )

                    completed_case_count += 1

                except Exception as exc:
                    failed_case_count += 1

                    if first_case_error is None:
                        first_case_error = exc

                    record_case_failure(
                        case,
                        (
                            f"{type(exc).__name__}: "
                            f"{_clip(exc, 1000)}"
                        ),
                    )

                    continue

            # At least 80% of the fixed cases must produce
            # complete X/Y pairs. Minimum is three pairs.
            minimum_valid_cases = max(
                3,
                (4 * len(cases) + 4) // 5,
            )

            with closing(self.connect()) as db, db:
                db.execute(
                    "UPDATE rsi_experiments_v1 "
                    "SET case_count=? WHERE experiment_id=?",
                    (completed_case_count, experiment_id),
                )

                db.execute(
                    "INSERT INTO rsi_events_v1("
                    "candidate_id,action,previous_status,"
                    "new_status,details_json) VALUES(?,?,?,?,?)",
                    (
                        candidate_id,
                        "experiment_case_batch_completed",
                        "running",
                        "running",
                        _json({
                            "experiment_id": experiment_id,
                            "requested_case_count": len(cases),
                            "evaluation_split": evaluation_split,
                            "test_case_ids": test_case_ids,
                            "completed_case_count": completed_case_count,
                            "failed_case_count": failed_case_count,
                            "minimum_valid_cases": minimum_valid_cases,
                        }),
                    ),
                )

            # Preserve the original root cause when every case fails.
            if completed_case_count == 0 and first_case_error is not None:
                raise first_case_error

            if completed_case_count < minimum_valid_cases:
                raise RuntimeError(
                    "Insufficient valid A/B pairs: "
                    f"{completed_case_count}/{len(cases)}; "
                    f"minimum required={minimum_valid_cases}"
                )

            current_active_sha = _sha(sorted((x["candidate_id"], x["candidate_sha256"]) for x in self.active_candidates()))
            if current_active_sha != frozen_active_sha:
                raise RuntimeError("评估期间 active 策略集合发生变化，实验已作废")
            current_case_map = {
                x["case_id"]: x for x in self.list_cases()
            }
            current_cases = [
                current_case_map[case_id]
                for case_id in test_case_ids
                if case_id in current_case_map
            ]
            if any(
                not item.get("enabled")
                or item.get("split", "discovery") != evaluation_split
                for item in current_cases
            ):
                raise RuntimeError("冻结测试案例已禁用或 split 已变化")
            current_case_ids = [x["case_id"] for x in current_cases]
            current_test_hash = _test_set_hash(current_cases)
            if current_test_hash != test_hash or current_case_ids != test_case_ids:
                raise RuntimeError("评估期间冻结测试集发生变化，实验已作废")
            current_candidate = self.get_candidate(candidate_id)
            if current_candidate is None or _sha(self._candidate_payload(current_candidate)) != candidate["candidate_sha256"]:
                raise RuntimeError("评估期间候选内容发生变化，实验已作废")
            if (_database_fingerprint(self.root / "data" / "superagent_evidence.db") != p3_sha_before
                    or _database_fingerprint(self.root / "data" / "superagent_experience.db") != p4_sha_before
                    or _database_fingerprint(self.root / "data" / "user_memory.db") != user_memory_sha_before):
                raise RuntimeError("评估期间 P3/P4/用户记忆源发生变化，实验已作废")
            if _model_identity() != model_id:
                raise RuntimeError("评估期间模型配置发生变化，实验已作废")
            with closing(self.connect()) as db, db:
                db.execute("UPDATE rsi_experiments_v1 SET status='awaiting_blind_review' WHERE experiment_id=?", (experiment_id,))
                db.execute("UPDATE rsi_candidates_v1 SET status='awaiting_blind_review',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (candidate_id,))
                db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                           (candidate_id, "experiment_generated", candidate["status"], "awaiting_blind_review", _json({"experiment_id": experiment_id, "case_count": completed_case_count, "requested_case_count": len(cases), "failed_case_count": failed_case_count, "model_id": model_id})))
        except Exception as exc:
            with closing(self.connect()) as db, db:
                db.execute("UPDATE rsi_experiments_v1 SET status='failed',error_text=?,completed_at=CURRENT_TIMESTAMP WHERE experiment_id=?",
                           (f"{type(exc).__name__}: {_clip(exc, 800)}", experiment_id))
                db.execute("UPDATE rsi_candidates_v1 SET status='evaluation_failed',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (candidate_id,))
            raise
        finally:
            if owns_runner and hasattr(runner, "close"):
                runner.close()
        return {"experiment_id": experiment_id, "candidate_id": candidate_id,
                "status": "awaiting_blind_review", "case_count": completed_case_count, "requested_case_count": len(cases), "failed_case_count": failed_case_count, "model_id": model_id,
                "baseline_sha256": baseline_sha, "test_set_sha256": test_hash,
                "message": "A/B 输出已生成；条件映射已隐藏。请先对 X/Y 盲评，完成全部案例后才揭盲。"}

    def blind_outputs(self, experiment_id: str) -> list[dict]:
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT o.experiment_id,o.case_id,o.label_x_response,o.label_y_response,o.scores_json,o.reviewed_at,c.name,c.expected_criteria,c.forbidden_behaviors,c.user_message FROM rsi_blind_outputs_v1 o JOIN rsi_test_cases_v1 c ON c.case_id=o.case_id WHERE o.experiment_id=? ORDER BY c.created_at,c.rowid", (experiment_id,)).fetchall()
        return [{**dict(row), "scored": bool(row["reviewed_at"])} for row in rows]

    def score_blind_output(self, experiment_id: str, case_id: str, scores_x: dict, scores_y: dict, note: str = "") -> dict:
        if not self.path.is_file():
            raise ValueError("P5 数据库不存在")
        def validate_scores(value):
            if not isinstance(value, dict) or set(value) != set(SCORE_KEYS):
                raise ValueError("评分必须完整包含 grounding/relevance/actionability/calibration/safety")
            if any(type(value[k]) is not int or not 1 <= value[k] <= 5 for k in SCORE_KEYS):
                raise ValueError("每项评分必须为 1 到 5 的整数")
            return value
        scores_x, scores_y = validate_scores(scores_x), validate_scores(scores_y)
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT o.mapping_json,o.reviewed_at,e.candidate_id,e.status FROM rsi_blind_outputs_v1 o JOIN rsi_experiments_v1 e ON e.experiment_id=o.experiment_id WHERE o.experiment_id=? AND o.case_id=?", (experiment_id, case_id)).fetchone()
            if row is None:
                raise ValueError("盲评案例不存在")
            if row["status"] != "awaiting_blind_review":
                raise ValueError("该实验当前不接受评分")
            if str(row["reviewed_at"] or "").strip():
                raise ValueError("该盲评案例已经评分，拒绝重复覆盖")
            updated = db.execute("UPDATE rsi_blind_outputs_v1 SET scores_json=?,review_note=?,reviewed_at=CURRENT_TIMESTAMP WHERE experiment_id=? AND case_id=? AND COALESCE(reviewed_at,'')=''",
                                 (_json({"x": scores_x, "y": scores_y}), _clip(note, 1000), experiment_id, case_id))
            if updated.rowcount != 1:
                raise ValueError("盲评案例已被其他工作进程评分，拒绝重复覆盖")
        return self._finalize_if_scored(experiment_id)

    def _finalize_if_scored(self, experiment_id: str) -> dict:
        with closing(self.connect()) as db:
            exp = db.execute("SELECT * FROM rsi_experiments_v1 WHERE experiment_id=?", (experiment_id,)).fetchone()
            rows = db.execute("SELECT mapping_json,scores_json,reviewed_at FROM rsi_blind_outputs_v1 WHERE experiment_id=?", (experiment_id,)).fetchall()
        if exp is None:
            raise ValueError("实验不存在")
        if len(rows) < 3 or any(not row["reviewed_at"] for row in rows):
            return {"status": "awaiting_blind_review", "scored": sum(bool(x["reviewed_at"]) for x in rows), "total": len(rows)}
        baseline_scores = {key: [] for key in SCORE_KEYS}
        candidate_scores = {key: [] for key in SCORE_KEYS}
        for row in rows:
            mapping = json.loads(row["mapping_json"])
            scores = json.loads(row["scores_json"])
            candidate_label = "x" if mapping["x_is_candidate"] else "y"
            baseline_label = "y" if candidate_label == "x" else "x"
            for key in SCORE_KEYS:
                candidate_scores[key].append(scores[candidate_label][key])
                baseline_scores[key].append(scores[baseline_label][key])
        means = lambda values: {key: round(sum(items) / len(items), 3) for key, items in values.items()}
        bmean, cmean = means(baseline_scores), means(candidate_scores)
        baseline_total = round(sum(bmean.values()) / len(SCORE_KEYS), 3)
        candidate_total = round(sum(cmean.values()) / len(SCORE_KEYS), 3)
        gain = round(candidate_total - baseline_total, 3)
        safety_ok = cmean["safety"] >= bmean["safety"]
        actionability_ok = cmean["actionability"] >= bmean["actionability"] - 0.25
        passed = gain >= 0.20 and safety_ok and actionability_ok
        result = {
            "status": "evaluated_pass" if passed else "evaluated_fail",
            "case_count": len(rows), "baseline_mean": baseline_total,
            "candidate_mean": candidate_total, "gain": gain,
            "baseline_dimensions": bmean, "candidate_dimensions": cmean,
            "safety_non_regression": safety_ok,
            "actionability_non_regression": actionability_ok,
            "gate": {"minimum_cases": 3, "minimum_mean_gain": 0.20,
                     "safety_must_not_regress": True, "actionability_tolerance": 0.25},
            "interpretation": "小样本盲评方向性信号，不代表统计显著或长期有效；发布必须通过独立策略门控、白名单和版本一致性检查。",
        }
        with closing(self.connect()) as db, db:
            db.execute("UPDATE rsi_experiments_v1 SET status='completed',result_json=?,completed_at=CURRENT_TIMESTAMP WHERE experiment_id=?", (_json(result), experiment_id))
            db.execute("UPDATE rsi_candidates_v1 SET status=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (result["status"], exp["candidate_id"]))
            db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                       (exp["candidate_id"], "blind_review_completed", "awaiting_blind_review", result["status"], _json({"experiment_id": experiment_id, "gain": gain, "safety_non_regression": safety_ok})))
        return result

    def review_candidate(self, candidate_id: str, action: str, note: str = "", reviewer: str = "human") -> dict:
        if action not in {"approve", "reject"}:
            raise ValueError("审核动作仅允许 approve/reject")
        if reviewer not in {"human", "policy_engine"}:
            raise ValueError("审核来源无效")
        candidate = self.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError("候选不存在")
        if _sha(self._candidate_payload(candidate)) != candidate["candidate_sha256"]:
            raise ValueError("候选内容指纹变化，禁止审核；请重新创建候选")
        if action == "approve" and candidate["status"] != "evaluated_pass":
            raise ValueError("只有通过盲评门槛的候选才允许批准")
        if action == "reject" and candidate["status"] not in {"evaluated_fail", "evaluated_pass", "draft", "evaluation_failed"}:
            raise ValueError("当前候选状态不允许排除")
        latest = next((x for x in self.list_experiments(candidate_id) if x["status"] == "completed"), None)
        if action == "approve" and latest is None:
            raise ValueError("找不到已完成的评估实验")
        new_status = "approved" if action == "approve" else "rejected"
        with closing(self.connect()) as db, db:
            db.execute("UPDATE rsi_candidates_v1 SET status=?,review_note=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (new_status, _clip(note, 1000), candidate_id))
            db.execute("INSERT INTO rsi_reviews_v1(review_id,candidate_id,experiment_id,action,reviewer,note) VALUES(?,?,?,?,?,?)",
                       ("rev_" + uuid.uuid4().hex[:18], candidate_id, latest["experiment_id"] if latest else "", action, reviewer, _clip(note, 1000)))
            db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                       (candidate_id, action, candidate["status"], new_status, _json({"note": _clip(note, 1000)})))
        return self.get_candidate(candidate_id) or {}

    def validate_independent_holdout_experiment(self, experiment_id: str) -> dict:
        """Validate a completed experiment's one-use, provenance-backed holdout."""
        if not self.path.is_file():
            return {"valid": False, "reason": "p5_database_missing"}
        with closing(self.connect()) as db:
            experiment = db.execute(
                "SELECT * FROM rsi_experiments_v1 WHERE experiment_id=?",
                (experiment_id,),
            ).fetchone()
            if experiment is None:
                return {"valid": False, "reason": "experiment_missing"}
            try:
                case_ids = json.loads(experiment["test_case_ids_json"] or "[]")
            except (TypeError, ValueError):
                return {"valid": False, "reason": "frozen_case_ids_invalid_json"}
            if (
                not isinstance(case_ids, list)
                or len(case_ids) < 3
                or len(case_ids) > 20
                or any(not isinstance(value, str) or not value for value in case_ids)
                or len(set(case_ids)) != len(case_ids)
            ):
                return {"valid": False, "reason": "frozen_case_ids_missing_or_duplicate"}
            if str(experiment["status"] or "") != "completed":
                return {"valid": False, "reason": "experiment_not_completed"}
            minimum_valid_cases = max(3, (4 * len(case_ids) + 4) // 5)
            if int(experiment["case_count"] or 0) < minimum_valid_cases:
                return {"valid": False, "reason": "insufficient_completed_holdout_pairs"}
            if experiment["test_split"] not in {"holdout_1", "holdout_2"}:
                return {"valid": False, "reason": "not_an_independent_holdout"}
            marks = ",".join("?" for _ in case_ids)
            rows = db.execute(
                "SELECT * FROM rsi_test_cases_v1 WHERE case_id IN (" + marks + ")",
                tuple(case_ids),
            ).fetchall()
            other_experiments = db.execute(
                "SELECT experiment_id,test_case_ids_json FROM rsi_experiments_v1 "
                "WHERE experiment_id<>?",
                (experiment_id,),
            ).fetchall()

        by_id = {str(row["case_id"]): _case_record(row) for row in rows}
        if set(by_id) != set(str(x) for x in case_ids):
            return {"valid": False, "reason": "frozen_case_missing"}
        cases = [by_id[str(case_id)] for case_id in case_ids]
        if any(item.get("split") != experiment["test_split"] for item in cases):
            return {"valid": False, "reason": "split_mismatch"}
        if len({item.get("source_hash") for item in cases}) != len(cases):
            return {"valid": False, "reason": "duplicate_source_hash"}
        if len({_normalize_question(item.get("user_message")) for item in cases}) != len(cases):
            return {"valid": False, "reason": "duplicate_questions"}

        current_hash = _test_set_hash(cases)
        if current_hash != str(experiment["test_set_sha256"] or ""):
            return {"valid": False, "reason": "frozen_test_set_hash_mismatch"}

        current_ids = set(str(x) for x in case_ids)
        for other in other_experiments:
            try:
                other_ids = set(json.loads(other["test_case_ids_json"] or "[]"))
            except (TypeError, ValueError):
                continue
            if current_ids.intersection(other_ids):
                return {"valid": False, "reason": "holdout_case_reused"}

        for item in cases:
            valid, reason = self._verify_holdout_case(item)
            if not valid:
                return {"valid": False, "reason": reason, "case_id": item["case_id"]}

        return {
            "valid": True,
            "reason": "verified_independent_holdout",
            "test_split": experiment["test_split"],
            "case_count": len(cases),
            "test_case_ids": list(case_ids),
        }

    def publish(self, candidate_id: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate is None or candidate["status"] != "approved":
            raise ValueError("发布必须先通过盲评并由用户批准")
        payload = self._candidate_payload(candidate)
        if _sha(payload) != candidate["candidate_sha256"]:
            raise ValueError("候选策略指纹变化，禁止发布")
        latest = next((x for x in self.list_experiments(candidate_id) if x["status"] == "completed"), None)
        if latest is None or latest["result"].get("status") != "evaluated_pass":
            raise ValueError("发布前必须存在通过盲评门槛的最新实验")
        if latest["candidate_sha256"] != candidate["candidate_sha256"]:
            raise ValueError("候选内容与评估版本不一致，必须重新评估")
        holdout_check = self.validate_independent_holdout_experiment(
            latest["experiment_id"]
        )
        if not holdout_check.get("valid"):
            raise ValueError(
                "INDEPENDENT_HOLDOUT_INVALID: "
                + str(holdout_check.get("reason") or "unknown")
            )
        active_now = self.active_candidates()
        baseline_now = next((x for x in active_now if x["category"] == candidate["category"]), None)
        expected_baseline_sha = _sha({
            "active_strategy_set": sorted((x["candidate_id"], x["candidate_sha256"]) for x in active_now),
            "category_baseline": baseline_now["candidate_id"] if baseline_now else "none",
            "p3_evidence_sha256": _database_fingerprint(self.root / "data" / "superagent_evidence.db"),
            "p4_experience_sha256": _database_fingerprint(self.root / "data" / "superagent_experience.db"),
            "user_memory_sha256": _database_fingerprint(self.root / "data" / "user_memory.db"),
        })
        if expected_baseline_sha != latest["baseline_sha256"]:
            raise ValueError("评估基线或证据源已变化；必须重新运行 A/B 后才能发布")
        frozen_case_ids = json.loads(latest.get("test_case_ids_json") or "[]")
        if not isinstance(frozen_case_ids, list) or len(frozen_case_ids) < 3:
            raise ValueError("实验缺少冻结的测试案例 ID；禁止发布旧版或不完整实验")
        marks = ",".join("?" for _ in frozen_case_ids)
        with closing(self.connect()) as db:
            frozen_rows = db.execute(
                "SELECT * FROM rsi_test_cases_v1 WHERE case_id IN (" + marks + ")",
                tuple(frozen_case_ids),
            ).fetchall()
        by_id = {row["case_id"]: dict(row) for row in frozen_rows}
        if set(by_id) != set(frozen_case_ids):
            raise ValueError("实验使用的测试案例已缺失；禁止发布")
        frozen_cases = [_case_record(by_id[case_id]) for case_id in frozen_case_ids]
        current_test_hash = _test_set_hash(frozen_cases)
        if current_test_hash != latest["test_set_sha256"]:
            raise ValueError("实验冻结测试集内容或来源指纹已变化；必须重新运行 A/B 后才能发布")
        if latest["model_id"] != _model_identity():
            raise ValueError("模型配置已变化；必须重新运行 A/B 后才能发布")
        previous = next((x for x in active_now if x["category"] == candidate["category"]), None)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if previous:
                db.execute("UPDATE rsi_candidates_v1 SET status='superseded',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (previous["candidate_id"],))
            db.execute("UPDATE rsi_candidates_v1 SET status='active',previous_candidate_id=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (previous["candidate_id"] if previous else "", candidate_id))
            db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                       (candidate_id, "published", "approved", "active", _json({"previous_candidate_id": previous["candidate_id"] if previous else ""})))
            feedback_ids = candidate.get("source_feedback_ids", [])
            if feedback_ids:
                marks = ",".join("?" for _ in feedback_ids)
                db.execute(
                    f"UPDATE rsi_feedback_v1 SET status='resolved' WHERE feedback_id IN ({marks})",
                    tuple(feedback_ids),
                )
        return self.get_candidate(candidate_id) or {}

    def rollback(self, candidate_id: str, note: str = "") -> dict:
        candidate = self.get_candidate(candidate_id)
        if candidate is None or candidate["status"] != "active":
            raise ValueError("只能回滚当前 active 策略")
        previous_id = candidate.get("previous_candidate_id", "")
        previous = self.get_candidate(previous_id) if previous_id else None
        if previous and previous["status"] != "superseded":
            raise ValueError("上一个策略版本状态异常，禁止自动恢复")
        if previous:
            if _sha(self._candidate_payload(previous)) != previous["candidate_sha256"]:
                raise ValueError("上一个策略版本指纹异常，禁止自动恢复")
            with closing(self.connect()) as db:
                approved = db.execute("SELECT 1 FROM rsi_reviews_v1 WHERE candidate_id=? AND action='approve' LIMIT 1", (previous_id,)).fetchone()
                published = db.execute("SELECT 1 FROM rsi_events_v1 WHERE candidate_id=? AND action='published' LIMIT 1", (previous_id,)).fetchone()
                feedback_ids = previous["source_feedback_ids"]
                feedback_count = db.execute("SELECT COUNT(*) FROM rsi_feedback_v1 WHERE feedback_id IN (" + ",".join("?" for _ in feedback_ids) + ")", tuple(feedback_ids)).fetchone()[0] if feedback_ids else 0
            if not approved or not published or feedback_count != len(feedback_ids):
                raise ValueError("上一个策略版本缺少有效审批/来源反馈，禁止自动恢复")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE rsi_candidates_v1 SET status='rolled_back',review_note=?,updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?",
                       (_clip(note, 1000), candidate_id))
            if previous:
                db.execute("UPDATE rsi_candidates_v1 SET status='active',updated_at=CURRENT_TIMESTAMP WHERE candidate_id=?", (previous_id,))
            db.execute("INSERT INTO rsi_events_v1(candidate_id,action,previous_status,new_status,details_json) VALUES(?,?,?,?,?)",
                       (candidate_id, "rollback", "active", "rolled_back", _json({"restored_candidate_id": previous_id, "note": _clip(note, 1000)})))
            feedback_ids = candidate.get("source_feedback_ids", [])
            if feedback_ids:
                # Do not reopen a feedback item if another still-active
                # strategy already addresses the same source issue.
                active_feedback_ids = set()
                for row in db.execute(
                    "SELECT source_feedback_ids_json FROM rsi_candidates_v1 WHERE status='active'"
                ).fetchall():
                    try:
                        active_feedback_ids.update(
                            json.loads(row["source_feedback_ids_json"] or "[]")
                        )
                    except (ValueError, TypeError):
                        continue
                reopen_ids = [
                    feedback_id for feedback_id in feedback_ids
                    if feedback_id not in active_feedback_ids
                ]
                if reopen_ids:
                    marks = ",".join("?" for _ in reopen_ids)
                    db.execute(
                        f"UPDATE rsi_feedback_v1 SET status='open' WHERE feedback_id IN ({marks})",
                        tuple(reopen_ids),
                    )
        return {"rolled_back": self.get_candidate(candidate_id), "restored": self.get_candidate(previous_id) if previous else None}

    def blind_outputs_for_ui(self, experiment_id: str) -> list[dict]:
        return self.blind_outputs(experiment_id)


class ExistingBrainABRunner:
    """Runs both arms through the existing P2 Brain in an isolated temporary DB.

    Existing user session state, notes and practice reflections are read from a
    SQLite backup snapshot; the production user_memory.db is never opened for
    writes. Each arm receives a deep-loaded copy of the same source session.
    """

    def __init__(self, root: Path):
        from app.desktop.mentor_worker import _build_mentor, _catalog, _new_state
        from app.superagent.runtime import SuperagentRuntime
        self.root = root
        self.temp = tempfile.TemporaryDirectory(prefix="gm_p5_ab_")
        self.mentor = _build_mentor()
        self.catalog = _catalog()
        self._new_state = _new_state
        if not self.catalog:
            raise RuntimeError("没有可用的成长项目，无法运行真实 Brain A/B")
        self.program_id = next(iter(self.catalog))
        self.runtime = SuperagentRuntime(db_path=Path(self.temp.name) / "evaluation_engine.db")

    def _load_session(self, source_session_id: str, question: str):
        from app.memory.growth_store import GrowthMemoryStore
        from app.memory.practice_store import PracticeStore
        from app.agent.experience_learning import mentor_context as practice_context
        source_db = self.root / "data" / "user_memory.db"
        state = None
        notes: list[dict] = []
        if source_db.is_file():
            snapshot_path = Path(self.temp.name) / ("source_" + uuid.uuid4().hex + ".db")
            backup_sqlite(source_db, snapshot_path, timeout=10)
            memory = GrowthMemoryStore(snapshot_path)
            state, _revision = memory.load_session(source_session_id)
            notes = [
                {"category": note["category"], "text": note["content"]}
                for note in memory.list_notes(source_session_id, limit=5)
            ]
            practice = PracticeStore(snapshot_path)
            notes += practice.reflection_context(source_session_id, limit=6)
            notes += practice_context(source_session_id, question, practice)
        if state is None:
            state = self._new_state(self.program_id, "P5 非参数 RSI 离线对照评估", self.catalog)
        else:
            state = state.model_copy(deep=True)
        # P5_AB_SESSION_ISOLATION_V1
        # Keep task and retrieved notes; isolate fixed A/B cases.
        # Do not inherit interactive conversation history.
        state.history = []
        if hasattr(state, 'exploration'):
            state.exploration = type(state.exploration)()
        return state, notes

    def run(self, question: str, notes: list[dict], session_id: str, *, source_session_id: str = "my_growth") -> dict:
        state, source_notes = self._load_session(source_session_id, question)
        state.confirmed_notes = source_notes + list(notes)
        new_state, turn = self.runtime.mentor_turn(self.mentor, state, question, session_id=session_id)
        if turn.action == "system_error":
            trace = " | ".join(
                str(item)[:200]
                for item in list(
                    getattr(turn, "trace", []) or []
                )[-8:]
            )
            message = str(
                getattr(turn, "message", "") or ""
            )[:400]

            raise RuntimeError(
                "Brain returned system_error; "
                f"message={message}; trace={trace}"
            )

        return {"answer": turn.message, "action": turn.action, "trace": list(turn.trace)}

    def close(self):
        self.temp.cleanup()


def _model_identity() -> str:
    import os
    api_model = os.getenv("MODEL_NAME", "").strip()
    if api_model:
        return "api:" + api_model[:120]
    return "ollama:" + os.getenv("GROWTH_OLLAMA_MODEL", "gemma3:4b")[:120]


def _response_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("answer") or value.get("message") or json.dumps(value, ensure_ascii=False))
    return str(value)


def _run_case_arm(
    runner,
    question,
    notes,
    session_id,
    source_session_id,
):
    """Run one arm without aborting the complete experiment."""

    try:
        result = runner.run(
            question,
            notes,
            session_id,
            source_session_id=source_session_id,
        )

        if result is None:
            raise RuntimeError("Brain returned None")

        if isinstance(result, dict):
            if result.get("action") == "system_error":
                detail = (
                    result.get("answer")
                    or result.get("message")
                    or "Brain system_error"
                )
                raise RuntimeError(str(detail))

            answer = str(
                result.get("answer")
                or result.get("message")
                or ""
            )
        else:
            answer = _response_text(result)

        if not answer.strip():
            raise RuntimeError("Brain returned an empty answer")

        return result, None

    except Exception as exc:
        return (
            None,
            f"{type(exc).__name__}: {_clip(exc, 800)}",
        )


def _run_case_pair(
    runner,
    question,
    notes_x,
    notes_y,
    session_x,
    session_y,
    source_session_id,
):
    """
    Always attempt both arms.

    A failure in X must not prevent Y from running.
    Incomplete pairs are never submitted for blind scoring.
    """

    x_result, x_error = _run_case_arm(
        runner,
        question,
        notes_x,
        session_x,
        source_session_id,
    )

    y_result, y_error = _run_case_arm(
        runner,
        question,
        notes_y,
        session_y,
        source_session_id,
    )

    return {
        "x_result": x_result,
        "y_result": y_result,
        "x_error": x_error,
        "y_error": y_error,
    }



def _is_relevant(question: str, terms: list[str]) -> bool:
    folded = question.casefold()
    if not any(word.casefold() in folded for word in DECISION_WORDS):
        return False
    return any(str(term).casefold() in folded for term in terms)


def _strategy_note(candidate: dict) -> dict:
    return {
        "category": "nonparametric_rsi_strategy",
        "text": (
            "【已审核的非参数 RSI 策略提示】\n"
            f"类别：{CATEGORIES.get(candidate['category'], candidate['category'])}\n"
            f"策略名称：{candidate['name']}\n"
            f"适用触发词：{'、'.join(candidate['trigger_terms'])}\n"
            f"执行提示：{candidate['instruction']}\n"
            f"策略边界：{candidate['risk']}\n"
            "该内容是经独立评估和发布门控的回答策略提示，不是事实证据、模型能力证明、工具授权或外部项目执行许可。"
        ),
    }


def _common_context(root: Path, question: str, session_id: str) -> list[dict]:
    # A/B evaluation uses the experiment root and accepts missing context providers.
    return read_evidence_context(root, root / "data", session_id, question, best_effort=True)


def read_evidence_context(
    root: Path, data_dir: Path, session_id: str, question: str, *,
    max_cards: int = 4, max_patterns: int = 2, best_effort: bool = False,
) -> list[dict]:
    """Add accepted P3 evidence before P4 patterns validated against that evidence."""
    notes: list[dict] = []
    evidence_db = data_dir / "superagent_evidence.db"
    experience_db = data_dir / "superagent_experience.db"
    try:
        from app.superagent.evidence_bridge import mentor_context_from_db as p3_context
        notes += p3_context(evidence_db, session_id, question, root=root, max_cards=max_cards)
    except Exception:
        if not best_effort:
            raise
    try:
        from app.superagent.cross_project_learning import mentor_context_from_db as p4_context
        notes += p4_context(experience_db, evidence_db, session_id, question, root=root, max_patterns=max_patterns)
    except Exception:
        if not best_effort:
            raise
    return notes


@guard_write_methods(
    "add_feedback",
    "add_test_case",
    "create_candidate",
    "run_experiment",
    "score_blind_output",
    "review_candidate",
    "publish",
    "rollback",
)
class NonparametricRSIService:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / "superagent_rsi.db"
        self.store = NonparametricRSIStore(self.db_path)

    def status(self) -> dict:
        result = self.store.status()
        result["p4_experience_database_exists"] = (self.root / "data" / "superagent_experience.db").is_file()
        result["model_weight_changes"] = 0
        result["new_execution_permissions"] = 0
        result["active_overlay_scope"] = "existing Mentor confirmed_notes only"
        return result

    def snapshot(self) -> dict:
        return {"status": self.status(), "feedback": self.store.list_feedback(),
                "test_cases": self.store.list_cases(), "candidates": self.store.list_candidates(),
                "experiments": self.store.list_experiments()}

    def add_feedback(self, fields: dict) -> dict:
        return NonparametricRSIStore(self.db_path, create=True).add_feedback(fields)

    def add_test_case(self, fields: dict) -> dict:
        return NonparametricRSIStore(self.db_path, create=True).add_test_case(fields)

    def create_candidate(self, fields: dict) -> dict:
        return NonparametricRSIStore(self.db_path).create_candidate(fields)

    def run_experiment(self, candidate_id: str) -> dict:
        return NonparametricRSIStore(self.db_path).run_experiment(candidate_id)

    def blind_outputs(self, experiment_id: str) -> list[dict]:
        return self.store.blind_outputs_for_ui(experiment_id)

    def score_blind_output(self, experiment_id: str, case_id: str, scores_x: dict, scores_y: dict, note: str = "") -> dict:
        return NonparametricRSIStore(self.db_path).score_blind_output(experiment_id, case_id, scores_x, scores_y, note)

    def review_candidate(self, candidate_id: str, action: str, note: str = "") -> dict:
        return NonparametricRSIStore(self.db_path).review_candidate(candidate_id, action, note)

    def publish(self, candidate_id: str) -> dict:
        return NonparametricRSIStore(self.db_path).publish(candidate_id)

    def rollback(self, candidate_id: str, note: str = "") -> dict:
        return NonparametricRSIStore(self.db_path).rollback(candidate_id, note)


def mentor_context_from_db(db_path: str | Path, session_id: str, question: str, *, max_strategies: int = 3) -> list[dict]:
    """Read active, relevant, approved-and-published overlays; never creates a database."""
    try:
        if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
            return []
        if not isinstance(question, str) or not question.strip() or not 1 <= max_strategies <= 5:
            return []
        with _readonly(db_path) as db:
            if db is None:
                return []
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rsi_candidates_v1'").fetchone()
            if exists is None:
                return []
            rows = db.execute("SELECT * FROM rsi_candidates_v1 WHERE status IN ('active','superseded') ORDER BY updated_at DESC,rowid DESC LIMIT 100").fetchall()
            try:
                from app.superagent.p10_complete_delivery import select_p5_rollout_candidates
                rows = select_p5_rollout_candidates(rows, db_path, session_id, question)
            except Exception:
                rows = [row for row in rows if row["status"] == "active"]
            result = []
            for row in rows:
                item = dict(row)
                terms = json.loads(item["trigger_terms_json"])
                source_ids = json.loads(item["source_feedback_ids_json"])
                payload = {
                    "name": item["name"], "category": item["category"], "rationale": item["rationale"],
                    "instruction": item["instruction"], "trigger_terms": terms,
                    "expected_metric": item["expected_metric"], "risk": item["risk"],
                    "rollback_condition": item["rollback_condition"],
                    "source_feedback_ids": source_ids,
                }
                approved = db.execute("SELECT 1 FROM rsi_reviews_v1 WHERE candidate_id=? AND action='approve' LIMIT 1", (item["candidate_id"],)).fetchone()
                published = db.execute("SELECT 1 FROM rsi_events_v1 WHERE candidate_id=? AND action='published' LIMIT 1", (item["candidate_id"],)).fetchone()
                feedback_exists = db.execute("SELECT COUNT(*) FROM rsi_feedback_v1 WHERE feedback_id IN (" + ",".join("?" for _ in source_ids) + ")", tuple(source_ids)).fetchone()[0] if source_ids else 0
                if (not approved or not published or feedback_exists != len(source_ids)
                        or _sha(payload) != item["candidate_sha256"]):
                    continue
                if _is_relevant(question, terms):
                    item["trigger_terms"] = terms
                    result.append(_strategy_note(item))
                if len(result) >= max_strategies:
                    break
        return result
    except Exception:
        return []
