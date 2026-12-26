"""Single Personal Superagent runtime joining Brain and Governance.

The Brain uses the existing Mentor planner and LangGraph runtime. Governance
remains deterministic and separate from model output. This module is a facade,
not another planner or an additional agent framework.
"""

from __future__ import annotations

import json
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from app.core.sqlite_utils import LegacyLedger
from app.superagent.autonomy import AutonomyEngine


class BrainRunLedger(LegacyLedger):
    """Minimal audit ledger; deliberately excludes raw user messages."""

    def __init__(self, db_path: str | Path):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS brain_runs_v1 (
                    run_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    route TEXT NOT NULL,
                    action TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    trace_json TEXT NOT NULL,
                    error_type TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS brain_runs_created_v1
                ON brain_runs_v1(created_at, run_id);
                """
            )

    def record(
        self,
        *,
        request_id: str,
        session_id: str,
        project_id: str,
        source: str,
        route: str,
        action: str,
        outcome: str,
        trace: list[str] | None = None,
        error_type: str | None = None,
    ) -> str:
        run_id = uuid.uuid4().hex
        safe_trace = [str(item)[:500] for item in (trace or [])[:100]]
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO brain_runs_v1 "
                "(run_id,request_id,session_id,project_id,source,route,"
                "action,outcome,trace_json,error_type) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id, request_id, session_id, project_id, source,
                    route, action, outcome,
                    json.dumps(safe_trace, ensure_ascii=False),
                    error_type,
                ),
            )
        return run_id

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit 必须为 1 到 100 的整数")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT run_id,request_id,session_id,project_id,source,"
                "route,action,outcome,trace_json,error_type,created_at "
                "FROM brain_runs_v1 ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["trace"] = json.loads(item.pop("trace_json"))
            result.append(item)
        return result


class SuperagentRuntime:
    """Canonical entry point for Mentor turns and governed project work.

    Production Mentor turns always use the candidate unified Brain graph.
    Graph errors are recorded and re-raised; the legacy executor is never
    silently replayed. Existing AutonomyEngine remains the sole project gate.
    """

    def __init__(
        self,
        autonomy: AutonomyEngine | None = None,
        *,
        db_path: str | Path | None = None,
        mentor_executor: Callable[..., tuple[Any, Any]] | None = None,
    ):
        if autonomy is not None and db_path is not None:
            raise ValueError("autonomy 与 db_path 不能同时指定")
        self.autonomy = autonomy or AutonomyEngine(db_path)
        # AutonomyEngine inherits GovernanceEngine; both policies share one DB.
        self.governance = self.autonomy
        self.ledger = BrainRunLedger(self.autonomy.db_path)
        self._mentor_executor = mentor_executor

    @staticmethod
    def _route(action: str, trace: list[str]) -> str:
        for item in trace:
            if isinstance(item, str) and item.startswith("brain.route:"):
                return item.split(":", 1)[1]
        return {
            "ask_user": "exploration",
            "retrieve_knowledge": "knowledge",
            "propose_experiment": "action",
            "respond": "executive",
            "system_error": "system",
        }.get(action, "unknown")

    def mentor_turn(self, mentor, state, user_text: str, *, session_id: str):
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session_id 不能为空")
        if self._mentor_executor is None:
            # Lazy import keeps governance-only operations independent of Qt
            # and lets governance tools start even if the graph dependency is
            # temporarily unavailable.
            from app.brain.execution_adapter import execute_mentor_turn
            executor = execute_mentor_turn
        else:
            executor = self._mentor_executor

        request_id = uuid.uuid4().hex
        try:
            new_state, turn = executor(
                mentor,
                state,
                user_text,
                session_id=session_id,
                mode="graph",
            )
        except Exception as exc:
            self.ledger.record(
                request_id=request_id,
                session_id=session_id,
                project_id="growthmentor",
                source="mentor_chat",
                route="unknown",
                action="system_error",
                outcome="failed",
                trace=["brain.execution_failed", type(exc).__name__],
                error_type=type(exc).__name__,
            )
            raise

        action = str(getattr(turn, "action", "unknown"))
        trace = list(getattr(turn, "trace", []) or [])
        self.ledger.record(
            request_id=request_id,
            session_id=session_id,
            project_id="growthmentor",
            source="mentor_chat",
            route=self._route(action, trace),
            action=action,
            outcome="safe_stop" if action == "system_error" else "generated",
            trace=trace,
        )
        return new_state, turn

    # Project work always passes through the existing deterministic gate.
    def observe_project(self, project_id: str):
        return self.autonomy.enqueue(project_id, origin="proactive")

    def inspect_project(self, project_id: str):
        result = self.autonomy.enqueue(project_id, origin="user_request")
        if result.get("ticket_id"):
            result["execution"] = self.autonomy.run(result["ticket_id"])["state"]
        return result

    def process_authorized(self, limit: int = 10):
        return self.autonomy.process(limit)

    def status(self):
        result = self.autonomy.dashboard()
        with closing(self.autonomy._connect()) as db:
            result["queued_count"] = db.execute(
                "SELECT COUNT(*) FROM tickets t "
                "JOIN autonomy_ticket_mandates_v1 b ON t.id=b.ticket_id "
                "WHERE t.state='queued'"
            ).fetchone()[0]
        result["recent_brain_runs"] = self.ledger.recent(10)
        return result

    def grant_mandate(self, project_id: str, *, hours: int, max_uses: int, confirmation: str):
        expected = f"AUTHORIZE {project_id} {max_uses} {hours}"
        if confirmation != expected:
            raise PermissionError("签发授权前必须完成明确的本地确认")
        return self.autonomy.grant(project_id, hours=hours, max_uses=max_uses)

    def revoke_mandate(self, mandate_id: str, *, confirmation: str):
        expected = "REVOKE " + mandate_id[:8]
        if confirmation != expected:
            raise PermissionError("撤销操作缺少本地用户确认")
        return self.autonomy.revoke(mandate_id)

    def resolve_attention(self, attention_id: int):
        return self.autonomy.resolve_attention(attention_id)
