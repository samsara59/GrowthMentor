"""P1.3E.7: explicit human goals + provenance-limited operational evidence.

This is a deterministic evidence-to-action *proposal* planner, not an LLM
and not an executor. Does not read mentor conversation, review, DICOM or papers.
No task execution, mandate creation, notifications or project writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import uuid
from contextlib import closing

from app.superagent.project_semantics import ProjectSemanticEngine
from app.superagent.registry import load_projects

_GOAL_TITLE = re.compile(r"^[^\x00-\x1f\x7f]{5,160}$")
# This map is a recommendation *category*, not permission to execute it.
_ACTIONS = {
    "blocked": ("核对当前阻断的原始证据并提出恢复方案", "verify_failure_evidence", "inspect"),
    "review": ("核对需人工复核的原始证据", "verify_review_evidence", "inspect"),
    "run_issue": ("定位历史单次运行失败；先确认是否影响当前项目", "inspect_run_evidence", "inspect"),
    "run_review": ("核对历史单次运行的复核需求", "inspect_run_evidence", "inspect"),
    "practice_active": ("等待真实实践反馈，不据此判断个人优势", "wait_for_real_feedback", "observe"),
    "completed": ("核对交付物是否独立通过评估", "verify_deliverables", "inspect"),
    "run_completed": ("核对单次运行交付物，不推断整个项目完成", "verify_deliverables", "inspect"),
    "in_progress": ("继续观察进度，暂不打扰", "continue_observing", "observe"),
    "practice_metadata": ("等待更多可靠实践证据", "continue_observing", "observe"),
    "unknown": ("缺少可识别状态，等待专业适配器提供证据", "provide_machine_readable_status", "evidence_gap"),
    "unavailable": ("项目路径暂不可核验，检查注册信息", "check_registered_path", "evidence_gap"),
    "stale": ("状态快照超过 24 小时，请重新采集，暂不推断当前情况", "refresh_semantic_evidence", "evidence_gap"),
}


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _project_ids():
    return {p["id"] for p in load_projects()}


def decide(goal, report):
    """Return operationally grounded candidate action, never a value claim.

    Goal importance comes ONLY from confirmed input. Severity is an operational
    triage measure. The numeric value is a sorting heuristic, not model quality.
    """
    state = report.get("state", "unknown") if report else "unknown"
    if state not in _ACTIONS:
        state = "unknown"
    description, action, kind = _ACTIONS[state]
    evidence = report.get("evidence", []) if report else []
    practice = report.get("practice") if report else None
    structured = bool(evidence)
    has_current = any(e.get("scope") == "current" for e in evidence)
    has_run_record = any(e.get("scope") == "run_record" for e in evidence)
    contextual = bool(practice and practice.get("provenance") == "original_practice_store_aggregate")
    source_kind = ("structured_status" if structured else
                   "practice_aggregate" if contextual else "missing")
    # A project's status file is a source claim, not an independent verification.
    if state in {"blocked", "review", "completed", "in_progress"} and not has_current:
        state = "unknown"
        description, action, kind = _ACTIONS[state]
    if state in {"run_issue", "run_review", "run_completed"} and not has_run_record:
        state = "unknown"
        description, action, kind = _ACTIONS[state]
    if state in {"practice_active", "practice_metadata"} and not contextual:
        state = "unknown"
        description, action, kind = _ACTIONS[state]
    operational = {"blocked": 30, "review": 24, "run_issue": 16,
                   "run_review": 13, "completed": 12, "run_completed": 9,
                   "in_progress": 6, "practice_active": 3,
                   "practice_metadata": 1, "unknown": 0, "unavailable": 0, "stale": 0}
    # Missing evidence is NOT an urgent task merely because a goal matters.
    if kind == "evidence_gap":
        score, level = 0, "证据不足"
    elif kind == "observe":
        score, level = 0, "安静观察"
    else:
        score = int(goal["importance"]) * 10 + operational[state]
        level = "优先核对" if state in {"blocked", "review"} else "候选核对"
    return {
        "goal_id": goal["id"], "project_id": goal["project_id"],
        "goal_title": goal["title"], "importance": int(goal["importance"]),
        "state": state, "source_kind": source_kind,
        "source_verified": False, "action": action, "suggestion": description,
        "level": level, "score": score, "mode": kind,
        "execution_allowed": False, "attention_required": False,
        "rationale": ("目标权重来自你手动确认；事件严重程度来自结构化运维状态。"
                      "两者仅用于候选排序；数据未被独立核验。"),
    }


class GoalPlanner(ProjectSemanticEngine):
    def __init__(self, db_path=None):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS explicit_goals_v1 (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    importance INTEGER NOT NULL CHECK(importance BETWEEN 1 AND 5),
                    state TEXT NOT NULL CHECK(state IN ('active','paused')),
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS goal_plan_current_v1 (
                    goal_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    sequence INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS goal_plan_history_v1 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL,
                    state TEXT NOT NULL,
                    level TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(goal_id, sequence)
                );
            """)

    def goals(self):
        with closing(self._connect()) as db:
            return [dict(r) for r in db.execute(
                "SELECT id,project_id,title,importance,state,revision,created_at,updated_at "
                "FROM explicit_goals_v1 ORDER BY created_at,id")]

    def add_goal(self, project_id, title, importance, confirmation):
        if project_id not in _project_ids():
            raise ValueError("目标必须绑定已登记项目")
        if not isinstance(title, str) or not _GOAL_TITLE.fullmatch(title.strip()):
            raise ValueError("目标标题需要 5–160 个非控制字符")
        if type(importance) is not int or not 1 <= importance <= 5:
            raise ValueError("目标重要程度必须为 1–5 的整数")
        if confirmation != "CONFIRM GOAL":
            raise PermissionError("用户尚未明确确认该长期目标")
        clean = title.strip()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM explicit_goals_v1 WHERE state='active'").fetchone()[0] >= 24:
                raise ValueError("已达 24 个活跃目标；请先暂停低优先级目标")
            duplicate = db.execute(
                "SELECT id FROM explicit_goals_v1 WHERE project_id=? AND title=? AND state='active'",
                (project_id, clean)).fetchone()
            if duplicate:
                raise ValueError("同项目下已存在相同的活跃目标")
            goal_id = uuid.uuid4().hex
            db.execute("INSERT INTO explicit_goals_v1(id,project_id,title,importance,state) "
                       "VALUES(?,?,?,?,'active')", (goal_id, project_id, clean, importance))
        return {"goal_id": goal_id, "state": "active", "project_id": project_id}

    def set_state(self, goal_id, state):
        if state not in ("active", "paused"):
            raise ValueError("目标状态仅允许 active 或 paused")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            found = db.execute("SELECT project_id FROM explicit_goals_v1 WHERE id=?", (goal_id,)).fetchone()
            if found is None:
                raise ValueError("目标不存在")
            if state == "active" and found["project_id"] not in _project_ids():
                raise ValueError("项目未登记，无法恢复目标")
            db.execute("UPDATE explicit_goals_v1 SET state=?,revision=revision+1,"
                       "updated_at=CURRENT_TIMESTAMP WHERE id=? AND state!=?", (state, goal_id, state))
        return {"goal_id": goal_id, "state": state}

    def plan(self):
        # Use already sampled evidence; DO NOT rescan files and invent changes.
        semantic = {x["project_id"]: x for x in self.semantic_dashboard()["current"]}
        # Cached evidence can become old while the desktop is closed.
        with closing(self._connect()) as db:
            sampled = {r["project_id"]: int(r["sampled_ns"]) for r in db.execute(
                "SELECT project_id,sampled_ns FROM semantic_project_current_v1")}
        now_ns = time.time_ns()
        max_age_ns = 24 * 3600 * 1_000_000_000
        records = []
        updated = 0
        for goal in self.goals():
            if goal["state"] != "active":
                continue
            report = semantic.get(goal["project_id"])
            sampled_ns = sampled.get(goal["project_id"])
            if report is not None and (sampled_ns is None or
                                       sampled_ns > now_ns or
                                       now_ns - sampled_ns > max_age_ns):
                # Do not promote a possibly obsolete failure to current priority.
                report = {"project_id": goal["project_id"], "state": "stale",
                          "evidence": [], "practice": None}
            proposal = decide(goal, report)
            # Stable input: no timestamps, raw paths, patient/case details or text from source files.
            fingerprint = _fingerprint({"goal_id": goal["id"], "revision": goal["revision"],
                                        "state": proposal["state"], "source_kind": proposal["source_kind"],
                                        "action": proposal["action"], "score": proposal["score"],
                                        "semantic_evidence": [
                                            (e.get("source"), e.get("field"), e.get("state"))
                                            for e in (report or {}).get("evidence", [])],
                                        "practice": (report or {}).get("practice")})
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute("SELECT fingerprint,sequence FROM goal_plan_current_v1 "
                                      "WHERE goal_id=?", (goal["id"],)).fetchone()
                if previous is None or previous["fingerprint"] != fingerprint:
                    sequence = previous["sequence"] + 1 if previous else 0
                    db.execute("INSERT INTO goal_plan_current_v1(goal_id,fingerprint,result_json,sequence) "
                               "VALUES(?,?,?,?) ON CONFLICT(goal_id) DO UPDATE SET "
                               "fingerprint=excluded.fingerprint,result_json=excluded.result_json,"
                               "sequence=excluded.sequence,updated_at=CURRENT_TIMESTAMP",
                               (goal["id"], fingerprint, json.dumps(proposal, ensure_ascii=False), sequence))
                    if previous is not None:
                        db.execute("INSERT INTO goal_plan_history_v1(goal_id,sequence,fingerprint,state,level) "
                                   "VALUES(?,?,?,?,?)", (goal["id"], sequence, fingerprint,
                                                      proposal["state"], proposal["level"]))
                    updated += 1
            records.append(proposal)
        records.sort(key=lambda x: (-x["score"], -x["importance"], x["project_id"], x["goal_id"]))
        return {"goals": self.goals(), "proposals": records, "changed_plans": updated,
                "mode": "proposals_only", "execution_count": 0, "human_attention_count": 0,
                "notice": "重要程度是用户确认的偏好；分数仅为运维证据排序，不代表长期效益或模型质量。"}

    def status(self):
        with closing(self._connect()) as db:
            results = [json.loads(row["result_json"]) for row in db.execute(
                "SELECT c.result_json FROM goal_plan_current_v1 c "
                "JOIN explicit_goals_v1 g ON g.id=c.goal_id WHERE g.state='active'")]
            history_count = db.execute("SELECT COUNT(*) FROM goal_plan_history_v1").fetchone()[0]
        return {"goals": self.goals(), "proposals": sorted(
            results, key=lambda x: (-x["score"], -x["importance"], x["project_id"])),
                "history_count": history_count, "mode": "proposals_only"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("plan", "status", "add", "pause", "resume"))
    parser.add_argument("--project", default="")
    parser.add_argument("--title", default="")
    parser.add_argument("--importance", type=int, default=3)
    parser.add_argument("--confirmation", default="")
    parser.add_argument("--goal-id", default="")
    args = parser.parse_args()
    engine = GoalPlanner()
    if args.operation == "plan":
        result = engine.plan()
    elif args.operation == "status":
        result = engine.status()
    elif args.operation == "add":
        result = engine.add_goal(args.project, args.title, args.importance, args.confirmation)
    else:
        result = engine.set_state(args.goal_id, "paused" if args.operation == "pause" else "active")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
