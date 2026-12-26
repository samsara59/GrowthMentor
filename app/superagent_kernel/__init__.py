"""Unified Personal Superagent kernel.

This package is the deterministic application boundary. Existing domain modules
remain behind adapters until each migration is covered by parity tests.
"""
from .contracts import TaskRequest, TaskResult, RSIProposal, EvaluationResult
from .runtime import SuperagentKernel

__all__ = [
    "TaskRequest", "TaskResult", "RSIProposal", "EvaluationResult",
    "SuperagentKernel",
]

from .factory import build_existing_runtime_kernel
from .agents import AgentRegistry, AgentCapability, TaskDispatcher
__all__ += ["build_existing_runtime_kernel", "AgentRegistry", "AgentCapability", "TaskDispatcher"]

from .knowledge_hub import PersonalKnowledgeHub, KnowledgeContext, MemoryEvidence
__all__ += ["PersonalKnowledgeHub", "KnowledgeContext", "MemoryEvidence"]

from .evolution import EvolutionStore, RSIExperimentEngine, CaseEvaluator
__all__ += ["EvolutionStore", "RSIExperimentEngine", "CaseEvaluator"]

from .p5_bridge import P5GovernanceBridge
__all__ += ["P5GovernanceBridge"]
