from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .enums import ActorAttribution, PrivacyScope, TrustClass
from app.modeling.contracts import ModelRequest, ModelResponse


@dataclass(frozen=True)
class SourceRef:
    source_id: str
    source_system: str
    source_locator: str
    content_hash: str
    revision: str = "1"
    trust_class: TrustClass = TrustClass.UNVERIFIED
    actor_attribution: ActorAttribution = ActorAttribution.UNKNOWN
    privacy_scope: PrivacyScope = PrivacyScope.PRIVATE_LOCAL


@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    source_ref: SourceRef
    locator: str
    claim_type: str
    quote_hash: str | None = None


@dataclass(frozen=True)
class TaskRequest:
    task_id: str
    intent: str
    input_refs: tuple[SourceRef, ...] = ()
    requested_capabilities: tuple[str, ...] = ()
    idempotency_key: str | None = None


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    run_id: str
    status: str
    summary: str
    evidence_refs: tuple[EvidenceRef, ...] = ()
    artifact_refs: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
