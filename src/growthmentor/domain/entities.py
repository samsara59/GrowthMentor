from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from growthmentor.core.contracts import EvidenceRef, SourceRef
from growthmentor.core.enums import ActorAttribution, TrustClass


@dataclass(frozen=True)
class RawAsset:
    asset_id: str
    source_ref: SourceRef
    media_type: str
    size_bytes: int
    storage_uri: str
    immutable: bool = True


@dataclass(frozen=True)
class KnowledgeCard:
    card_id: str
    card_type: str
    title: str
    body: str
    evidence_refs: tuple[EvidenceRef, ...]
    trust_class: TrustClass
    confidence: float | None = None
    caveats: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExperienceCandidate:
    experience_id: str
    occurred_at: str | None
    context: str
    task: str
    actions: tuple[str, ...]
    outcomes: tuple[str, ...]
    actor_attribution: ActorAttribution
    evidence_refs: tuple[EvidenceRef, ...]
    confidence: float | None = None
    counter_evidence_refs: tuple[EvidenceRef, ...] = ()


@dataclass(frozen=True)
class StrengthHypothesis:
    strength_id: str
    label: str
    hypothesis: str
    evidence_refs: tuple[EvidenceRef, ...]
    counter_evidence_refs: tuple[EvidenceRef, ...] = ()
    confidence: float | None = None
    validation_experiments: tuple[str, ...] = ()


@dataclass(frozen=True)
class ErrorCase:
    error_id: str
    task_id: str
    expected_behavior: str
    actual_behavior: str
    failure_class: str
    evidence_refs: tuple[EvidenceRef, ...]
    status: str = "open"


@dataclass(frozen=True)
class ReflectionRecord:
    reflection_id: str
    related_task_ids: tuple[str, ...]
    observation: str
    cause_hypotheses: tuple[str, ...]
    lessons: tuple[str, ...]
    next_actions: tuple[str, ...]
    evidence_refs: tuple[EvidenceRef, ...]


@dataclass(frozen=True)
class SkillManifest:
    skill_id: str
    version: str
    name_zh: str
    description: str
    input_schema: Mapping[str, Any]
    output_schema: Mapping[str, Any]
    permissions: tuple[str, ...]
    quality_gates: tuple[str, ...]
    evaluation_cases: tuple[str, ...]
    release_state: str = "draft"


@dataclass(frozen=True)
class EvaluationGate:
    passed: bool
    regression_detected: bool
    lineage_complete: bool
    permissions_ok: bool
    sample_count: int
    evaluator_version: str
    metrics: Mapping[str, float] = field(default_factory=dict)
