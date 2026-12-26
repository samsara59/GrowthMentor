from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Mapping
import re
import time
import uuid

_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")

def _required_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"{label} 格式无效")
    return value

@dataclass(frozen=True)
class TaskRequest:
    request_id: str
    project_id: str
    goal: str
    source: str = "user"
    context: Mapping[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        _required_id(self.request_id, "request_id")
        _required_id(self.project_id, "project_id")
        if not isinstance(self.goal, str) or not self.goal.strip() or len(self.goal) > 12000:
            raise ValueError("goal 必须为 1–12000 个字符")
        if self.source not in {"user", "scheduled", "project_event", "rsi"}:
            raise ValueError("source 不在允许范围")
        if not isinstance(self.context, Mapping):
            raise TypeError("context 必须为 Mapping")

    @classmethod
    def create(cls, project_id: str, goal: str, **kwargs):
        return cls(request_id=uuid.uuid4().hex, project_id=project_id, goal=goal, **kwargs)

@dataclass(frozen=True)
class TaskResult:
    request_id: str
    status: str
    summary: str
    evidence_refs: tuple[str, ...] = ()
    trace: tuple[str, ...] = ()
    error_code: str | None = None

    def __post_init__(self):
        _required_id(self.request_id, "request_id")
        if self.status not in {"completed", "needs_approval", "blocked", "failed"}:
            raise ValueError("TaskResult.status 无效")
        if not isinstance(self.summary, str):
            raise TypeError("summary 必须是字符串")

@dataclass(frozen=True)
class RSIProposal:
    proposal_id: str
    level: str
    target: str
    baseline_version: str
    candidate_version: str
    change_summary: str
    evaluation_dataset_id: str
    risk: str = "medium"

    def __post_init__(self):
        for field_name in ("proposal_id", "target", "baseline_version",
                           "candidate_version", "evaluation_dataset_id"):
            _required_id(getattr(self, field_name), field_name)
        if self.level not in {"L1", "L2", "L3"}:
            raise ValueError("RSI level 必须为 L1/L2/L3")
        if self.risk not in {"low", "medium", "high", "critical"}:
            raise ValueError("risk 无效")
        if not self.change_summary.strip() or len(self.change_summary) > 5000:
            raise ValueError("change_summary 必须为 1–5000 个字符")

@dataclass(frozen=True)
class EvaluationResult:
    proposal_id: str
    baseline_score: float
    candidate_score: float
    regression_metrics: Mapping[str, float] = field(default_factory=dict)
    sample_count: int = 0
    evaluator_id: str = "independent_evaluator"

    def __post_init__(self):
        _required_id(self.proposal_id, "proposal_id")
        import math
        for name, value in (("baseline_score", self.baseline_score),
                            ("candidate_score", self.candidate_score)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} 必须为有限数值")
        if type(self.sample_count) is not int or self.sample_count < 1:
            raise ValueError("sample_count 必须大于 0")
        if not isinstance(self.regression_metrics, Mapping):
            raise TypeError("regression_metrics 必须为 Mapping")
        for key, value in self.regression_metrics.items():
            if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value):
                raise ValueError("regression_metrics 必须为有限数值映射")
