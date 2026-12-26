# ADAPTIVE_LEARNING_ROUTER_PHASE_1
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid

from app.superagent.strategy_categories import P5_CATEGORY
from app.core.value_codec import (
    sha256_text as _sha,
    strict_canonical_json as _json,
    truncate_text as _clip,
    utc_iso_seconds as _now,
)
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


VALID_ISSUES = set(P5_CATEGORY)
MODEL_BEHAVIOR_ISSUES = {"relevance", "actionability", "calibration", "safety_scope"}
SOURCE_GAP_TERMS = (
    "知识库缺少", "资料库缺少", "未导入", "没有原文", "缺少原始资料",
    "缺少来源", "检索不到原文", "没有检索到资料", "not indexed",
    "missing source", "source is missing", "not in the knowledge base",
)
SQL_MEMORY_TERMS = (
    "记住", "记忆", "偏好", "我希望", "我不希望", "我喜欢", "我不喜欢",
    "以后", "长期目标", "我的目标", "我的习惯", "不要再", "以后请",
    "remember", "my preference", "my goal", "i prefer", "don't forget",
)
ARCHITECTURE_TERMS = (
    "langgraph", "orchestration", "agent graph", "multi-agent", "runtime",
    "database migration", "database schema", "tool routing", "dispatcher",
    "工作流图", "多智能体", "多agent", "编排", "节点", "路由机制",
    "状态管理", "数据库迁移", "模块集成", "调度器", "安装器",
)
SECRET_PATTERN = re.compile(
    r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"Bearer\s+[A-Za-z0-9._-]{20,}|password\s*[:=])",
    re.IGNORECASE,
)


class AdaptiveLearningRouter:
    """Routes evaluated failures to existing RAG, P5, P6 or P7 capabilities.

    It writes only routing/audit records and explicitly curated P6 samples to the
    existing data/superagent_engine.db. It does not create a new database,
    re-index Chroma, train models, or modify P7 architecture.
    """

    def __init__(self, root: str | Path, *, db_path: str | Path | None = None):
        self.root = Path(root).expanduser().resolve()
        self.db_path = Path(db_path).expanduser().resolve() if db_path else (
            self.root / "data" / "superagent_engine.db"
        )
        if not self.db_path.is_file():
            raise FileNotFoundError(
                f"现有 Superagent 数据库不存在，拒绝创建第二个数据库：{self.db_path}"
            )
        self._ensure_schema()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def _ensure_schema(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS adaptive_learning_routes_v1 (
                    decision_id TEXT PRIMARY KEY,
                    source_hash TEXT NOT NULL UNIQUE,
                    question_hash TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    issue_category TEXT NOT NULL,
                    severity INTEGER NOT NULL,
                    route TEXT NOT NULL,
                    p5_category TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL,
                    rationale TEXT NOT NULL,
                    status TEXT NOT NULL,
                    linked_target_type TEXT NOT NULL DEFAULT '',
                    linked_target_id TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS adaptive_learning_route_issue_v1
                    ON adaptive_learning_routes_v1(issue_category, created_at);
                CREATE INDEX IF NOT EXISTS adaptive_learning_route_status_v1
                    ON adaptive_learning_routes_v1(status, created_at);

                CREATE TABLE IF NOT EXISTS adaptive_learning_outcomes_v1 (
                    outcome_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    metric_before REAL,
                    metric_after REAL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(decision_id)
                        REFERENCES adaptive_learning_routes_v1(decision_id)
                );
                CREATE INDEX IF NOT EXISTS adaptive_learning_outcome_decision_v1
                    ON adaptive_learning_outcomes_v1(decision_id, created_at);

                CREATE TABLE IF NOT EXISTS adaptive_learning_p6_samples_v1 (
                    sample_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL DEFAULT '',
                    instruction TEXT NOT NULL,
                    input_text TEXT NOT NULL DEFAULT '',
                    output_text TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    source_group TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    digest TEXT NOT NULL UNIQUE,
                    review_status TEXT NOT NULL,
                    actor_attribution TEXT NOT NULL,
                    privacy_reviewed INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS adaptive_learning_p6_group_v1
                    ON adaptive_learning_p6_samples_v1(source_group, review_status);
                """
            )

    def _recent_issue_history(self, issue_category: str, days: int = 30) -> dict[str, int]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with closing(self.connect()) as db:
            row = db.execute(
                """
                SELECT COUNT(*) AS total,
                       COUNT(DISTINCT question_hash) AS distinct_questions,
                       COUNT(DISTINCT session_id) AS distinct_sessions
                FROM adaptive_learning_routes_v1
                WHERE issue_category=? AND created_at>=?
                """,
                (issue_category, cutoff),
            ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "distinct_questions": int(row["distinct_questions"] or 0),
            "distinct_sessions": int(row["distinct_sessions"] or 0),
        }

    def _p5_failure_count(self, issue_category: str) -> int:
        with closing(self.connect()) as db:
            row = db.execute(
                """
                SELECT COUNT(*) AS n
                FROM adaptive_learning_outcomes_v1 o
                JOIN adaptive_learning_routes_v1 r ON r.decision_id=o.decision_id
                WHERE r.route='p5_strategy'
                  AND r.issue_category=?
                  AND o.outcome IN ('no_change','regressed')
                """,
                (issue_category,),
            ).fetchone()
        return int(row["n"] or 0)

    def _route_success_rate(self, route: str) -> float | None:
        with closing(self.connect()) as db:
            row = db.execute(
                """
                SELECT
                    SUM(CASE WHEN o.outcome='improved' THEN 1 ELSE 0 END) AS improved,
                    SUM(CASE WHEN o.outcome='regressed' THEN 1 ELSE 0 END) AS regressed
                FROM adaptive_learning_outcomes_v1 o
                JOIN adaptive_learning_routes_v1 r ON r.decision_id=o.decision_id
                WHERE r.route=?
                """,
                (route,),
            ).fetchone()
        improved = int(row["improved"] or 0)
        regressed = int(row["regressed"] or 0)
        total = improved + regressed
        if total == 0:
            return None
        # Beta(1,1) smoothing prevents a tiny sample from dominating routing.
        return round((improved + 1) / (total + 2), 4)

    def route_feedback(
        self,
        *,
        session_id: str,
        question: str,
        answer: str,
        feedback: dict,
        source_ref: str,
        project_id: str = "growthmentor",
    ) -> dict[str, Any]:
        if not isinstance(feedback, dict):
            raise ValueError("feedback 必须是对象")
        issue = str(feedback.get("issue_category") or "").strip()
        if issue not in VALID_ISSUES:
            raise ValueError(f"不支持的反馈类别：{issue}")
        if type(feedback.get("severity")) is not int or not 1 <= feedback["severity"] <= 5:
            raise ValueError("severity 必须为 1 到 5 的整数")
        question = _clip(question, 4000)
        answer = _clip(answer, 6000)
        session_id = _clip(session_id, 64) or "my_growth"
        project_id = _clip(project_id, 100) or "growthmentor"
        source_ref = _clip(source_ref, 300)
        if len(question) < 4 or len(answer) < 4 or len(source_ref) < 4:
            raise ValueError("question、answer 和 source_ref 不能为空")
        question_hash = _sha(question.casefold())
        source_hash = _sha("|".join((source_ref, session_id, question_hash, _sha(answer))))
        with closing(self.connect()) as db:
            existing = db.execute(
                "SELECT * FROM adaptive_learning_routes_v1 WHERE source_hash=?",
                (source_hash,),
            ).fetchone()
        if existing:
            return self._decision_dict(existing, duplicate=True)

        history = self._recent_issue_history(issue)
        history["p5_failures"] = self._p5_failure_count(issue)
        observation = _clip(feedback.get("observation") or feedback.get("reason"), 2000)
        expected = _clip(feedback.get("expected_behavior"), 1200)
        actual = _clip(feedback.get("actual_behavior") or answer, 1200)
        evidence_text = " ".join((observation, expected, actual)).casefold()
        question_text = question.casefold()
        sql_memory_signal = (
            issue == "memory"
            and any(term.casefold() in (question_text + " " + evidence_text) for term in SQL_MEMORY_TERMS)
        )
        missing_source = (
            issue in {"retrieval", "grounding"}
            and any(term.casefold() in (evidence_text + " " + question_text) for term in SOURCE_GAP_TERMS)
        )
        architecture_signal = any(term.casefold() in evidence_text for term in ARCHITECTURE_TERMS)
        repeated = history["total"] + 1

        if missing_source:
            route = "rag_source_review"
            p5_category = ""
            confidence = 0.95
            status = "awaiting_source_review"
            rationale = (
                "反馈明确指向原始资料缺失或未入索引。复用现有 "
                "growthmentor_source_chunks_v1；先核验来源，再决定是否调用既有索引脚本。"
            )
        elif sql_memory_signal:
            route = "sql_memory_review"
            p5_category = ""
            confidence = 0.92
            status = "awaiting_memory_review"
            rationale = (
                "反馈涉及用户长期偏好、目标或明确记忆要求。应进入既有 user_memory.db 的结构化记忆审核，"
                "不写入 Chroma，也不自动覆盖用户记忆。"
            )
        elif architecture_signal and (feedback["severity"] >= 4 or repeated >= 3):
            route = "p7_architecture_review"
            p5_category = ""
            confidence = 0.90
            status = "awaiting_architecture_review"
            rationale = (
                "问题涉及运行时、编排、状态、工具路由或数据库集成。只生成架构审查请求，"
                "不自动创建候选、不修改代码、不热切换架构。"
            )
        elif (
            issue in MODEL_BEHAVIOR_ISSUES
            and repeated >= 8
            and history["distinct_questions"] >= 7
            and history["p5_failures"] >= 2
            and feedback["severity"] >= 4
        ):
            route = "p6_parameter_candidate"
            p5_category = ""
            confidence = 0.84
            status = "awaiting_human_curation"
            rationale = (
                "同类模型行为缺陷已跨多个不同问题重复出现，且 P5 策略实验至少两次未改善。"
                "进入 P6 样本整理队列；模型评估器生成的期望答案不能直接作为训练标签，"
                "必须由用户修正并完成隐私审核。"
            )
        else:
            route = "p5_strategy"
            p5_category = P5_CATEGORY[issue]
            confidence = 0.78
            status = "pending_p5_feedback"
            rationale = (
                f"当前证据更适合更新已有 P5 策略层（{p5_category}），"
                "先用现有策略实验验证，不直接修改模型参数。"
            )

        payload = {
            "observation": observation,
            "expected_behavior": expected,
            "actual_behavior": actual,
            "reason": _clip(feedback.get("reason"), 1200),
            "history": history,
            "repeated_count_including_current": repeated,
            "question_hash": question_hash,
        }
        decision_id = "route_" + uuid.uuid4().hex[:20]
        now = _now()
        with closing(self.connect()) as db, db:
            db.execute(
                """
                INSERT INTO adaptive_learning_routes_v1(
                    decision_id,source_hash,question_hash,session_id,project_id,source_ref,
                    issue_category,severity,route,p5_category,confidence,rationale,status,
                    payload_json,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    decision_id, source_hash, question_hash, session_id, project_id, source_ref,
                    issue, feedback["severity"], route, p5_category, confidence, rationale,
                    status, _json(payload), now, now,
                ),
            )
            row = db.execute(
                "SELECT * FROM adaptive_learning_routes_v1 WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
        return self._decision_dict(row)

    @staticmethod
    def _decision_dict(row: sqlite3.Row | dict, duplicate: bool = False) -> dict[str, Any]:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json") or "{}")
        item["duplicate"] = bool(duplicate)
        return item

    def link_target(
        self, decision_id: str, target_type: str, target_id: str, *, status: str = "linked"
    ) -> dict[str, Any]:
        if target_type not in {"p5_feedback", "p5_candidate", "p6_dataset", "p7_candidate", "rag_source"}:
            raise ValueError("不支持的目标类型")
        if not decision_id or not target_id:
            raise ValueError("decision_id 和 target_id 必须填写")
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                """
                UPDATE adaptive_learning_routes_v1
                SET linked_target_type=?,linked_target_id=?,status=?,updated_at=?
                WHERE decision_id=?
                """,
                (target_type, _clip(target_id, 200), _clip(status, 80), _now(), decision_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("路由决策不存在")
            row = db.execute(
                "SELECT * FROM adaptive_learning_routes_v1 WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
        return self._decision_dict(row)

    def record_outcome(
        self,
        decision_id: str,
        outcome: str,
        *,
        metric_before: float | None = None,
        metric_after: float | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        if outcome not in {"improved", "no_change", "regressed"}:
            raise ValueError("outcome 仅允许 improved/no_change/regressed")
        with closing(self.connect()) as db, db:
            exists = db.execute(
                "SELECT route FROM adaptive_learning_routes_v1 WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
            if exists is None:
                raise ValueError("路由决策不存在")
            outcome_id = "out_" + uuid.uuid4().hex[:20]
            db.execute(
                """
                INSERT INTO adaptive_learning_outcomes_v1(
                    outcome_id,decision_id,outcome,metric_before,metric_after,note,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    outcome_id, decision_id, outcome, metric_before, metric_after,
                    _clip(note, 1200), _now(),
                ),
            )
            db.execute(
                "UPDATE adaptive_learning_routes_v1 SET status='outcome_recorded',updated_at=? WHERE decision_id=?",
                (_now(), decision_id),
            )
        return {
            "outcome_id": outcome_id,
            "decision_id": decision_id,
            "outcome": outcome,
            "route_success_rate": self._route_success_rate(str(exists["route"])),
        }

    def add_p6_sample(
        self,
        *,
        instruction: str,
        output: str,
        source_ref: str,
        source_group: str,
        project_id: str,
        input_text: str = "",
        decision_id: str = "",
        review_status: str = "",
        actor_attribution: str = "",
        privacy_reviewed: bool = False,
    ) -> dict[str, Any]:
        instruction = _clip(instruction, 4000)
        output = _clip(output, 6000)
        input_text = _clip(input_text, 3000)
        source_ref = _clip(source_ref, 300)
        source_group = _clip(source_group, 200)
        project_id = _clip(project_id, 100)
        if min(len(instruction), len(output), len(source_ref), len(source_group), len(project_id)) < 4:
            raise ValueError("instruction/output/source_ref/source_group/project_id 均必须填写")
        if len(input_text) < 10:
            raise ValueError("input_text 必须包含至少 10 个字符的已核验来源证据或任务上下文")
        placeholders = ("在此粘贴", "此处填写", "由用户本人修正", "目标回答。")
        if any(token in input_text or token in output for token in placeholders):
            raise ValueError("样本仍包含模板占位文字；请替换为真实证据和本人修正答案")
        if review_status != "accepted" or actor_attribution != "user" or privacy_reviewed is not True:
            raise PermissionError(
                "P6 样本必须由用户确认：review_status=accepted、actor_attribution=user、privacy_reviewed=true"
            )
        combined = "\n".join((instruction, input_text, output))
        if SECRET_PATTERN.search(combined):
            raise ValueError("样本疑似包含 API Key、访问令牌或密码，拒绝进入训练集")
        if decision_id:
            with closing(self.connect()) as db:
                decision = db.execute(
                    "SELECT route FROM adaptive_learning_routes_v1 WHERE decision_id=?",
                    (decision_id,),
                ).fetchone()
            if decision is None or decision["route"] != "p6_parameter_candidate":
                raise ValueError("decision_id 必须指向一个 P6 参数候选路由")
        digest = _sha(_json({
            "instruction": instruction, "input": input_text, "output": output,
            "source_ref": source_ref, "source_group": source_group,
            "project_id": project_id,
        }))
        sample_id = "p6s_" + uuid.uuid4().hex[:20]
        with closing(self.connect()) as db, db:
            existing = db.execute(
                "SELECT sample_id FROM adaptive_learning_p6_samples_v1 WHERE digest=?",
                (digest,),
            ).fetchone()
            if existing:
                return {"sample_id": existing["sample_id"], "status": "duplicate"}
            db.execute(
                """
                INSERT INTO adaptive_learning_p6_samples_v1(
                    sample_id,decision_id,instruction,input_text,output_text,source_ref,
                    source_group,project_id,digest,review_status,actor_attribution,
                    privacy_reviewed,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sample_id, decision_id, instruction, input_text, output, source_ref,
                    source_group, project_id, digest, review_status, actor_attribution,
                    1, _now(),
                ),
            )
        return {"sample_id": sample_id, "status": "accepted_for_curation", "digest": digest}

    def _p6_split_counts(self, rows: list[dict]) -> dict[str, int]:
        groups = sorted(
            {str(row["source_group"]) for row in rows},
            key=lambda value: hashlib.sha256(value.encode("utf-8")).hexdigest(),
        )
        if len(groups) < 5:
            raise ValueError(f"P6 训练至少需要 5 个独立 source_group；当前 {len(groups)} 个")
        train_n = max(3, int(len(groups) * 0.6))
        val_n = max(1, int(len(groups) * 0.2))
        train_groups = set(groups[:train_n])
        val_groups = set(groups[train_n:train_n + val_n])
        counts = {"train": 0, "validation": 0, "test": 0}
        for row in rows:
            if row["source_group"] in train_groups:
                counts["train"] += 1
            elif row["source_group"] in val_groups:
                counts["validation"] += 1
            else:
                counts["test"] += 1
        return counts

    def export_p6_dataset(self) -> dict[str, Any]:
        with closing(self.connect()) as db:
            rows = [
                dict(row) for row in db.execute(
                    """
                    SELECT instruction,input_text,output_text,source_ref,source_group,project_id,
                           review_status,actor_attribution,privacy_reviewed,digest
                    FROM adaptive_learning_p6_samples_v1
                    WHERE review_status='accepted' AND actor_attribution='user' AND privacy_reviewed=1
                    ORDER BY created_at,sample_id
                    """
                )
            ]
        if len(rows) < 30:
            raise ValueError(f"P6 数据集至少需要 30 条审核通过的样本；当前 {len(rows)} 条")
        split_counts = self._p6_split_counts(rows)
        if split_counts["train"] < 20 or split_counts["validation"] < 5 or split_counts["test"] < 5:
            raise ValueError(
                f"按 source_group 隔离切分后样本不足：{split_counts}；请增加独立来源和样本"
            )
        output_dir = self.root / "artifacts" / "parameter_rsi" / "curated"
        output_dir.mkdir(parents=True, exist_ok=True)
        dataset_digest = _sha(_json([row["digest"] for row in rows]))
        target = output_dir / f"adaptive_learning_{dataset_digest[:12]}.jsonl"
        temp = target.with_suffix(".jsonl.tmp")
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                record = {
                    "instruction": row["instruction"],
                    "input": row["input_text"],
                    "output": row["output_text"],
                    "source_ref": row["source_ref"],
                    "source_group": row["source_group"],
                    "project_id": row["project_id"],
                    "review_status": row["review_status"],
                    "actor_attribution": row["actor_attribution"],
                    "privacy_reviewed": bool(row["privacy_reviewed"]),
                }
                handle.write(_json(record) + "\n")
        temp.replace(target)
        return {
            "path": str(target),
            "records": len(rows),
            "source_groups": len({row["source_group"] for row in rows}),
            "split_counts": split_counts,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "p6_database_created": (self.root / "data" / "superagent_parameter_rsi.db").exists(),
            "next_step": "在现有 P6 面板导入该 JSONL；再登记本地 HF 模型并创建训练计划。导出不会启动训练。",
        }

    def status(self) -> dict[str, Any]:
        with closing(self.connect()) as db:
            counts = {
                str(row["route"]): int(row["n"])
                for row in db.execute(
                    "SELECT route,COUNT(*) AS n FROM adaptive_learning_routes_v1 GROUP BY route"
                )
            }
            recent = int(db.execute(
                "SELECT COUNT(*) FROM adaptive_learning_routes_v1 WHERE created_at>=?",
                ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec="seconds"),),
            ).fetchone()[0])
            samples = dict(db.execute(
                """
                SELECT COUNT(*) AS n,COUNT(DISTINCT source_group) AS groups
                FROM adaptive_learning_p6_samples_v1
                WHERE review_status='accepted' AND actor_attribution='user' AND privacy_reviewed=1
                """
            ).fetchone())
            p6_group_rows = [
                dict(row) for row in db.execute(
                    """
                    SELECT source_group FROM adaptive_learning_p6_samples_v1
                    WHERE review_status='accepted' AND actor_attribution='user' AND privacy_reviewed=1
                    ORDER BY source_group,created_at,sample_id
                    """
                )
            ]
            outcome_rows = db.execute(
                """
                SELECT r.route,
                       SUM(CASE WHEN o.outcome='improved' THEN 1 ELSE 0 END) AS improved,
                       SUM(CASE WHEN o.outcome='regressed' THEN 1 ELSE 0 END) AS regressed,
                       COUNT(o.outcome_id) AS total
                FROM adaptive_learning_routes_v1 r
                LEFT JOIN adaptive_learning_outcomes_v1 o ON o.decision_id=r.decision_id
                GROUP BY r.route
                """
            ).fetchall()
        route_performance = {}
        for row in outcome_rows:
            total_signal = int(row["improved"] or 0) + int(row["regressed"] or 0)
            route_performance[row["route"]] = {
                "improved": int(row["improved"] or 0),
                "regressed": int(row["regressed"] or 0),
                "total_outcomes": int(row["total"] or 0),
                "smoothed_success_rate": (
                    round((int(row["improved"] or 0) + 1) / (total_signal + 2), 4)
                    if total_signal else None
                ),
            }
        p6_split_counts = {"train": 0, "validation": 0, "test": 0}
        p6_export_ready = False
        if int(samples["n"] or 0) < 30:
            p6_block_reason = f"样本不足：{int(samples['n'] or 0)}/30"
        elif int(samples["groups"] or 0) < 5:
            p6_block_reason = f"独立来源组不足：{int(samples['groups'] or 0)}/5"
        else:
            try:
                p6_split_counts = self._p6_split_counts(p6_group_rows)
                p6_export_ready = (
                    p6_split_counts["train"] >= 20
                    and p6_split_counts["validation"] >= 5
                    and p6_split_counts["test"] >= 5
                )
                p6_block_reason = "" if p6_export_ready else (
                    f"来源隔离切分不足：{p6_split_counts}"
                )
            except ValueError as exc:
                p6_block_reason = str(exc)
        return {
            "database": str(self.db_path),
            "database_reused": True,
            "recent_30d_decisions": recent,
            "route_counts": counts,
            "route_performance": route_performance,
            "p6_samples": int(samples["n"] or 0),
            "p6_source_groups": int(samples["groups"] or 0),
            "p6_split_counts": p6_split_counts,
            "p6_export_ready": p6_export_ready,
            "p6_export_block_reason": p6_block_reason,
            "rag_collection_reused": "growthmentor_source_chunks_v1",
            "automatic_training": False,
            "automatic_sql_memory_write": False,
            "automatic_p7_architecture_change": False,
            "automatic_rag_reindex": False,
        }

    def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        with closing(self.connect()) as db:
            rows = db.execute(
                """
                SELECT * FROM adaptive_learning_routes_v1
                ORDER BY created_at DESC,rowid DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._decision_dict(row) for row in rows]
