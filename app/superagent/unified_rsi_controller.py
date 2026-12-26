"""P10 unified RSI controller: routes evidence to existing P5/P6/P7 engines.

The controller does not create a second Brain or duplicate the three evolution
engines. It records orchestration metadata in the existing superagent_engine.db.
P5 may run a bounded observation cycle only after an explicit user action.
P6 training and P7 architecture review remain separate, explicitly gated actions.
"""
from __future__ import annotations
from app.core.sqlite_utils import readonly_sqlite
from app.signoff_mode import guard_write_methods

import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from app.superagent.unified_data_center import UnifiedDataCenter, _json

@guard_write_methods(
    "record_candidate",
    "review_candidate",
    "run_cycle",
)
class UnifiedRSIController:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.data_center = UnifiedDataCenter(self.root)
        self.db_path = self.data_center.db_path
        self.policy_path = self.root / "config" / "rsi_autonomy_policy.json"

    def _connect(self):
        if not self.db_path.is_file():
            raise FileNotFoundError("GrowthMentor 主数据库不存在")
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _ensure_schema(self, db):
        self.data_center._ensure_schema(db)

    def _policy(self):
        if not self.policy_path.is_file():
            return {}
        return json.loads(self.policy_path.read_text(encoding="utf-8-sig"))

    def status(self) -> dict[str, Any]:
        policy = self._policy()
        result = {
            "data_center": self.data_center.status(),
            "policy_exists": self.policy_path.is_file(),
            "human_approval_required": (
                bool(policy.get("require_human_approval", True))
                or not bool(policy.get("auto_publish_low_risk_overlays", False))
            ),
            "automatic_publication_allowed": (
                bool(policy.get("auto_publish_low_risk_overlays", False))
                and not bool(policy.get("require_human_approval", True))
            ),
            "parameter_training_automatic": False,
            "architecture_hot_swap_allowed": False,
            "last_runs": [],
        }
        if self.db_path.is_file():
            with closing(self._connect()) as db:
                tables = {r["name"] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )}
                if "gm_rsi_runs_v1" in tables:
                    result["last_runs"] = [dict(r) for r in db.execute(
                        "SELECT run_id,trigger_type,status,diagnosis_json,cycle_json,created_at "
                        "FROM gm_rsi_runs_v1 ORDER BY created_at DESC LIMIT 10"
                    )]
                    for row in result["last_runs"]:
                        row["diagnosis"] = json.loads(row.pop("diagnosis_json"))
                        row["cycle"] = json.loads(row.pop("cycle_json"))
        return result

    def diagnose(self, *, limit: int = 200) -> dict[str, Any]:
        if not self.db_path.is_file():
            return {"level": "L0", "route": "no_evidence", "reason": "主数据库不存在"}
        with closing(self._connect()) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_runs_v1'"
            ).fetchone()
            if not exists:
                return {"level": "L0", "route": "no_evidence", "reason": "尚无 Brain 运行轨迹"}
            rows = [dict(r) for r in db.execute(
                "SELECT run_id,session_id,project_id,route,action,outcome,error_type,created_at "
                "FROM brain_runs_v1 ORDER BY created_at DESC,rowid DESC LIMIT ?",
                (max(1, min(int(limit), 1000)),)
            )]
        failures = [r for r in rows if r.get("outcome") in {"failed", "safe_stop"}
                    or r.get("error_type") or r.get("action") == "system_error"]
        feedback = []
        p5_path = self.root / "data" / "superagent_rsi.db"
        if p5_path.is_file():
            try:
                with readonly_sqlite(p5_path, timeout=5) as p5db:
                    table = p5db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rsi_feedback_v1'"
                    ).fetchone()
                    if table:
                        feedback = [dict(r) for r in p5db.execute(
                            "SELECT feedback_id,session_id,issue_category,severity,status,source_ref,created_at "
                            "FROM rsi_feedback_v1 WHERE status IN ('open','reviewed','accepted') "
                            "ORDER BY created_at DESC LIMIT 200"
                        )]
            except sqlite3.Error:
                feedback = []
        if not failures and not feedback:
            return {
                "level": "L0", "route": "no_action",
                "reason": "最近的 Brain 轨迹和用户反馈中没有可归因的问题；不为进化而制造问题。",
                "observed_runs": len(rows), "failure_count": 0, "feedback_count": 0,
                "evidence": [], "feedback_evidence": [],
            }
        groups = {}
        for item in failures:
            key = (item.get("error_type") or "unknown_error", item.get("route") or "unknown_route")
            groups.setdefault(key, []).append(item)
        feedback_groups = {}
        for item in feedback:
            feedback_groups.setdefault(str(item.get("issue_category") or "unknown_issue"), []).append(item)
        strongest_key, strongest = max(groups.items(), key=lambda kv: len(kv[1])) if groups else (("none", "none"), [])
        strongest_feedback_key, strongest_feedback = max(
            feedback_groups.items(), key=lambda kv: len(kv[1])
        ) if feedback_groups else ("none", [])
        projects = {str(x.get("project_id") or "unknown") for x in failures}
        routes = {str(x.get("route") or "unknown") for x in failures}
        sessions = {str(x.get("session_id") or "unknown") for x in strongest}
        feedback_sessions = {str(x.get("session_id") or "unknown") for x in strongest_feedback}
        if len(failures) >= 5 and len(projects) >= 2 and len(routes) >= 2:
            level, route = "L3", "architecture_review_candidate"
            reason = "多个项目和多个路由出现重复失败，建议检查系统级调度/架构；只生成候选，不自动改架构。"
        elif (len(strongest) >= 3 and len(sessions) >= 2) or (
            len(strongest_feedback) >= 3 and len(feedback_sessions) >= 2
        ):
            level, route = "L2", "capability_improvement_candidate"
            reason = "同类运行失败或用户反馈跨多个会话重复出现，建议改进共享能力、策略、记忆或检索。"
        else:
            level, route = "L1", "task_improvement_candidate"
            reason = "存在可定位的单任务失败或反馈，优先改进当前任务策略，不升级为架构问题。"
        return {
            "level": level, "route": route, "reason": reason,
            "observed_runs": len(rows), "failure_count": len(failures),
            "feedback_count": len(feedback),
            "dominant_error": strongest_key[0], "dominant_route": strongest_key[1],
            "dominant_feedback_category": strongest_feedback_key,
            "project_count": len(projects), "route_count": len(routes),
            "session_count": len(sessions), "feedback_session_count": len(feedback_sessions),
            "evidence": failures[:20],
            "feedback_evidence": feedback[:20],
            "guardrail": "归因结果是待验证假设；不自动写入个人优势，不自动训练模型，不自动修改架构。",
        }

    def record_candidate(self, *, level: str, target_layer: str,
                         source_refs: list[str], rationale: str) -> dict[str, Any]:
        if level not in {"L1", "L2", "L3"}:
            raise ValueError("level 只能是 L1/L2/L3")
        if target_layer not in {"memory", "strategy", "parameter", "architecture", "data_pipeline"}:
            raise ValueError("未知进化目标")
        if not source_refs or len(source_refs) > 100:
            raise ValueError("候选必须关联 1–100 条来源证据")
        if len(str(rationale).strip()) < 12:
            raise ValueError("改进理由至少 12 个字符")
        candidate_id = "gm_evo_" + uuid.uuid4().hex[:18]
        with closing(self._connect()) as db, db:
            self._ensure_schema(db)
            db.execute(
                "INSERT INTO gm_rsi_candidates_v1(candidate_id,level,target_layer,source_refs_json,rationale,status) "
                "VALUES(?,?,?,?,?,'draft')",
                (candidate_id, level, target_layer, _json(source_refs), str(rationale)[:2000]),
            )
        return {"candidate_id": candidate_id, "level": level,
                "target_layer": target_layer, "status": "draft",
                "requires_human_approval": True}

    def review_candidate(self, candidate_id: str, *, action: str,
                         reviewer: str, reason: str, confirmation: str) -> dict[str, Any]:
        if action not in {"approve_for_existing_engine", "reject"}:
            raise ValueError("审核动作无效")
        if confirmation != f"REVIEW {candidate_id}":
            raise PermissionError("需要明确输入候选审核确认短语")
        if len(reason.strip()) < 12:
            raise ValueError("审核理由至少 12 个字符")
        if not reviewer.strip():
            raise ValueError("reviewer 不能为空")
        decision_id = "decision_" + uuid.uuid4().hex[:16]
        with closing(self._connect()) as db, db:
            self._ensure_schema(db)
            row = db.execute(
                "SELECT status FROM gm_rsi_candidates_v1 WHERE candidate_id=?",
                (candidate_id,),
            ).fetchone()
            if row is None or row["status"] not in {"draft", "awaiting_review"}:
                raise ValueError("候选不存在或已审核")
            status = "approved_for_existing_engine" if action == "approve_for_existing_engine" else "rejected"
            db.execute("UPDATE gm_rsi_candidates_v1 SET status=? WHERE candidate_id=?",
                       (status, candidate_id))
            db.execute(
                "INSERT INTO gm_rsi_decisions_v1(decision_id,candidate_id,action,reviewer,reason) "
                "VALUES(?,?,?,?,?)",
                (decision_id, candidate_id, action, reviewer.strip()[:100], reason.strip()[:2000]),
            )
        return {"decision_id": decision_id, "candidate_id": candidate_id, "status": status}

    def run_cycle(self, *, execute_autonomous_p5: bool = True) -> dict[str, Any]:
        """Explicitly run data sync + diagnosis + existing bounded P5 observation cycle."""
        policy = self._policy()
        if execute_autonomous_p5:
            import os
            if os.getenv("GROWTHMENTOR_P8_SIGNOFF_MODE", "").strip() == "1":
                raise PermissionError("P8 signoff 模式禁止运行自主 RSI 周期。")
        sync = self.data_center.sync()
        diagnosis = self.diagnose()
        cycle: dict[str, Any] = {"status": "not_requested"}
        if execute_autonomous_p5:
            policy = self._policy()
            if policy.get("auto_run_ab", True) and not policy.get("auto_judge_ab", True):
                cycle = {"status": "blocked", "reason": "独立评估未启用"}
            else:
                try:
                    from app.rsi.autonomous_engine import AutonomousRSIService
                    service = AutonomousRSIService(self.root)
                    cycle = service.run_cycle()
                except Exception as exc:
                    cycle = {"status": "error", "error_type": type(exc).__name__,
                             "error": str(exc)[:500]}
        run_id = "gm_rsi_run_" + uuid.uuid4().hex[:18]
        status = "completed" if cycle.get("status") not in {"error", "blocked"} else cycle["status"]
        with closing(self._connect()) as db, db:
            self._ensure_schema(db)
            db.execute(
                "INSERT INTO gm_rsi_runs_v1(run_id,trigger_type,status,diagnosis_json,cycle_json) "
                "VALUES(?,?,?,?,?)",
                (run_id, "manual_gui_or_cli", status, _json(diagnosis),
                 _json({"data_sync": sync, "autonomous_p5": cycle})),
            )
        return {"run_id": run_id, "status": status,
                "data_sync": sync, "diagnosis": diagnosis, "autonomous_p5": cycle}
