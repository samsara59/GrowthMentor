from __future__ import annotations
from pathlib import Path
from typing import Callable
from .contracts import TaskRequest, TaskResult
from .ledger import KernelLedger
from .policy import GovernancePolicy
from .rsi import RSIOrchestrator
from .evolution import RSIExperimentEngine

class SuperagentKernel:
    """Single application boundary around existing, independently tested domain services.

    The kernel does not create a second LLM planner. A caller injects the existing
    Brain/runtime adapter. Project actions remain behind the existing AutonomyEngine.
    """
    def __init__(self, data_dir: str | Path, *, brain: Callable[[TaskRequest], TaskResult] | None = None,
                 policy: GovernancePolicy | None = None):
        self.data_dir = Path(data_dir)
        self.ledger = KernelLedger(self.data_dir / "superagent_kernel.db")
        self.ledger.initialize()
        self.brain = brain
        self.policy = policy or GovernancePolicy()
        self.rsi = RSIOrchestrator(self.ledger, self.policy)
        self.evolution = RSIExperimentEngine(self.ledger, orchestrator=self.rsi)
        self.knowledge_hub = None
        self.p5_bridge = None

    def attach_knowledge_hub(self, hub) -> None:
        if hub is None or not callable(getattr(hub, "retrieve", None)):
            raise TypeError("knowledge_hub 必须提供 retrieve 方法")
        self.knowledge_hub = hub

    def attach_p5_bridge(self, bridge) -> None:
        if bridge is None or not callable(getattr(bridge, "sync_events", None)):
            raise TypeError("p5_bridge 必须提供 sync_events 方法")
        if not callable(getattr(bridge, "status", None)):
            raise TypeError("p5_bridge 必须提供 status 方法")
        self.p5_bridge = bridge

    def sync_p5_rsi_events(self, *, limit: int = 2000) -> dict:
        if self.p5_bridge is None:
            raise RuntimeError("P5 Governance Bridge 尚未连接")
        return self.p5_bridge.sync_events(limit=limit)

    def retrieve_context(self, query: str, *, session_id: str,
                         project_id: str | None = None, **options):
        if self.knowledge_hub is None:
            raise RuntimeError("Knowledge Hub 尚未连接")
        return self.knowledge_hub.retrieve(
            query, session_id=session_id, project_id=project_id, **options
        )

    def execute(self, request: TaskRequest) -> TaskResult:
        self.ledger.event("task.received", actor=request.source, project_id=request.project_id,
                          request_id=request.request_id,
                          payload={"goal_length": len(request.goal), "context_keys": sorted(request.context.keys())})
        if self.brain is None:
            result = TaskResult(request.request_id, "blocked",
                                "Brain adapter 尚未连接；未执行任务。",
                                trace=("kernel.validate", "kernel.block_no_brain"))
        else:
            try:
                result = self.brain(request)
                if not isinstance(result, TaskResult):
                    raise TypeError("Brain adapter 必须返回 TaskResult")
            except Exception as exc:
                result = TaskResult(request.request_id, "failed",
                                    f"{type(exc).__name__}: {str(exc)[:300]}",
                                    trace=("kernel.validate", "kernel.brain_failed"),
                                    error_code=type(exc).__name__)
        self.ledger.event("task.finished", actor="kernel", project_id=request.project_id,
                          request_id=request.request_id,
                          payload={"status": result.status, "error_code": result.error_code,
                                   "evidence_count": len(result.evidence_refs)})
        self._sync_p5_after_task()
        return result

    def _sync_p5_after_task(self) -> None:
        """Best-effort projection of P5 activity; it must never fail a user task."""
        if self.p5_bridge is None:
            return
        db_path = getattr(self.p5_bridge, "db_path", None)
        if db_path is not None and not Path(db_path).is_file():
            return
        try:
            report = self.p5_bridge.sync_events()
            if report.get("warnings"):
                self.ledger.event(
                    "p5.rsi.audit_sync_warning", actor="kernel",
                    payload={"warnings": report["warnings"], "available": report.get("available", False)},
                )
        except Exception as exc:
            self.ledger.event(
                "p5.rsi.audit_sync_failed", actor="kernel",
                payload={"error_type": type(exc).__name__, "message": str(exc)[:300]},
            )

    def status(self) -> dict:
        p5_status = self.p5_bridge.status() if self.p5_bridge is not None else {
            "available": False, "reason": "P5 Governance Bridge 尚未连接"
        }
        return {
            "kernel": "ready",
            "p5_rsi": p5_status,
            "brain_connected": self.brain is not None,
            "ledger": str(self.ledger.path),
            "recent_events": self.ledger.recent_events(20),
            "rsi_policy": {
                "human_approval_required": self.policy.require_human_approval,
                "automatic_strategy_publish": self.policy.allow_low_risk_strategy_publish,
                "forbidden_autonomous_actions": sorted(__import__(
                    "app.superagent_kernel.policy", fromlist=["FORBIDDEN_AUTONOMOUS_ACTIONS"]
                ).FORBIDDEN_AUTONOMOUS_ACTIONS),
            },
        }
