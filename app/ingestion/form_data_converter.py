"""Convert user-entered GrowthMentor form submissions to V1.1 proposals.

The converter is additive and staging-only. User-editable fields cannot set a
proposal to VERIFIED or make it eligible for memory ingestion.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any, Iterable

from app.core.value_codec import canonical_json_bytes as _canonical, sha256_bytes, utc_iso_z as _now
from app.ingestion.multisource_contract_v1_1 import (
    ContentBlock, DomainProposal, SourceAnchor, from_bytes,
)

SCHEMA_VERSION = "1.2.0"
# Single-object pages may omit entity_type; multi-object pages must send it explicitly.
PAGE_ENTITY_DEFAULTS = {
    "growth.profile": "person",
    "growth.life_timeline": "event",
    "growth.work_experience": "experience",
    "growth.experience_detail": "experience",
    "growth.patterns": "reflection",
    "growth.strengths": "strength",
    "growth.knowledge_methods": "knowledge",
    "growth.personal_errors": "feedback",
    "growth.personal_reflections": "reflection",
    "projects.project_overview": "project",
    "projects.project_charter": "project",
    "projects.project_command": "project",
    "projects.project_timeline": "event",
    "projects.project_tasks": "work_item",
    "projects.project_decisions": "decision",
    "projects.project_risks": "risk",
    "projects.project_deliverables": "deliverable",
    "projects.project_evidence": "evidence",
    "projects.project_errors": "feedback",
    "projects.project_reflections": "reflection",
    "projects.cross_project_experience": "experience",
    "autonomous.task_center": "work_item",
    "autonomous.ai_employees": "agent",
    "autonomous.workflow_designer": "workflow",
    "autonomous.live_execution": "workflow_run",
    "autonomous.quality_recovery": "feedback",
    "autonomous.delivery_center": "deliverable",
    "knowledge_data.knowledge_overview": "knowledge",
    "knowledge_data.data_source_catalog": "data_source",
    "knowledge_data.ingestion_workbench": "data_source",
    "knowledge_data.library": "knowledge",
    "knowledge_data.theory_history": "knowledge",
    "knowledge_data.evidence_center": "evidence",
    "knowledge_data.lineage_quality": "data_source",
    "skills.skill_overview": "skill",
    "skills.skill_registry": "skill",
    "skills.skill_workshop": "skill",
    "skills.skill_quality": "evaluation",
    "skills.skill_errors": "feedback",
    "skills.skill_reflections": "reflection",
    "skills.skill_versions": "skill_version",
    "rsi.rsi_overview": "rsi_cycle",
    "rsi.cross_domain_feedback": "feedback",
    "rsi.root_cause": "feedback",
    "rsi.candidate_lab": "rsi_cycle",
    "rsi.evolution_tracks": "rsi_cycle",
    "rsi.independent_eval": "evaluation",
    "rsi.release_rollback": "evaluation",
    "settings.system_status": "data_source",
    "settings.model_gateway": "model_route",
    "settings.tool_connectors": "tool_grant",
    "settings.device_sync": "data_source",
    "settings.privacy": "tool_grant",
    "settings.storage_backup": "data_source",
    "settings.system_logs": "event",
}
ALLOWED_ENTITY_TYPES = frozenset({
    "person", "project", "goal", "work_item", "milestone", "event", "decision",
    "risk", "deliverable", "source", "data_source", "evidence", "experience",
    "knowledge", "strength", "feedback", "reflection", "skill", "skill_version",
    "agent", "agent_skill_grant", "workflow", "workflow_run", "evaluation",
    "rsi_cycle", "model_route", "tool_grant",
})
_RESERVED_FIELDS = {
    "id", "record_id", "mapped_record_id", "review_state", "review_status",
    "trust_class", "memory_eligible", "quote_verified", "semantic_verified",
    "provenance", "source_ref", "capture_id", "created_at", "updated_at",
}


def _stable(prefix: str, value: bytes) -> str:
    return prefix + sha256_bytes(value)[:24]


def convert_form_submission(record: dict[str, Any], *, captured_at: str | None = None,
                             device_id: str = "device_not_reported") -> dict[str, Any]:
    if not isinstance(record, dict):
        raise TypeError("form submission must be an object")
    source_page = str(record.get("source_page") or "unknown_page")
    entity_type = str(record.get("entity_type") or PAGE_ENTITY_DEFAULTS.get(source_page) or "").strip()
    if entity_type not in ALLOWED_ENTITY_TYPES:
        raise ValueError(f"unsupported entity_type: {entity_type!r}")
    fields = record.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("form submission fields must be a non-empty object")
    safe_fields = {str(k): v for k, v in fields.items() if str(k) not in _RESERVED_FIELDS}
    if not safe_fields:
        raise ValueError("form submission contains no usable business fields")

    captured_at = captured_at or _now()
    submitted_at = str(record.get("submitted_at") or captured_at)
    actor_value = str(record.get("actor_attribution") or "UNKNOWN").upper()
    if actor_value not in {"USER", "TEAM", "AGENT", "EXTERNAL_AUTHOR", "UNKNOWN"}:
        raise ValueError(f"invalid actor_attribution: {actor_value}")
    form_id = str(record.get("form_id") or _stable("form_", _canonical(record)))
    raw_payload = {
        "form_id": form_id,
        "entity_type": entity_type,
        "fields": safe_fields,
        "source_page": source_page,
        "submitted_at": submitted_at,
        "occurred_at": record.get("occurred_at"),
        "actor_attribution": actor_value,
        "project_id": str(record.get("project_id") or ""),
        "evidence_text": str(record.get("evidence_text") or ""),
    }
    raw_bytes = _canonical(raw_payload)
    source_version = str(record.get("source_version") or sha256_bytes(raw_bytes))
    envelope = from_bytes(
        content=raw_bytes,
        source_system="growthmentor_form",
        source_event_id=form_id,
        device_id=device_id,
        captured_at=captured_at,
        source_locator=f"growthmentor-form://{raw_payload['source_page']}/{form_id}",
        mime_type="application/json",
        privacy_scope="PRIVATE_LOCAL",
        actor_attribution=raw_payload["actor_attribution"],
        ingest_method="native_form_submission",
        consent_basis="explicit_user_form_submission",
        occurred_at=submitted_at if _has_timezone(submitted_at) else None,
        origin_timezone="UTC" if _has_timezone(submitted_at) else None,
        original_name="form_submission.json",
        source_version=source_version,
        raw_asset_ref=f"raw_messages.jsonl#form_submission:{form_id}:{source_version}",
    )
    block_id = _stable("blk_", (envelope.capture_id + ":root").encode("utf-8"))
    block = ContentBlock(
        block_id=block_id,
        capture_id=envelope.capture_id,
        block_type="structured",
        source_anchor=SourceAnchor("json_path", {"path": "$", "field_names": sorted(safe_fields)}),
        content_ref=f"raw_messages.jsonl#form_submission:{form_id}:{source_version}",
        extraction_method="native_form_field_mapping",
        confidence=1.0,
        ordinal=0,
    )
    proposed_fields = dict(safe_fields)
    proposed_fields.update({
        "source_page": raw_payload["source_page"],
        "project_id": raw_payload["project_id"],
        "form_submitted_at": submitted_at,
        "event_occurred_at_raw": raw_payload["occurred_at"],
        "actor_attribution": raw_payload["actor_attribution"],
        "evidence_quote": raw_payload["evidence_text"],
        "source_ref": envelope.source_locator,
        "capture_id": envelope.capture_id,
        "review_status": "PENDING_HUMAN_PROVENANCE_REVIEW",
        "memory_eligible": False,
        "quote_verified": bool(raw_payload["evidence_text"]),
        "semantic_verified": False,
    })
    proposal = DomainProposal(
        proposal_id=_stable("prop_", (envelope.capture_id + ":" + entity_type).encode("utf-8")),
        target_entity_type=entity_type,
        evidence_block_ids=(block_id,),
        proposed_fields=proposed_fields,
        confidence=None,
        review_state="PROPOSED",
        mapped_record_id=None,
    )
    return {
        "capture": asdict(envelope),
        "content_blocks": [asdict(block)],
        "proposal": asdict(proposal),
        "raw_form": raw_payload,
    }


def convert_form_records(records: Iterable[dict[str, Any]], *, captured_at: str | None = None) -> list[dict[str, Any]]:
    stamp = captured_at or _now()
    return [convert_form_submission(record, captured_at=stamp) for record in records]


def _has_timezone(value: str) -> bool:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None
    except (TypeError, ValueError):
        return False
