"""Canonical cross-domain feedback contracts for GrowthMentor 2.0."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from uuid import uuid4

from ..core.clock import utc_iso_seconds as utc_now

DOMAINS = frozenset({"personal", "project", "skill"})
ERROR_STATUSES = frozenset({"open", "analyzing", "candidate_fixed", "verified", "resolved", "reopened", "withdrawn"})
REFLECTION_STATUSES = frozenset({"draft", "candidate", "verified", "disputed", "retracted"})


def _validate_subject(domain_type: str, domain_id: str, title: str) -> None:
    if domain_type not in DOMAINS:
        raise ValueError(f"Unsupported domain_type: {domain_type}")
    if not domain_id.strip() or not title.strip():
        raise ValueError("domain_id and title are required")


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


@dataclass(frozen=True)
class ErrorRecord:
    domain_type: str
    domain_id: str
    title: str
    error_category: str
    expected_result: str = ""
    actual_result: str = ""
    error_description: str = ""
    severity: str = "medium"
    source_refs: str = "[]"
    evidence_refs: str = "[]"
    task_id: str = ""
    run_id: str = ""
    skill_version: str = ""
    root_cause_hypothesis: str = ""
    repair_candidate: str = ""
    status: str = "open"
    error_id: str = ""
    created_at: str = ""

    def normalized(self) -> "ErrorRecord":
        _validate_subject(self.domain_type, self.domain_id, self.title)
        if self.status not in ERROR_STATUSES:
            raise ValueError(f"Unsupported error status: {self.status}")
        return ErrorRecord(**{**asdict(self), "error_id": self.error_id or _id("err"), "created_at": self.created_at or utc_now()})


@dataclass(frozen=True)
class ReflectionRecord:
    domain_type: str
    domain_id: str
    title: str
    reflection_type: str = "general"
    context: str = ""
    observation: str = ""
    what_worked: str = ""
    what_failed: str = ""
    why_hypothesis: str = ""
    lessons_candidate: str = ""
    next_actions: str = ""
    trigger_refs: str = "[]"
    evidence_refs: str = "[]"
    confidence: float = 0.0
    status: str = "candidate"
    reflection_id: str = ""
    created_at: str = ""

    def normalized(self) -> "ReflectionRecord":
        _validate_subject(self.domain_type, self.domain_id, self.title)
        if self.status not in REFLECTION_STATUSES:
            raise ValueError(f"Unsupported reflection status: {self.status}")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        return ReflectionRecord(**{**asdict(self), "reflection_id": self.reflection_id or _id("ref"), "created_at": self.created_at or utc_now()})
