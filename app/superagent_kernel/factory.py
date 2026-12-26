from __future__ import annotations
from pathlib import Path
from typing import Any, Callable
from .agents import AgentCapability, AgentRegistry, TaskDispatcher, IdempotentDispatcher
from .brain_bridge import ExistingBrainAdapter
from .runtime import SuperagentKernel
from .policy import GovernancePolicy

def build_existing_runtime_kernel(
    data_dir: str | Path,
    *,
    superagent_runtime: Any,
    mentor_provider: Callable | None = None,
    state_saver: Callable | None = None,
    policy: GovernancePolicy | None = None,
    knowledge_retriever: Any | None = None,
    context_applier: Callable | None = None,
    project_root: str | Path | None = None,
) -> tuple[SuperagentKernel, AgentRegistry]:
    """Connect P1 Kernel to the repository's existing SuperagentRuntime.

    This factory intentionally does not construct the LLM, Mentor, LangGraph,
    or AutonomyEngine. The caller supplies the already-configured runtime.
    """
    from .knowledge_hub import PersonalKnowledgeHub
    from .p5_bridge import P5GovernanceBridge
    resolved_project_root = Path(project_root or Path(__file__).resolve().parents[2]).resolve()
    hub = PersonalKnowledgeHub(
        resolved_project_root,
        knowledge_retriever=knowledge_retriever,
    )
    from .autonomous_experience import attach_to_hub
    attach_to_hub(hub, resolved_project_root)
    bridge = ExistingBrainAdapter(
        superagent_runtime,
        mentor_provider=mentor_provider,
        state_saver=state_saver,
        context_provider=(
            (lambda request: hub.retrieve(
                request.goal,
                session_id=str(request.context.get("session_id") or request.request_id),
                project_id=request.project_id,
            ))
            if context_applier is not None else None
        ),
        context_applier=context_applier,
    )
    registry = AgentRegistry()
    registry.register(AgentCapability(
        "mentor.turn", "调用现有 LangGraph Brain 完成一次 Mentor 对话。",
        bridge.mentor_turn, frozenset({"user"}),
    ))
    registry.register(AgentCapability(
        "project.inspect", "通过现有 AutonomyEngine 执行已授权的只读项目检查。",
        bridge.project_inspect, frozenset({"user"}), True,
    ))
    registry.register(AgentCapability(
        "system.status", "读取现有 SuperagentRuntime 状态，不执行项目操作。",
        bridge.system_status, frozenset({"user", "scheduled", "project_event"}),
    ))
    dispatcher = TaskDispatcher(registry)
    kernel = SuperagentKernel(data_dir, brain=None, policy=policy)
    kernel.brain = IdempotentDispatcher(dispatcher, kernel.ledger)
    kernel.attach_knowledge_hub(hub)
    kernel.attach_p5_bridge(P5GovernanceBridge(resolved_project_root, kernel.ledger))
    from .autonomous_experience import attach_to_kernel
    attach_to_kernel(kernel, resolved_project_root)
    return kernel, registry
