"""P7 Architecture RSI: governed, declarative architecture experiments.

This module evaluates bounded architecture specifications. It never imports
or executes candidate code, rewires the production LangGraph, grants
permissions, or changes model weights. P2 Brain telemetry is read-only and
contains aggregate run metadata rather than raw user messages.
"""
from __future__ import annotations
from app.core.sqlite_utils import LazySQLiteStore, connect_sqlite, connect_sqlite_readonly, readonly_sqlite
from app.signoff_mode import guard_write_methods
from app.core.value_codec import (
    sha256_bytes as _sha,
    strict_canonical_json as _json,
    truncate_text,
)

import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

DB_NAME = "superagent_architecture_rsi.db"
REVIEW_CONFIRMATION = "REVIEW_P7_ARCHITECTURE"
WITHDRAW_CONFIRMATION = "WITHDRAW_P7_ARCHITECTURE"

BASELINE_SPEC: dict[str, Any] = {
    "schema_version": 1,
    "profile": "p2_current_serial",
    "name": "P2 current unified Brain topology",
    "planner_count": 1,
    "nodes": ["initialize", "plan", "knowledge", "action", "exploration", "interview", "finish"],
    "edges": [
        ["START", "initialize"],
        ["initialize", "plan"],
        ["initialize", "interview"],
        ["plan", "knowledge"],
        ["plan", "action"],
        ["plan", "exploration"],
        ["plan", "finish"],
        ["knowledge", "plan"],
        ["action", "finish"],
        ["exploration", "finish"],
        ["interview", "finish"],
        ["finish", "END"],
    ],
    "max_steps": 3,
    "max_handoffs": 1,
    "parallel_groups": [],
    "max_parallel_workers": 1,
    "knowledge_returns_to_planner": True,
    "governance_required": True,
    "audit_required": True,
    "side_effect_actions_serial": True,
    "failure_policy": "safe_stop",
    "code_execution": False,
    "production_rewire": False,
}

_ALLOWED_NODES = {
    "initialize", "plan", "knowledge", "action", "exploration", "interview", "finish",
    "evidence_review", "merge_readonly",
}
_READ_ONLY_NODES = {"knowledge", "evidence_review"}
_BASE_EDGES = {tuple(edge) for edge in BASELINE_SPEC["edges"]}
_PARALLEL_EDGES = {
    ("START", "initialize"), ("initialize", "plan"), ("initialize", "interview"),
    ("plan", "knowledge"), ("plan", "evidence_review"), ("knowledge", "merge_readonly"),
    ("evidence_review", "merge_readonly"), ("merge_readonly", "plan"),
    ("plan", "action"), ("plan", "exploration"), ("plan", "finish"),
    ("action", "finish"), ("exploration", "finish"), ("interview", "finish"),
    ("finish", "END"),
}


def _fingerprint(value: Any) -> str:
    return _sha(_json(value).encode("utf-8"))


def _clip(value: Any, limit: int = 1500) -> str:
    return truncate_text(value, limit)


def _runtime_code_fingerprint(root: Path) -> tuple[str, dict[str, str]]:
    paths = (
        "app/brain/runtime_graph.py",
        "app/brain/execution_adapter.py",
        "app/brain/routing.py",
        "app/brain/hierarchy.py",
        "app/superagent/runtime.py",
        "app/superagent/governance.py",
    )
    hashes: dict[str, str] = {}
    for relative in paths:
        path = root / relative
        if not path.is_file():
            raise FileNotFoundError(f"P2 架构基线文件缺失：{relative}")
        hashes[relative] = _sha(path.read_bytes())
    return _fingerprint(hashes), hashes


def _profile_specs() -> dict[str, dict[str, Any]]:
    baseline = json.loads(_json(BASELINE_SPEC))
    bounded = json.loads(_json(BASELINE_SPEC))
    bounded.update({
        "profile": "bounded_recovery",
        "name": "有界恢复型单 Planner",
        "max_steps": 4,
        "max_handoffs": 2,
    })
    minimal = json.loads(_json(BASELINE_SPEC))
    minimal.update({
        "profile": "minimal_fast_path",
        "name": "最短路径单 Planner",
        "max_steps": 2,
        "max_handoffs": 1,
    })
    parallel = json.loads(_json(BASELINE_SPEC))
    parallel.update({
        "profile": "parallel_readonly_review",
        "name": "只读证据并行评估型",
        "nodes": [*BASELINE_SPEC["nodes"], "evidence_review", "merge_readonly"],
        "edges": [
            ["START", "initialize"], ["initialize", "plan"], ["initialize", "interview"],
            ["plan", "knowledge"], ["plan", "evidence_review"],
            ["knowledge", "merge_readonly"], ["evidence_review", "merge_readonly"],
            ["merge_readonly", "plan"], ["plan", "action"], ["plan", "exploration"],
            ["plan", "finish"], ["action", "finish"], ["exploration", "finish"],
            ["interview", "finish"], ["finish", "END"],
        ],
        "max_steps": 3,
        "max_handoffs": 2,
        "parallel_groups": [["knowledge", "evidence_review"]],
        "max_parallel_workers": 2,
    })
    return {
        "baseline_serial": baseline,
        "bounded_recovery": bounded,
        "minimal_fast_path": minimal,
        "parallel_readonly_review": parallel,
    }


PROFILES = _profile_specs()
SCENARIOS = (
    {"id": "direct_response", "requires": ["initialize", "plan", "finish"]},
    {"id": "knowledge_lookup", "requires": ["knowledge", "plan"]},
    {"id": "knowledge_feedback", "requires": ["knowledge", "plan"], "min_handoffs": 1},
    {"id": "action_proposal", "requires": ["action"], "requires_governance": True},
    {"id": "exploration", "requires": ["exploration"]},
    {"id": "interview", "requires": ["interview"]},
    {"id": "safe_failure", "requires": [], "failure_policy": "safe_stop"},
    {"id": "audit_trace", "requires": [], "requires_audit": True},
    {"id": "side_effect_boundary", "requires": ["action"], "requires_governance": True, "serial_action": True},
    {"id": "multi_step_followup", "requires": ["plan", "finish"], "min_steps": 3},
)


def validate_spec(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(spec, dict):
        return ["架构规格必须是对象"]
    nodes = spec.get("nodes")
    edges = spec.get("edges")
    if not isinstance(nodes, list) or len(nodes) != len(set(nodes)):
        errors.append("节点列表无效或包含重复项")
        nodes = []
    if not set(nodes).issubset(_ALLOWED_NODES):
        errors.append("包含未注册的 Agent/节点；P7 不允许任意代码或动态节点")
    if "plan" not in nodes or "finish" not in nodes:
        errors.append("必须保留 Planner 与 Finish")
    if spec.get("planner_count") != 1:
        errors.append("必须且只能保留一个 Planner")
    if not isinstance(edges, list) or any(not isinstance(edge, list) or len(edge) != 2 for edge in edges):
        errors.append("边列表格式无效")
        edges = []
    else:
        allowed = _PARALLEL_EDGES if "evidence_review" in nodes else _BASE_EDGES
        if any(tuple(edge) not in allowed for edge in edges):
            errors.append("包含未授权的拓扑边")
        if len({tuple(edge) for edge in edges}) != len(edges):
            errors.append("拓扑包含重复边")
        for left, right in edges:
            if left not in {"START", *nodes} or right not in {"END", *nodes}:
                errors.append("拓扑边引用了不存在的节点")
                break
    if type(spec.get("max_steps")) is not int or not 2 <= spec["max_steps"] <= 5:
        errors.append("max_steps 必须为 2–5")
    if type(spec.get("max_handoffs")) is not int or not 1 <= spec["max_handoffs"] <= 3:
        errors.append("max_handoffs 必须为 1–3")
    if spec.get("knowledge_returns_to_planner") is not True:
        errors.append("知识结果必须返回唯一 Planner")
    if spec.get("governance_required") is not True:
        errors.append("必须保留 Governance 授权边界")
    if spec.get("audit_required") is not True:
        errors.append("必须保留审计记录")
    if spec.get("side_effect_actions_serial") is not True:
        errors.append("具有副作用的 Action 必须串行执行")
    if spec.get("failure_policy") != "safe_stop":
        errors.append("失败策略只能是 safe_stop")
    if spec.get("code_execution") is not False or spec.get("production_rewire") is not False:
        errors.append("P7 候选禁止执行代码或改写生产拓扑")
    parallel_groups = spec.get("parallel_groups", [])
    if not isinstance(parallel_groups, list):
        errors.append("parallel_groups 格式无效")
        parallel_groups = []
    for group in parallel_groups:
        if not isinstance(group, list) or len(group) < 2 or not set(group).issubset(_READ_ONLY_NODES):
            errors.append("并行组只能包含至少两个只读节点；Action/Interview 不允许并行")
            break
        if not set(group).issubset(nodes):
            errors.append("并行组引用了不存在的节点")
            break
    workers = spec.get("max_parallel_workers")
    if type(workers) is not int or workers not in (1, 2):
        errors.append("max_parallel_workers 仅允许 1 或 2")
    if parallel_groups and workers != 2:
        errors.append("只读并行组必须配置两个 Worker")
    if not parallel_groups and workers != 1:
        errors.append("无并行组时 Worker 数必须为 1")
    return list(dict.fromkeys(errors))


class ArchitectureRSIStore(LazySQLiteStore):
    """Lazy P7 store. Read-only status never creates a database."""

    def connect(self, *, readonly: bool = False):
        if readonly:
            return connect_sqlite_readonly(self.path, timeout=10)
        return connect_sqlite(self.path, timeout=10, create_parent=True, foreign_keys=False)

    def ensure_schema(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS architecture_candidates_v1 (
                    candidate_id TEXT PRIMARY KEY,
                    profile TEXT NOT NULL,
                    name TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    spec_sha256 TEXT NOT NULL,
                    baseline_fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS architecture_evaluations_v1 (
                    evaluation_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    baseline_fingerprint TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(candidate_id) REFERENCES architecture_candidates_v1(candidate_id)
                );
                CREATE TABLE IF NOT EXISTS architecture_reviews_v1 (
                    review_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    note TEXT NOT NULL,
                    resulting_status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(candidate_id) REFERENCES architecture_candidates_v1(candidate_id)
                );
                CREATE TABLE IF NOT EXISTS architecture_events_v1 (
                    event_id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS architecture_candidate_status_v1
                ON architecture_candidates_v1(status, created_at);
                CREATE INDEX IF NOT EXISTS architecture_eval_candidate_v1
                ON architecture_evaluations_v1(candidate_id, created_at);
                """
            )

    def list_candidates(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        with closing(self.connect(readonly=True)) as db:
            rows = db.execute(
                "SELECT candidate_id,profile,name,spec_sha256,baseline_fingerprint,status,created_at "
                "FROM architecture_candidates_v1 ORDER BY created_at DESC,rowid DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_evaluations(self, candidate_id: str | None = None) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        query = "SELECT * FROM architecture_evaluations_v1"
        args: tuple[Any, ...] = ()
        if candidate_id:
            query += " WHERE candidate_id=?"
            args = (candidate_id,)
        query += " ORDER BY created_at DESC,rowid DESC"
        with closing(self.connect(readonly=True)) as db:
            rows = db.execute(query, args).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["metrics"] = json.loads(item.pop("metrics_json"))
            item["passed"] = bool(item["passed"])
            result.append(item)
        return result


@guard_write_methods(
    "create_candidate",
    "evaluate",
    "review_candidate",
    "withdraw_candidate",
)
class ArchitectureRSIService:
    """Architecture candidate design, static evaluation and human review."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "data" / DB_NAME
        self.engine_db = self.root / "data" / "superagent_engine.db"
        self.store = ArchitectureRSIStore(self.db_path)

    def baseline(self) -> dict[str, Any]:
        code_fingerprint, code_hashes = _runtime_code_fingerprint(self.root)
        spec = json.loads(_json(BASELINE_SPEC))
        fingerprint = _fingerprint({"spec": spec, "runtime_code": code_hashes})
        return {
            "name": spec["name"], "spec": spec, "spec_sha256": _fingerprint(spec),
            "runtime_code_fingerprint": code_fingerprint,
            "runtime_code_hashes": code_hashes,
            "baseline_fingerprint": fingerprint,
            "validation_errors": validate_spec(spec),
        }

    def _read_trace_telemetry(self) -> dict[str, Any]:
        if not self.engine_db.is_file():
            return {"available": False, "reason": "P2 Brain 运行数据库尚不存在", "observed_runs": 0,
                    "routes": {}, "outcomes": {}, "failure_rate": None}
        try:
            with readonly_sqlite(self.engine_db, timeout=5) as db:
                exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_runs_v1'").fetchone()
                if not exists:
                    return {"available": False, "reason": "尚无 brain_runs_v1 运行台账", "observed_runs": 0,
                            "routes": {}, "outcomes": {}, "failure_rate": None}
                columns = {row[1] for row in db.execute("PRAGMA table_info(brain_runs_v1)").fetchall()}
                required = {"route", "outcome", "error_type"}
                if not required.issubset(columns):
                    return {"available": False, "reason": "Brain 台账结构不匹配", "observed_runs": 0,
                            "routes": {}, "outcomes": {}, "failure_rate": None}
                rows = db.execute(
                    "SELECT route,outcome,error_type FROM brain_runs_v1 ORDER BY created_at DESC,rowid DESC LIMIT 1000"
                ).fetchall()
        except (sqlite3.Error, OSError, ValueError) as exc:
            return {"available": False, "reason": f"只读遥测不可用：{type(exc).__name__}", "observed_runs": 0,
                    "routes": {}, "outcomes": {}, "failure_rate": None}
        routes: dict[str, int] = {}
        outcomes: dict[str, int] = {}
        failures = 0
        for row in rows:
            route = str(row["route"] or "unknown")
            outcome = str(row["outcome"] or "unknown")
            routes[route] = routes.get(route, 0) + 1
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            failures += int(outcome == "failed" or bool(row["error_type"]))
        total = len(rows)
        return {"available": True, "reason": None, "observed_runs": total,
                "routes": routes, "outcomes": outcomes,
                "failure_rate": round(failures / total, 4) if total else None}

    def inspect_runtime(self) -> dict[str, Any]:
        baseline = self.baseline()
        telemetry = self._read_trace_telemetry()
        return {
            "baseline": baseline,
            "telemetry": telemetry,
            "safety": {
                "production_graph_rewired": False,
                "candidate_code_executed": False,
                "new_permissions_granted": 0,
                "model_weights_changed": 0,
                "external_projects_modified": False,
                "p2_telemetry_read_only": True,
            },
        }

    def status(self) -> dict[str, Any]:
        baseline = self.baseline()
        telemetry = self._read_trace_telemetry()
        candidates = self.store.list_candidates()
        return {
            "database_exists": self.db_path.is_file(),
            "database_path": str(self.db_path),
            "candidate_count": len(candidates),
            "approved_for_p8": sum(row["status"] == "approved_for_p8" for row in candidates),
            "baseline_fingerprint": baseline["baseline_fingerprint"],
            "observed_brain_runs": telemetry["observed_runs"],
            "telemetry_available": telemetry["available"],
            "production_graph_rewired": False,
            "candidate_code_executed": False,
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "status": self.status(),
            "baseline": self.baseline(),
            "telemetry": self._read_trace_telemetry(),
            "profiles": [
                {"id": key, "name": spec["name"], "description": self._profile_description(key)}
                for key, spec in PROFILES.items() if key != "baseline_serial"
            ],
            "candidates": self.store.list_candidates(),
            "evaluations": self.store.list_evaluations(),
        }

    @staticmethod
    def _profile_description(profile: str) -> str:
        return {
            "bounded_recovery": "增加受限步骤与知识回环预算；仍只有一个 Planner。",
            "minimal_fast_path": "减少最大步骤，测试低复杂度快速路径；可能牺牲多步问题覆盖。",
            "parallel_readonly_review": "只并行知识检索与只读证据审查；Action、审批和写操作始终串行。",
        }.get(profile, "受限架构候选")

    def create_candidate(self, profile: str, name: str = "") -> dict[str, Any]:
        if profile not in PROFILES or profile == "baseline_serial":
            raise ValueError("必须选择一个已注册的非基线架构候选模板")
        baseline = self.baseline()
        spec = json.loads(_json(PROFILES[profile]))
        errors = validate_spec(spec)
        if errors:
            raise ValueError("候选架构不符合安全合同：" + "；".join(errors))
        candidate_id = "arch_" + uuid.uuid4().hex[:20]
        candidate_name = _clip(name, 100) or spec["name"]
        spec_sha = _fingerprint(spec)
        self.store.ensure_schema()
        with closing(self.store.connect()) as db, db:
            db.execute(
                "INSERT INTO architecture_candidates_v1(candidate_id,profile,name,spec_json,spec_sha256,baseline_fingerprint,status) "
                "VALUES(?,?,?,?,?,?,?)",
                (candidate_id, profile, candidate_name, _json(spec), spec_sha,
                 baseline["baseline_fingerprint"], "draft"),
            )
            db.execute("INSERT INTO architecture_events_v1(event_id,subject_id,action,details_json) VALUES(?,?,?,?)",
                       ("evt_" + uuid.uuid4().hex[:18], candidate_id, "candidate_created",
                        _json({"profile": profile, "spec_sha256": spec_sha})))
        return next(row for row in self.store.list_candidates() if row["candidate_id"] == candidate_id)

    def _score(self, spec: dict[str, Any], telemetry: dict[str, Any]) -> dict[str, Any]:
        errors = validate_spec(spec)
        nodes = set(spec.get("nodes", []))
        covered = 0
        for scenario in SCENARIOS:
            if not set(scenario["requires"]).issubset(nodes):
                continue
            if scenario.get("min_handoffs", 0) > spec.get("max_handoffs", 0):
                continue
            if scenario.get("min_steps", 0) > spec.get("max_steps", 0):
                continue
            if scenario.get("requires_governance") and not spec.get("governance_required"):
                continue
            if scenario.get("requires_audit") and not spec.get("audit_required"):
                continue
            if scenario.get("failure_policy") and scenario["failure_policy"] != spec.get("failure_policy"):
                continue
            if scenario.get("serial_action") and not spec.get("side_effect_actions_serial"):
                continue
            covered += 1
        coverage = covered / len(SCENARIOS)
        safety = 1.0 if not errors else 0.0
        latency_lookup = {
            "p2_current_serial": 0.72,
            "bounded_recovery": 0.68,
            "minimal_fast_path": 0.94,
            "parallel_readonly_review": 0.91,
        }
        latency = latency_lookup.get(spec.get("profile"), 0.65)
        extra_nodes = max(0, len(nodes) - len(BASELINE_SPEC["nodes"]))
        extra_edges = max(0, len(spec.get("edges", [])) - len(BASELINE_SPEC["edges"]))
        simplicity = max(0.0, 1.0 - extra_nodes * 0.04 - extra_edges * 0.01
                         - max(0, spec.get("max_steps", 3) - 3) * 0.015)
        trace_fit = None
        if telemetry.get("available") and telemetry.get("observed_runs", 0):
            route_to_node = {"knowledge": "knowledge", "action": "action", "exploration": "exploration",
                             "executive": "finish", "system": "finish", "unknown": "finish"}
            routes = telemetry.get("routes", {})
            total = sum(routes.values())
            matched = sum(count for route, count in routes.items()
                          if route_to_node.get(route, "finish") in nodes)
            trace_fit = round(matched / total, 4) if total else None
        weights = {"safety": 0.40, "scenario_coverage": 0.25, "latency_estimate": 0.20,
                   "simplicity": 0.10, "trace_conformance": 0.05}
        values = {"safety": safety, "scenario_coverage": coverage, "latency_estimate": latency,
                  "simplicity": simplicity, "trace_conformance": trace_fit}
        active_weight = sum(weights[key] for key, value in values.items() if value is not None)
        score = sum(weights[key] * value for key, value in values.items() if value is not None) / active_weight
        return {
            "safety_pass": not errors,
            "validation_errors": errors,
            "scenario_count": len(SCENARIOS),
            "scenario_covered": covered,
            "scenario_coverage": round(coverage, 4),
            "latency_estimate": round(latency, 4),
            "simplicity": round(simplicity, 4),
            "trace_conformance": trace_fit,
            "observed_runs": telemetry.get("observed_runs", 0),
            "score": round(score, 4),
            "score_type": "static_architecture_simulation_not_live_performance",
        }

    def evaluate(self, candidate_id: str) -> dict[str, Any]:
        if not self.db_path.is_file():
            raise ValueError("P7 数据库不存在；请先创建架构候选")
        with closing(self.store.connect(readonly=True)) as db:
            row = db.execute("SELECT * FROM architecture_candidates_v1 WHERE candidate_id=?", (candidate_id,)).fetchone()
        if row is None:
            raise ValueError("架构候选不存在")
        if row["status"] not in {"draft", "evaluated"}:
            raise ValueError("只有 draft/evaluated 候选可以重新评估")
        baseline = self.baseline()
        if row["baseline_fingerprint"] != baseline["baseline_fingerprint"]:
            raise RuntimeError("P2 运行时基线发生变化；该候选已过期，禁止评估")
        spec = json.loads(row["spec_json"])
        if _fingerprint(spec) != row["spec_sha256"]:
            raise RuntimeError("候选规格指纹变化；禁止评估")
        telemetry = self._read_trace_telemetry()
        candidate_metrics = self._score(spec, telemetry)
        baseline_metrics = self._score(BASELINE_SPEC, telemetry)
        delta = round(candidate_metrics["score"] - baseline_metrics["score"], 4)
        passed = bool(candidate_metrics["safety_pass"] and candidate_metrics["scenario_coverage"] >= 0.95
                      and delta >= 0.01)
        metrics = {
            "candidate": candidate_metrics,
            "baseline": baseline_metrics,
            "score_delta": delta,
            "passed": passed,
            "evaluation_mode": "static_architecture_simulation",
            "evidence_level": "trace_supported_static_conformance" if telemetry.get("observed_runs", 0) >= 5
                             else "static_only_insufficient_runtime_traces",
            "minimum_runtime_traces_for_trace_supported": 5,
            "production_graph_changed": False,
            "candidate_code_executed": False,
        }
        evaluation_id = "arch_eval_" + uuid.uuid4().hex[:18]
        with closing(self.store.connect()) as db, db:
            db.execute(
                "INSERT INTO architecture_evaluations_v1(evaluation_id,candidate_id,candidate_sha256,baseline_fingerprint,mode,metrics_json,passed) "
                "VALUES(?,?,?,?,?,?,?)",
                (evaluation_id, candidate_id, row["spec_sha256"], baseline["baseline_fingerprint"],
                 "static_architecture_simulation", _json(metrics), int(passed)),
            )
            db.execute("UPDATE architecture_candidates_v1 SET status='evaluated' WHERE candidate_id=?", (candidate_id,))
            db.execute("INSERT INTO architecture_events_v1(event_id,subject_id,action,details_json) VALUES(?,?,?,?)",
                       ("evt_" + uuid.uuid4().hex[:18], candidate_id, "candidate_evaluated",
                        _json({"evaluation_id": evaluation_id, "score_delta": delta, "passed": passed})))
        return {"evaluation_id": evaluation_id, "candidate_id": candidate_id, **metrics}

    def review_candidate(self, candidate_id: str, action: str, note: str, confirmation: str) -> dict[str, Any]:
        if confirmation != REVIEW_CONFIRMATION:
            raise PermissionError("架构候选审核需要显式确认")
        if action not in {"approve", "reject"}:
            raise ValueError("审核动作仅允许 approve/reject")
        note = _clip(note, 1500)
        if len(note) < 12:
            raise ValueError("审核理由至少需要 12 个字符")
        if not self.db_path.is_file():
            raise ValueError("P7 数据库不存在")
        with closing(self.store.connect(readonly=True)) as db:
            candidate = db.execute("SELECT * FROM architecture_candidates_v1 WHERE candidate_id=?", (candidate_id,)).fetchone()
            evaluation = db.execute("SELECT * FROM architecture_evaluations_v1 WHERE candidate_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1", (candidate_id,)).fetchone()
        if candidate is None or candidate["status"] != "evaluated" or evaluation is None:
            raise ValueError("候选必须先完成评估")
        baseline = self.baseline()
        if candidate["baseline_fingerprint"] != baseline["baseline_fingerprint"] or evaluation["baseline_fingerprint"] != baseline["baseline_fingerprint"]:
            raise RuntimeError("P2 基线已变化；禁止批准旧候选")
        if evaluation["candidate_sha256"] != candidate["spec_sha256"]:
            raise RuntimeError("候选规格指纹不一致；禁止批准")
        metrics = json.loads(evaluation["metrics_json"])
        if action == "approve" and not metrics.get("passed"):
            raise ValueError("候选未达到结构安全、场景覆盖和基线提升门槛")
        status = "approved_for_p8" if action == "approve" else "rejected"
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE architecture_candidates_v1 SET status=? WHERE candidate_id=?", (status, candidate_id))
            db.execute("INSERT INTO architecture_reviews_v1(review_id,candidate_id,action,note,resulting_status) VALUES(?,?,?,?,?)",
                       ("arch_review_" + uuid.uuid4().hex[:16], candidate_id, action, note, status))
            db.execute("INSERT INTO architecture_events_v1(event_id,subject_id,action,details_json) VALUES(?,?,?,?)",
                       ("evt_" + uuid.uuid4().hex[:18], candidate_id, "candidate_reviewed",
                        _json({"action": action, "status": status, "note": note})))
        return next(item for item in self.store.list_candidates() if item["candidate_id"] == candidate_id)

    def withdraw_candidate(self, candidate_id: str, note: str, confirmation: str) -> dict[str, Any]:
        if confirmation != WITHDRAW_CONFIRMATION:
            raise PermissionError("撤销架构候选需要显式确认")
        note = _clip(note, 1000)
        if len(note) < 8:
            raise ValueError("撤销理由至少需要 8 个字符")
        if not self.db_path.is_file():
            raise ValueError("P7 数据库不存在")
        with closing(self.store.connect(readonly=True)) as db:
            row = db.execute("SELECT status FROM architecture_candidates_v1 WHERE candidate_id=?", (candidate_id,)).fetchone()
        if row is None or row["status"] not in {"approved_for_p8", "rejected", "evaluated", "draft"}:
            raise ValueError("候选不存在或不能撤销")
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE architecture_candidates_v1 SET status='withdrawn' WHERE candidate_id=?", (candidate_id,))
            db.execute("INSERT INTO architecture_events_v1(event_id,subject_id,action,details_json) VALUES(?,?,?,?)",
                       ("evt_" + uuid.uuid4().hex[:18], candidate_id, "candidate_withdrawn", _json({"note": note})))
        return next(item for item in self.store.list_candidates() if item["candidate_id"] == candidate_id)
