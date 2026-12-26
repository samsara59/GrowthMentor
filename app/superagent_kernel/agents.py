from __future__ import annotations
import json, time
from contextlib import closing
from dataclasses import dataclass
from typing import Callable, Any
from .contracts import TaskRequest, TaskResult

@dataclass(frozen=True)
class AgentCapability:
    capability_id: str
    description: str
    handler: Callable[[TaskRequest], TaskResult]
    allowed_sources: frozenset[str] = frozenset({"user"})
    requires_explicit_confirmation: bool = False

class AgentRegistry:
    """Explicit capability registry; no dynamic imports or model-selected code execution."""
    def __init__(self):
        self._items: dict[str, AgentCapability] = {}

    def register(self, capability: AgentCapability) -> None:
        key = capability.capability_id
        if not isinstance(key, str) or not key or len(key) > 100:
            raise ValueError("capability_id 无效")
        if key in self._items:
            raise ValueError(f"能力重复注册：{key}")
        self._items[key] = capability

    def resolve(self, capability_id: str) -> AgentCapability:
        try:
            return self._items[capability_id]
        except KeyError as exc:
            raise LookupError(f"未注册的 Agent 能力：{capability_id}") from exc

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"capability_id": item.capability_id, "description": item.description,
             "allowed_sources": sorted(item.allowed_sources),
             "requires_explicit_confirmation": item.requires_explicit_confirmation}
            for item in sorted(self._items.values(), key=lambda x: x.capability_id)
        ]

class TaskDispatcher:
    """Validates source and capability before invoking a registered handler."""
    def __init__(self, registry: AgentRegistry):
        self.registry = registry

    def __call__(self, request: TaskRequest) -> TaskResult:
        capability_id = request.context.get("capability")
        if not capability_id:
            capability_id = "mentor.turn" if request.project_id == "growthmentor" else None
        if not isinstance(capability_id, str):
            return TaskResult(request.request_id, "blocked", "任务没有指定已注册的能力。",
                              trace=("dispatcher.resolve", "dispatcher.block_missing_capability"),
                              error_code="MISSING_CAPABILITY")
        try:
            capability = self.registry.resolve(capability_id)
        except LookupError as exc:
            return TaskResult(request.request_id, "blocked", str(exc),
                              trace=("dispatcher.resolve", "dispatcher.block_unknown_capability"),
                              error_code="UNKNOWN_CAPABILITY")
        if request.source not in capability.allowed_sources:
            return TaskResult(request.request_id, "blocked", "当前任务来源无权调用此能力。",
                              trace=("dispatcher.policy", "dispatcher.block_source"),
                              error_code="SOURCE_NOT_ALLOWED")
        if capability.requires_explicit_confirmation and request.context.get("explicit") is not True:
            return TaskResult(request.request_id, "needs_approval", "该能力需要明确的用户发起确认。",
                              trace=("dispatcher.policy", "dispatcher.await_confirmation"),
                              error_code="EXPLICIT_CONFIRMATION_REQUIRED")
        try:
            result = capability.handler(request)
            if not isinstance(result, TaskResult):
                raise TypeError("Agent handler 必须返回 TaskResult")
            if result.request_id != request.request_id:
                raise ValueError("Agent handler 返回了不匹配的 request_id")
            return result
        except Exception as exc:
            return TaskResult(request.request_id, "failed",
                              f"{type(exc).__name__}: {str(exc)[:300]}",
                              trace=("dispatcher.execute", "dispatcher.handler_failed"),
                              error_code=type(exc).__name__)

class IdempotentDispatcher:
    """Durable request-id deduplication to prevent duplicate side effects."""
    def __init__(self, dispatcher: TaskDispatcher, ledger):
        self.dispatcher, self.ledger = dispatcher, ledger
        self.ledger.initialize()
        with closing(self.ledger._connect()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS kernel_dispatch_receipts_v1 (
                    request_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    result_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            """)

    def __call__(self, request: TaskRequest) -> TaskResult:
        now = time.time()
        with closing(self.ledger._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state,result_json FROM kernel_dispatch_receipts_v1 WHERE request_id=?",
                (request.request_id,),
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO kernel_dispatch_receipts_v1 VALUES(?,?,?,?,?,?)",
                    (request.request_id, request.project_id, "running", "{}", now, now),
                )
                claimed = True
            else:
                claimed = False
                state, raw = row["state"], row["result_json"]
        if not claimed:
            if state == "completed":
                data = json.loads(raw)
                return TaskResult(
                    request.request_id, data["status"], data["summary"],
                    tuple(data.get("evidence_refs", [])), tuple(data.get("trace", [])),
                    data.get("error_code"),
                )
            return TaskResult(
                request.request_id, "blocked",
                "相同 request_id 已经执行或正在执行；为防止重复副作用，本次未再次调用 Agent。",
                trace=("dispatcher.idempotency", "dispatcher.block_duplicate"),
                error_code="DUPLICATE_REQUEST",
            )
        result = self.dispatcher(request)
        payload = json.dumps({
            "status": result.status, "summary": result.summary,
            "evidence_refs": list(result.evidence_refs), "trace": list(result.trace),
            "error_code": result.error_code,
        }, ensure_ascii=False)
        with closing(self.ledger._connect()) as db, db:
            db.execute(
                "UPDATE kernel_dispatch_receipts_v1 SET state='completed',result_json=?,updated_at=? WHERE request_id=? AND state='running'",
                (payload, time.time(), request.request_id),
            )
        return result
