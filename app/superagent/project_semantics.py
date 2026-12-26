"""P1.3E.6: bounded, source-grounded, read-only professional project sensors.

No LLM, patient frames, research document contents, shell commands or project writes.
Status evidence is limited to a fixed schema and controlled status vocabulary.
Observations are persisted in existing governance SQLite for replay/deduplication.
"""
from __future__ import annotations

from app.core.sqlite_utils import readonly_sqlite
import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from app.superagent.project_events import ProjectEventEngine
from app.superagent.registry import ROOT, load_projects, resolve_project_path

MAX_STATUS_BYTES = 128 * 1024
MAX_STATUS_FILES = 16
VALID_STATES = frozenset({
    "NEW", "CREATED", "PENDING", "QUEUED", "WAITING", "READY", "STARTED", "RUNNING",
    "IN_PROGRESS", "DISCOVERED", "SELECTED", "PREPARED", "SEGMENTED", "TEMPORAL_READY",
    "QC_READY", "QC_PENDING", "QC_PASSED", "QC_FAILED", "REVIEW_REQUIRED", "NEEDS_REVIEW",
    "BLOCKED", "BLOCKED_PHYSICAL_QC", "FAILED", "ERROR", "TIMEOUT", "CANCELLED",
    "COMPLETED", "COMPLETE", "SUCCESS", "SUCCEEDED", "DONE", "PASSED", "SKIPPED",
    "DRAFT", "WRITING", "REVIEW", "REVISION", "SUBMITTED", "ACCEPTED", "REJECTED",
    "DISCOVERING", "EVALUATING", "TRAINING", "EVALUATED", "ROLLED_BACK", "NO_CHANGE",
    "PROPOSED", "ACTIVE", "ABORTED", "INTERRUPTED", "STOPPED", "UNAVAILABLE",
})
# Do not read arbitrary JSON values. In particular: names, prompts, paths,
# image data, medical case details and research content must never be persisted.
STATE_FIELDS = (
    "status", "state", "stage", "phase", "workflow_status", "qc_status",
    "mllm_status", "flow_status", "temporal_status", "segmentation_status",
    "review_status", "evaluation_status", "run_status",
)
NESTED_FIELDS = ("workflow", "stages", "nodes", "pipeline", "results")
NESTED_KEYS = (
    "discovery", "selection", "preparation", "segmentation", "temporal", "flow", "qc",
    "qc_workflow", "mllm", "evaluation", "experiment", "training", "writing", "review",
)
CRITICAL = frozenset({"FAILED", "ERROR", "TIMEOUT", "QC_FAILED", "BLOCKED_PHYSICAL_QC", "BLOCKED", "INTERRUPTED"})
REVIEW = frozenset({"REVIEW_REQUIRED", "NEEDS_REVIEW", "QC_PENDING"})
DONE = frozenset({"COMPLETED", "COMPLETE", "SUCCESS", "SUCCEEDED", "DONE", "PASSED", "QC_PASSED", "EVALUATED"})


def _stable_hash(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _state(value):
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper().replace("-", "_").replace(" ", "_")
    return normalized if normalized in VALID_STATES else None


def _extract_statuses(obj):
    """Only a small, fixed set of state indicators; no free-form contents."""
    if not isinstance(obj, dict):
        return []
    found = []
    for key in STATE_FIELDS:
        normalized = _state(obj.get(key))
        if normalized:
            found.append({"field": key, "state": normalized})
    for group in NESTED_FIELDS:
        nested = obj.get(group)
        if not isinstance(nested, dict):
            continue
        for key in NESTED_KEYS:
            entry = nested.get(key)
            normalized = _state(entry)
            if normalized is None and isinstance(entry, dict):
                normalized = next((_state(entry.get(k)) for k in ("status", "state")
                                   if _state(entry.get(k))), None)
            if normalized:
                found.append({"field": group + "." + key, "state": normalized})
    # Dedup and hard-cap; keep values easy to audit.
    return list({(x["field"], x["state"]): x for x in found}.values())[:24]


def _status_candidates(folder: Path, project_id: str):
    candidates = [folder / item for item in (
        "status.json", "artifacts/status.json", "outputs/status.json",
    )]
    # Generic, bounded shallow layouts. Only whitelisted status fields are read;
    # project identity is never used to special-case one named practice project.
    for stem in ("outputs", "runs"):
        base = folder / stem
        if base.is_dir() and not base.is_symlink():
            try:
                child_dirs = sorted(
                    (p for p in base.iterdir() if p.is_dir() and not p.is_symlink()),
                    key=lambda p: p.name,
                )[:MAX_STATUS_FILES]
            except OSError:
                child_dirs = []
            candidates.extend(child / "status.json" for child in child_dirs)
    # Labels never expose case identifiers in a monitored path.
    return candidates[:MAX_STATUS_FILES]


def _read_status(folder, project_id):
    evidence = []
    seen = set()
    for path in _status_candidates(folder, project_id):
        if path in seen:
            continue
        seen.add(path)
        try:
            if path.is_symlink() or any(p.is_symlink() for p in path.parents if p != folder and folder in p.parents):
                continue
            if not path.is_file() or not path.resolve().is_relative_to(folder):
                continue
            if path.stat().st_size > MAX_STATUS_BYTES:
                continue
            with path.open("rb") as stream:
                data = stream.read(MAX_STATUS_BYTES + 1)
            if len(data) > MAX_STATUS_BYTES:
                continue
            parsed = json.loads(data.decode("utf-8-sig"))
            statuses = _extract_statuses(parsed)
            if statuses:
                # Run-specific status is evidence about an individual run, not
                # necessarily the CURRENT overall project state.
                source_scope = ("current" if path in (
                    folder / "status.json", folder / "artifacts/status.json",
                    folder / "outputs/status.json") else "run_record")
                file_id = hashlib.sha256(str(path.relative_to(folder)).encode("utf-8")).hexdigest()[:12]
                for item in statuses:
                    evidence.append({"source": "status:" + file_id,
                                     "scope": source_scope, **item})
        except (OSError, ValueError, UnicodeError, TypeError, json.JSONDecodeError):
            # Partial file writes or malformed JSON are not evidence of failure.
            continue
    return sorted(evidence, key=lambda v: (v["source"], v["field"], v["state"]))[:64]


def _practice_counts(folder):
    """Read only aggregate counts from original GrowthMentor memory, never user text."""
    database = folder / "data" / "user_memory.db"
    if not database.is_file() or database.is_symlink():
        return None
    try:
        with readonly_sqlite(database, timeout=1.5, row_factory=None) as db:
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
                "('adaptive_practice_plans_v1','adaptive_practice_logs_v1')"
            )}
            if "adaptive_practice_plans_v1" not in tables:
                return None
            statuses = {"proposed": 0, "active": 0, "completed": 0, "cancelled": 0}
            for status, count in db.execute(
                "SELECT status,COUNT(*) FROM adaptive_practice_plans_v1 GROUP BY status"
            ):
                if status in statuses:
                    statuses[status] = int(count)
            logs = int(db.execute(
                "SELECT COUNT(*) FROM adaptive_practice_logs_v1"
            ).fetchone()[0]) if "adaptive_practice_logs_v1" in tables else 0
            return {"plans": statuses, "feedback_count": logs,
                    "provenance": "original_practice_store_aggregate"}
    except (sqlite3.Error, OSError, ValueError):
        return None


def classify(project_id, evidence, practice):
    """Deterministic operational triage; NOT an LLM's long-term value judgement."""
    current = [x for x in evidence if x.get("scope") == "current"]
    run_only = bool(evidence) and not current
    states = {x["state"] for x in (current if current else evidence)}
    if run_only and states & CRITICAL:
        return ("run_issue", "中", "某次运行记录出现失败或 QC 阻断；不能据此判定整个项目当前失败。",
                "inspect_run_evidence")
    if run_only and states & REVIEW:
        return ("run_review", "中", "某次运行记录要求复核；应核实对应运行和当前项目状态。",
                "inspect_run_evidence")
    if states & CRITICAL:
        return ("blocked", "高", "存在明确失败或阻断状态；需要查看该项目的原始运行证据。",
                "inspect_failure_evidence")
    if states & REVIEW:
        return ("review", "高", "项目状态明确要求复核；先核实证据与授权边界。",
                "verify_review_evidence")
    if practice is not None and practice["plans"]["active"]:
        return ("practice_active", "中", "存在正在执行的成长实践；等待真实反馈，不推断固定优势。",
                "wait_for_real_feedback")
    if states & DONE:
        return ("run_completed" if run_only else "completed", "低",
                "存在运行记录的完成状态；未独立验证交付质量。" if run_only
                else "存在完成状态记录；未独立验证交付质量。",
                "verify_deliverables")
    if states:
        return ("in_progress", "低", "观察到结构化工作状态，尚不足以判断结果质量。",
                "continue_observing")
    if practice is not None:
        return ("practice_metadata", "低", "只有真实实践记录的数量信息，缺少独立项目评估。",
                "continue_observing")
    return ("unknown", "未知", "没有发现可识别的业务状态文件；不根据目录或文件名推断进度。",
            "provide_machine_readable_status")


def observe_project(project):
    project_id = project["id"]
    folder, _, resolution_issue = resolve_project_path(project, root=ROOT)
    if resolution_issue is not None or folder is None or not folder.is_dir():
        return {"project_id": project_id, "exists": False, "state": "unavailable",
                "priority": "未知", "reason": "注册项目目录不存在。", "next_action": "check_registered_path",
                "evidence": [], "practice": None, "verified": False}
    evidence = _read_status(folder, project_id)
    practice = _practice_counts(folder) if project.get("role") == "cognition" else None
    integration = None
    if project.get("integration") == "scholar_rsi_readonly":
        from app.superagent.scholar_rsi_readonly import inspect_scholar_project
        integration = inspect_scholar_project(folder)
    state, priority, reason, next_action = classify(project_id, evidence, practice)
    return {"project_id": project_id, "exists": True, "state": state,
            "priority": priority, "reason": reason, "next_action": next_action,
            "evidence": evidence, "practice": practice, "integration": integration,
            "verified": False}


class ProjectSemanticEngine(ProjectEventEngine):
    def __init__(self, db_path=None):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS semantic_project_current_v1 (
                    project_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    sampled_ns INTEGER NOT NULL,
                    sequence INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS semantic_project_changes_v1 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL,
                    previous_fingerprint TEXT,
                    state TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(project_id, sequence)
                );
            """)

    def scan_one_semantic(self, project):
        # Never trust caller-supplied paths; load registered project identity.
        registered = self._project(project["id"])
        sampled_ns = time.time_ns()
        report = observe_project(registered)
        fingerprint = _stable_hash(report)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT fingerprint,sampled_ns,sequence FROM semantic_project_current_v1 WHERE project_id=?",
                (registered["id"],),
            ).fetchone()
            if previous is not None and previous["sampled_ns"] > sampled_ns:
                return {"project_id": registered["id"], "status": "stale", "report": None}
            if previous and previous["fingerprint"] == fingerprint:
                db.execute("UPDATE semantic_project_current_v1 SET sampled_ns=?,"
                           "updated_at=CURRENT_TIMESTAMP WHERE project_id=?",
                           (sampled_ns, registered["id"]))
                return {"project_id": registered["id"], "status": "unchanged", "report": report}
            status = "baseline" if previous is None else "changed"
            if previous:
                db.execute(
                    "INSERT OR IGNORE INTO semantic_project_changes_v1 "
                    "(project_id,sequence,fingerprint,previous_fingerprint,state,priority) "
                    "VALUES (?,?,?,?,?,?)",
                    (registered["id"], previous["sequence"] + 1, fingerprint,
                     previous["fingerprint"], report["state"], report["priority"]),
                )
            db.execute(
                "INSERT INTO semantic_project_current_v1 "
                "(project_id,fingerprint,report_json,sampled_ns,sequence) VALUES (?,?,?,?,?) "
                "ON CONFLICT(project_id) DO UPDATE SET fingerprint=excluded.fingerprint,"
                "report_json=excluded.report_json,sampled_ns=excluded.sampled_ns,"
                "sequence=excluded.sequence,"
                "updated_at=CURRENT_TIMESTAMP",
                (registered["id"], fingerprint, json.dumps(report, ensure_ascii=False,
                                                            sort_keys=True), sampled_ns,
                 previous["sequence"] + 1 if previous else 0),
            )
            return {"project_id": registered["id"], "status": status, "report": report}

    def scan_all_semantic(self):
        output = []
        for project in load_projects():
            try:
                output.append(self.scan_one_semantic(project))
            except Exception as exc:
                output.append({"project_id": project.get("id", "unknown"), "status": "error",
                               "error": f"{type(exc).__name__}: {str(exc)[:180]}"})
        return {"scans": output, "dashboard": self.semantic_dashboard()}

    def semantic_dashboard(self):
        with closing(self._connect()) as db:
            current = [json.loads(row["report_json"]) for row in db.execute(
                "SELECT report_json FROM semantic_project_current_v1 ORDER BY project_id")]
            changes = [dict(row) for row in db.execute(
                "SELECT project_id,sequence,state,priority,created_at FROM semantic_project_changes_v1 "
                "ORDER BY id DESC LIMIT 30")]
        return {"current": current, "changes": changes,
                "mode": "read_only_semantic_evidence", "auto_actions": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("scan", "status"))
    args = parser.parse_args()
    engine = ProjectSemanticEngine()
    output = engine.scan_all_semantic() if args.action == "scan" else engine.semantic_dashboard()
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
