"""P1.3F.1: auditable, read-only professional reports derived from authorized work.

No specialist code execution, no medical conclusions, no project file access,
no model call and no modification of source projects. Source tickets must have
been executed with scoped authority by AutonomyEngine. Independent checking here
means contract/evidence consistency, NOT independent project-quality validation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import uuid
from contextlib import closing

from app.superagent.goal_planner import GoalPlanner
from app.superagent.project_semantics import VALID_STATES, STATE_FIELDS, NESTED_FIELDS, NESTED_KEYS, _stable_hash
from app.superagent.registry import load_projects

_PROJECT_TYPE_TASKS = {
    "research": "research_status_review",
    "engineering": "engineering_status_review",
    "learning": "learning_status_review",
}
MAX_AGE_NS = 24 * 3600 * 1_000_000_000
_MAX_ITEMS = 10


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _signal(e):
    """Only E.6's bounded evidence vocabulary is allowed in reports."""
    if not isinstance(e, dict):
        return None
    field, state, scope, source = (e.get("field"), e.get("state"),
                                   e.get("scope"), e.get("source"))
    valid_field = (isinstance(field, str) and
                   (field in STATE_FIELDS or
                    any(field == f"{group}.{key}" for group in NESTED_FIELDS
                        for key in NESTED_KEYS)))
    if (not valid_field or state not in VALID_STATES
        or scope not in ("current", "run_record")
        or not isinstance(source, str)
        or re.fullmatch(r"status:[a-f0-9]{12}", source) is None):
        return None
    return {"field": field, "state": state, "scope": scope, "source": source}


def _project_state(evidence):
    current = [s["state"] for s in evidence if s["scope"] == "current"]
    runs = [s["state"] for s in evidence if s["scope"] == "run_record"]
    return current, runs


def project_task_kind(project_id):
    """Resolve report type from the live project registry, not a hard-coded project list."""
    project = next((item for item in load_projects() if item["id"] == project_id), None)
    if project is None:
        raise ValueError(f"未注册项目：{project_id}")
    if project["role"] == "cognition":
        return "practice_state_review"
    project_type = project.get("project_type", "general")
    return _PROJECT_TYPE_TASKS.get(project_type, "project_status_review")


def specialist_adapter(project_id, snapshot):
    """Pure deterministic adapter for any registered project."""
    kind = project_task_kind(project_id)
    evidence = []
    if isinstance(snapshot, dict):
        for entry in snapshot.get("evidence", [])[:64]:
            e = _signal(entry)
            if e is not None:
                evidence.append(e)
    current, runs = _project_state(evidence)
    critical = {"FAILED", "ERROR", "TIMEOUT", "BLOCKED_PHYSICAL_QC", "QC_FAILED", "BLOCKED"}
    review = {"REVIEW_REQUIRED", "NEEDS_REVIEW", "QC_PENDING"}
    if any(x in critical for x in current):
        assessment, suggestion = "current_blocked", "核对原运行证据与 QC；不能据此自动修复"
    elif any(x in review for x in current):
        assessment, suggestion = "current_review", "核对当前复核要求与原始证据"
    elif any(x in critical for x in runs):
        assessment, suggestion = "historical_run_issue", "先确认失败是否仍影响当前运行"
    elif any(x in review for x in runs):
        assessment, suggestion = "historical_run_review", "核实历史单次运行的复核需求"
    elif evidence:
        assessment, suggestion = "reported_state_only", "状态已记录，但交付物尚未独立验证"
    elif (kind == "practice_state_review" and isinstance(snapshot, dict)
          and isinstance(snapshot.get("practice"), dict)
          and snapshot["practice"].get("provenance") == "original_practice_store_aggregate"):
        assessment, suggestion = "practice_aggregate_only", "等待用户真实反馈；不得推断固定优势"
    else:
        assessment, suggestion = "insufficient_evidence", "缺少可识别的专业状态证据，保持未知"
    return {"kind": kind, "project_id": project_id,
            "assessment": assessment, "suggestion": suggestion,
            "signals": evidence, "signal_count": len(evidence),
            "project_outcome_verified": False, "safe_action": "report_only"}


def independent_check(report, snapshot, fresh, source_ticket):
    """Independent cross-check against the stored observation and source ticket.

    This verifies traceability/consistency, not real-world task success.
    """
    if (not isinstance(source_ticket, dict)
        or source_ticket.get("state") != "ready"
        or source_ticket.get("capability") != "project.inspect"
        or not source_ticket.get("result_exists")):
        return {"verdict": "rejected", "reason": "缺少已完成且合法的只读工单证据",
                "independent_project_outcome": False}
    try:
        expected_kind = project_task_kind(source_ticket.get("project_id", ""))
    except ValueError:
        return {"verdict": "rejected", "reason": "来源项目已不在当前注册表中",
                "independent_project_outcome": False}
    if (report.get("project_id") != source_ticket.get("project_id")
        or report.get("kind") != expected_kind
        or report.get("safe_action") != "report_only"
        or report.get("project_outcome_verified") is not False):
        return {"verdict": "rejected", "reason": "报告超出项目或授权契约",
                "independent_project_outcome": False}
    if not fresh:
        return {"verdict": "insufficient_evidence", "reason": "状态快照缺失或超过24小时",
                "independent_project_outcome": False}
    expected = specialist_adapter(source_ticket["project_id"], snapshot)
    if _digest(expected) != _digest(report):
        return {"verdict": "rejected", "reason": "专业报告与原始结构化快照不一致",
                "independent_project_outcome": False}
    if (not expected["signals"] and expected["assessment"] != "practice_aggregate_only"):
        return {"verdict": "insufficient_evidence", "reason": "没有可核对的专业状态信号",
                "independent_project_outcome": False}
    return {"verdict": "contract_consistent", "reason": "来源、权限、时效与报告字段一致；未验证业务成效",
            "independent_project_outcome": False}


class ProfessionalTaskEngine(GoalPlanner):
    def __init__(self, db_path=None):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS professional_reports_v1 (
                    id TEXT PRIMARY KEY,
                    source_ticket_id TEXT NOT NULL UNIQUE,
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    source_fingerprint TEXT NOT NULL,
                    sampled_ns INTEGER NOT NULL,
                    contract_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    evaluation_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE UNIQUE INDEX IF NOT EXISTS professional_unique_evidence_v1
                    ON professional_reports_v1(project_id, source_fingerprint);
                CREATE TABLE IF NOT EXISTS professional_report_sources_v1 (
                    ticket_id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS professional_report_events_v1 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def _eligible_rows(self, db, limit):
        """Never escalate an old ticket into new project access."""
        return db.execute("""
            SELECT t.id,t.project_id,t.state,t.capability,t.mandate_json,t.result_json,
                   m.id AS mandate_id,m.status AS mandate_status,m.expires_at,
                   m.project_id AS mandate_project,m.capability AS mandate_capability
            FROM tickets t
            JOIN autonomy_ticket_mandates_v1 a ON a.ticket_id=t.id
            JOIN autonomy_mandates_v1 m ON m.id=a.mandate_id
            LEFT JOIN professional_report_sources_v1 p ON p.ticket_id=t.id
            WHERE t.state='ready' AND t.capability='project.inspect'
                  AND m.status='active' AND m.expires_at > ?
                  AND p.ticket_id IS NULL
            ORDER BY t.updated_at,t.id LIMIT ?
        """, (int(time.time()), limit)).fetchall()

    @staticmethod
    def _authorized(row):
        try:
            mandate = json.loads(row["mandate_json"])
            result = json.loads(row["result_json"])
        except (TypeError, ValueError):
            return False
        try:
            project_task_kind(row["project_id"])
            registered = True
        except ValueError:
            registered = False
        return bool(
            registered
            and row["project_id"] == row["mandate_project"]
            and row["capability"] == row["mandate_capability"]
            and mandate.get("project_id") == row["project_id"]
            and mandate.get("capability") == "project.inspect"
            and mandate.get("read_only") is True
            and mandate.get("executor") == "project_registry_inspector"
            and mandate.get("autonomy_mandate_id") == row["mandate_id"]
            and mandate.get("policy_version") == 1
            and isinstance(result, dict) and result.get("exists") is True
        )

    def _derive(self, db, row):
        snapshot_row = db.execute(
            "SELECT fingerprint,report_json,sampled_ns FROM semantic_project_current_v1 "
            "WHERE project_id=?", (row["project_id"],)).fetchone()
        sampled_ns = int(snapshot_row["sampled_ns"]) if snapshot_row else 0
        now_ns = time.time_ns()
        fresh = bool(snapshot_row and 0 <= now_ns - sampled_ns <= MAX_AGE_NS)
        snapshot = None
        if fresh:
            try:
                candidate = json.loads(snapshot_row["report_json"])
                if (isinstance(candidate, dict) and
                    candidate.get("project_id") == row["project_id"] and
                    _stable_hash(candidate) == snapshot_row["fingerprint"]):
                    snapshot = candidate
                else:
                    fresh = False
            except (ValueError, TypeError):
                fresh = False
        # The E.6 cache can itself be old/unverified; do not claim measured outcomes.
        report = specialist_adapter(row["project_id"], snapshot)
        ticket_summary = {"state": row["state"], "capability": row["capability"],
                          "project_id": row["project_id"], "result_exists": True}
        check = independent_check(report, snapshot, fresh, ticket_summary)
        return report, check, snapshot_row["fingerprint"] if snapshot is not None else "", sampled_ns

    def sweep(self, limit=5):
        """Process already-authorized completed inspections, never launch a new one.

        At most limit records per call. UNIQUE(source_ticket_id) ensures idempotence.
        """
        if type(limit) is not int or not 1 <= limit <= _MAX_ITEMS:
            raise ValueError("limit must be 1..10")
        made = []
        deduplicated = 0
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for row in self._eligible_rows(db, limit):
                if not self._authorized(row):
                    continue
                report, evaluation, fingerprint, sampled_ns = self._derive(db, row)
                existing = db.execute(
                    "SELECT id FROM professional_reports_v1 WHERE project_id=? "
                    "AND source_fingerprint=?", (row["project_id"], fingerprint)
                ).fetchone()
                if existing is not None:
                    db.execute("INSERT INTO professional_report_sources_v1(ticket_id,report_id) "
                               "VALUES (?,?)", (row["id"], existing["id"]))
                    deduplicated += 1
                    continue
                record_id = uuid.uuid4().hex
                contract = {"schema_version": 1, "task_type": report["kind"],
                            "project_id": row["project_id"], "source_ticket_id": row["id"],
                            "capability": "project.inspect", "input_source": "E6_cached_semantic_snapshot",
                            "source_fingerprint": fingerprint, "sampled_ns": sampled_ns,
                            "constraints": ["read_only", "no_external_project_access",
                                            "no_code_changes", "no_model_claims"],
                            "acceptance": "contract_consistent_or_explicit_insufficient_evidence"}
                db.execute(
                    "INSERT INTO professional_reports_v1 "
                    "(id,source_ticket_id,project_id,kind,source_fingerprint,sampled_ns,"
                    "contract_json,result_json,evaluation_json) VALUES(?,?,?,?,?,?,?,?,?)",
                    (record_id, row["id"], row["project_id"], report["kind"],
                     fingerprint, sampled_ns, json.dumps(contract, ensure_ascii=False),
                     json.dumps(report, ensure_ascii=False),
                     json.dumps(evaluation, ensure_ascii=False)),
                )
                db.execute(
                    "INSERT INTO professional_report_sources_v1(ticket_id,report_id) VALUES (?,?)",
                    (row["id"], record_id),
                )
                db.execute(
                    "INSERT INTO professional_report_events_v1(report_id,event,detail) "
                    "VALUES(?,?,?)",
                    (record_id, "evaluated", evaluation["verdict"]),
                )
                made.append({"report_id": record_id, "ticket_id": row["id"],
                             "project_id": row["project_id"], "verdict": evaluation["verdict"]})
        return {"new_reports": made, "count": len(made),
                "deduplicated_sources": deduplicated, "new_tickets": 0,
                "authorization_uses_consumed": 0, "mode": "previously_authorized_reports_only"}

    def dashboard(self):
        with closing(self._connect()) as db:
            reports = []
            for row in db.execute(
                "SELECT id,source_ticket_id,project_id,kind,sampled_ns,contract_json,result_json,"
                "evaluation_json,created_at FROM professional_reports_v1 "
                "ORDER BY rowid DESC LIMIT 40"
            ):
                item = dict(row)
                item["source_ticket_count"] = db.execute(
                    "SELECT COUNT(*) FROM professional_report_sources_v1 WHERE report_id=?",
                    (item["id"],)
                ).fetchone()[0]
                item["contract"] = json.loads(item.pop("contract_json"))
                item["report"] = json.loads(item.pop("result_json"))
                item["evaluation"] = json.loads(item.pop("evaluation_json"))
                reports.append(item)
        return {"reports": reports, "count": len(reports),
                "notice": "独立核对仅验证契约/来源一致性，不证明专业任务结果正确。",
                "new_tickets": 0, "mode": "report_only"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("sweep", "status"))
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    engine = ProfessionalTaskEngine()
    result = engine.sweep(args.limit) if args.action == "sweep" else engine.dashboard()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
