from __future__ import annotations
from typing import Any, Callable
from .contracts import TaskRequest, TaskResult

class ExistingBrainAdapter:
    """Bridge to app.superagent.runtime.SuperagentRuntime.

    It reuses the installed LangGraph Brain and does not instantiate a second
    planner, router, LLM client, or legacy fallback.
    """
    def __init__(
        self,
        runtime: Any,
        *,
        mentor_provider: Callable[[TaskRequest], tuple[Any, Any]] | None = None,
        state_saver: Callable[[TaskRequest, Any], None] | None = None,
        context_provider: Callable[[TaskRequest], Any] | None = None,
        context_applier: Callable[[TaskRequest, Any, Any, Any], tuple[Any, Any]] | None = None,
    ):
        self.runtime = runtime
        self.mentor_provider = mentor_provider
        self.state_saver = state_saver
        self.context_provider = context_provider
        self.context_applier = context_applier
        if context_applier is not None and context_provider is None:
            raise ValueError("配置 context_applier 时必须同时提供 context_provider")

    @staticmethod
    def _evidence_refs(turn: Any) -> tuple[str, ...]:
        refs = []
        for citation in getattr(turn, "citations", None) or []:
            value = (
                getattr(citation, "source_id", None)
                or getattr(citation, "document_id", None)
                or getattr(citation, "id", None)
            )
            if value is not None:
                refs.append(str(value)[:200])
        return tuple(dict.fromkeys(refs))[:30]

    def mentor_turn(self, request: TaskRequest) -> TaskResult:
        if self.mentor_provider is None:
            return TaskResult(
                request.request_id, "blocked",
                "尚未配置 Mentor/State Provider；没有调用模型。",
                trace=("brain_bridge.validate", "brain_bridge.block_missing_provider"),
                error_code="MENTOR_PROVIDER_NOT_CONFIGURED",
            )
        mentor, state = self.mentor_provider(request)
        if self.context_provider is not None:
            context = self.context_provider(request)
            if self.context_applier is None:
                return TaskResult(
                    request.request_id, "blocked",
                    "已检索到上下文，但没有配置经过验证的 State Context Applier；为避免上下文被静默丢弃，本次停止执行。",
                    trace=("brain_bridge.context_retrieved", "brain_bridge.block_missing_context_applier"),
                    error_code="CONTEXT_APPLIER_NOT_CONFIGURED",
                )
            mentor, state = self.context_applier(request, mentor, state, context)
        session_id = str(request.context.get("session_id") or request.request_id)
        new_state, turn = self.runtime.mentor_turn(
            mentor, state, request.goal, session_id=session_id
        )
        if self.state_saver is not None:
            self.state_saver(request, new_state)
        action = str(getattr(turn, "action", "unknown"))
        trace = tuple(str(x)[:300] for x in (getattr(turn, "trace", None) or []))[:100]
        message = str(getattr(turn, "message", "") or "")
        status = "completed" if action != "system_error" else "failed"
        return TaskResult(
            request.request_id, status, message or f"Brain action: {action}",
            evidence_refs=self._evidence_refs(turn),
            trace=("kernel.dispatch", "brain_bridge.mentor_turn",
                   *(("brain.context_injected",) if self.context_provider is not None else ()),
                   f"brain.action:{action}") + trace,
            error_code="BRAIN_SYSTEM_ERROR" if status == "failed" else None,
        )

    def project_inspect(self, request: TaskRequest) -> TaskResult:
        if request.source != "user" or request.context.get("explicit") is not True:
            return TaskResult(
                request.request_id, "needs_approval",
                "项目检查必须由用户明确发起。",
                trace=("brain_bridge.project_inspect", "brain_bridge.await_explicit_request"),
                error_code="EXPLICIT_USER_REQUEST_REQUIRED",
            )
        result = self.runtime.inspect_project(request.project_id)
        outcome = str(result.get("outcome", ""))
        state = str(result.get("execution", ""))
        if outcome == "denied":
            status = "blocked"
        elif outcome == "observed":
            status = "needs_approval"
        elif state == "ready":
            status = "completed"
        else:
            status = "blocked"
        return TaskResult(
            request.request_id, status,
            f"项目检查结果：{json_safe(result)}",
            trace=("kernel.dispatch", "brain_bridge.project_inspect", f"project.outcome:{outcome}",
                   f"project.execution:{state or 'not_run'}"),
            error_code=None if status == "completed" else "PROJECT_INSPECTION_NOT_COMPLETED",
        )

    def system_status(self, request: TaskRequest) -> TaskResult:
        data = self.runtime.status()
        return TaskResult(
            request.request_id, "completed",
            f"运行状态：{json_safe(data)}",
            trace=("kernel.dispatch", "brain_bridge.system_status"),
        )

def json_safe(value: Any) -> str:
    import json
    return json.dumps(value, ensure_ascii=False, default=str)[:6000]
