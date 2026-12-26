"""Convert ChatGPT export messages into evidence-linked timeline event proposals.

Read-only source handling. This module never writes to GrowthMentor databases,
never calls an LLM, and never treats assistant text as personal evidence.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from app.core.value_codec import (
    canonical_json_bytes as _json_bytes,
    sha256_bytes as _sha,
    utc_iso_z as utc_now,
    write_sorted_json as _write_json,
)
from app.ingestion.multisource_contract_v1_1 import (
    CaptureEnvelope,
    ContentBlock,
    DomainProposal,
    SourceAnchor,
    from_bytes,
    safe_manifest,
)


SCHEMA_VERSION = "1.2.0"
DEFAULT_DEVICE_ID = "device_not_reported"

# Only explicit activity/result language produces a timeline proposal.
# Questions, wishes, generic conversation and assistant responses are not events.
_EVENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("observed_test_result", re.compile(
        r"(?:\b\d+\s+passed\b|\b\d+\s+failed\b|\bEXIT_CODE\s*[:=]\s*0\b|"
        r"\b(?:PYTHON_COMPILE_PASS|TARGETED_REGRESSION_PASS|INSTALL_PASS)\b)", re.I)),
    ("failure", re.compile(
        r"(?:失败|报错|异常|崩溃|超时|卡住|未通过|回滚|安装失败|运行失败|挂了|\bFAILED\b|\bROLLBACK\b|\bERROR\b)", re.I)),
    ("completed", re.compile(
        r"(?:已经完成|已完成|完成了|测试通过|回归通过|安装成功|运行成功|修复完成|已修复|"
        r"已经跑通|已跑通|跑通了|已实现|实现了|已提交|已发布|已交付|\bPASS\b|\bPASSED\b)", re.I)),
    ("decision", re.compile(
        r"(?:我决定|我们决定|决定采用|决定使用|最终选择|确定采用|确定使用|保持现有|冻结|改为|改成|不再新增|采用方案)", re.I)),
    ("reflection", re.compile(
        r"(?:复盘|反思|根因是|原因是|我发现|发现问题|得到的教训|经验教训|总结出)", re.I)),
    ("plan", re.compile(
        r"(?:下一步计划|计划在|准备开始|准备做|打算|计划|下一步要|将要|明天要|后续要|待完成)", re.I)),
)

_QUESTION_START = re.compile(r"^\s*(?:为什么|怎么|如何|是否|能不能|可不可以|有没有|是什么|哪一个|哪些|请问)")
_NEGATED_HONORIFIC = re.compile(
    r"(?:不要写|不要|别写|不写|不是|并非|不想要|避免|禁止|不能写).{0,24}(?:名誉博士|荣誉博士|荣誉称号|院士|教授头衔|世界级大师)",
    re.I,
)
_HONORIFIC_TERMS = re.compile(r"(?:名誉博士|荣誉博士|荣誉称号|院士|世界级大师)")
_DISALLOWED_INFLATED_CLAIM = re.compile(r"(?:名誉博士|荣誉博士|世俗的名誉|世俗的荣誉)")
_POSITIVE_SELF_CLAIM = re.compile(
    r"(?:我(?:获得|获授|被授予|取得|获评|担任|受聘为)|本人(?:获得|获授|被授予|取得|获评|担任|受聘为))"
)
_TEAM_ACTION = re.compile(r"(?:我们(?:已经|已|完成|修复|实现|提交|发布|决定)|团队(?:已经|已|完成|通过))")
_LOG_MARKER = re.compile(
    r"(?:Traceback \(most recent call last\)|\bpytest\b|\bEXIT_CODE\b|\bHASH_PASS\b|"
    r"\bCOMPILE_PASS\b|\bREGRESSION\b|\bINSTALL(?:ER)? (?:FAILED|PASS)\b|"
    r"\b\d+ passed in \d+(?:\.\d+)?s\b)", re.I
)

_ISO_DATETIME = re.compile(
    r"(?<!\d)(20\d{2}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2}))(?!\w)"
)
_DATE_NUMERIC = re.compile(r"(?<!\d)(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?!\d)")


def _epoch_or_iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        raw = str(value).strip()
        if not raw:
            return None
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _load_export(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        conversations = payload
    elif isinstance(payload, dict) and isinstance(payload.get("conversations"), list):
        conversations = payload["conversations"]
    elif isinstance(payload, dict) and ("mapping" in payload or "messages" in payload):
        conversations = [payload]
    else:
        raise ValueError("ChatGPT 导出必须是 conversations.json 数组或单个 conversation 对象")
    return [item for item in conversations if isinstance(item, dict)]


def _content_parts(content: Any) -> list[Any]:
    if isinstance(content, str):
        return [content] if content else []
    if not isinstance(content, dict):
        return []
    parts = content.get("parts")
    if isinstance(parts, list):
        return parts
    for key in ("text", "transcript", "result"):
        if isinstance(content.get(key), str) and content[key]:
            return [content[key]]
    return []


def _part_type(part: Any) -> str:
    if isinstance(part, str):
        return "text"
    if not isinstance(part, dict):
        return "structured"
    kind = " ".join(str(part.get(k) or "") for k in ("content_type", "type", "kind")).lower()
    if "image" in kind or any(k in part for k in ("image_asset_pointer", "image_url")):
        return "image"
    if "audio" in kind or "transcription" in kind or any(k in part for k in ("audio_asset_pointer", "audio_url")):
        return "audio"
    if "video" in kind or "frame" in kind:
        return "video"
    if ("text" in kind or isinstance(part.get("text"), str) or isinstance(part.get("transcript"), str)):
        return "text"
    if any(k in part for k in ("file_id", "file_name", "attachment", "asset_pointer")):
        return "attachment"
    return "structured"


def _part_text(part: Any) -> str:
    if isinstance(part, str):
        return part
    if isinstance(part, dict):
        for key in ("text", "transcript", "caption"):
            if isinstance(part.get(key), str):
                return part[key]
    return ""


def _iter_messages(conversation: dict[str, Any]) -> list[dict[str, Any]]:
    mapping = conversation.get("mapping")
    rows: list[dict[str, Any]] = []
    if isinstance(mapping, dict):
        for node_id, node in mapping.items():
            if not isinstance(node, dict):
                continue
            message = node.get("message")
            if not isinstance(message, dict):
                continue
            author = message.get("author") if isinstance(message.get("author"), dict) else {}
            rows.append({
                "node_id": str(node_id),
                "message_id": str(message.get("id") or node_id),
                "parent_id": node.get("parent"),
                "children": list(node.get("children") or []),
                "role": str(author.get("role") or "unknown"),
                "author_name": author.get("name"),
                "content": message.get("content"),
                "create_time": message.get("create_time"),
                "update_time": message.get("update_time"),
                "metadata": message.get("metadata") if isinstance(message.get("metadata"), dict) else {},
            })
    elif isinstance(conversation.get("messages"), list):
        for index, message in enumerate(conversation["messages"]):
            if not isinstance(message, dict):
                continue
            author = message.get("author") if isinstance(message.get("author"), dict) else {}
            rows.append({
                "node_id": str(message.get("node_id") or message.get("id") or index),
                "message_id": str(message.get("id") or message.get("node_id") or index),
                "parent_id": message.get("parent_id"),
                "children": list(message.get("children") or []),
                "role": str(message.get("role") or author.get("role") or "unknown"),
                "author_name": author.get("name"),
                "content": message.get("content"),
                "create_time": message.get("create_time"),
                "update_time": message.get("update_time"),
                "metadata": message.get("metadata") if isinstance(message.get("metadata"), dict) else {},
            })
    # Preserve all branches; sorting is for deterministic output only, not path selection.
    rows.sort(key=lambda r: (_epoch_or_iso(r.get("create_time")) or "", r["node_id"]))
    return rows


def _evidence_text_for_candidate(text: str) -> str:
    # ChatGPT selection wrappers contain quoted prior content. Only the user's
    # explicit request portion is authored by the user for this purpose.
    marker = "## My request:"
    if marker in text and "## Selected text" in text:
        return text.split(marker, 1)[1]
    return text


def _split_segments(text: str) -> list[str]:
    segments: list[str] = []
    in_fence = False
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        # Markdown blockquotes are quoted source material, not automatically
        # the user's own event statement.
        if stripped.startswith(">"):
            continue
        if in_fence:
            # Keep only unmistakable runtime/test output from code fences.
            if not _LOG_MARKER.search(stripped):
                continue
        line = stripped
        if len(line) > 500:
            chunks = re.split(r"(?<=[。！？；])\s*", line)
        else:
            chunks = [line]
        segments.extend(chunk.strip() for chunk in chunks if chunk.strip())
    return segments


def _classify_segment(segment: str) -> str | None:
    if not segment or len(segment) < 5:
        return None
    if _NEGATED_HONORIFIC.search(segment) or _DISALLOWED_INFLATED_CLAIM.search(segment):
        return None
    # Mentioning a title or award is not itself evidence that the user holds it.
    if _HONORIFIC_TERMS.search(segment) and not _POSITIVE_SELF_CLAIM.search(segment):
        return None
    if _QUESTION_START.search(segment) and not _LOG_MARKER.search(segment):
        return None
    for event_kind, pattern in _EVENT_PATTERNS:
        if pattern.search(segment):
            return event_kind
    return None


def _candidate_segment(text: str) -> tuple[str, str] | None:
    segments = _split_segments(text)
    # Prefer compact test-summary lines over repeated per-test PASS lines.
    for segment in segments:
        if re.search(r"\b\d+\s+passed in \d+(?:\.\d+)?s\b", segment, re.I):
            return "observed_test_result", segment
    found = [(kind, segment) for segment in segments if (kind := _classify_segment(segment))]
    if not found:
        return None
    # One proposal per message avoids turning every log line into a separate event.
    priority = {"failure": 0, "observed_test_result": 1, "completed": 2, "decision": 3, "reflection": 4, "plan": 5}
    found.sort(key=lambda item: (priority[item[0]], len(item[1])))
    return found[0]


def _explicit_event_time(quote: str) -> tuple[str | None, str | None, str]:
    """Return (UTC timestamp, date-only, basis); never use chat message time here."""
    stamps = list(dict.fromkeys(_ISO_DATETIME.findall(quote)))
    if len(stamps) == 1:
        raw = stamps[0]
        iso = _epoch_or_iso(raw.replace(" ", "T", 1))
        if iso:
            return iso, None, "explicit_timestamp_in_quote"
        return None, None, "explicit_timestamp_timezone_unresolved"
    if len(stamps) > 1:
        return None, None, "multiple_timestamps_unresolved"
    dates: list[str] = []
    for match in _DATE_NUMERIC.finditer(quote):
        y, m, d = map(int, match.groups())
        try:
            dates.append(date(y, m, d).isoformat())
        except ValueError:
            continue
    dates = list(dict.fromkeys(dates))
    if len(dates) == 1:
        return None, dates[0], "explicit_date_only"
    if len(dates) > 1:
        return None, None, "multiple_dates_unresolved"
    return None, None, "message_time_only_or_unknown"


def _actor_attribution(quote: str) -> tuple[str, str, str]:
    if re.match(r"^\s*(?:我|本人)(?:已经|已|刚刚|今天|昨天|成功|完成|修复|实现|运行|提交|发布|选择|决定|通过|搭建|开发|构建)", quote):
        return "USER", "user_self_report", "user_asserted"
    if _TEAM_ACTION.search(quote):
        return "TEAM", "team_report", "source_backed_unverified"
    if _LOG_MARKER.search(quote):
        return "UNKNOWN", "pasted_runtime_output", "source_backed_unverified"
    return "UNKNOWN", "user_message_unattributed", "unverified_historical"


def _stable_id(prefix: str, *parts: str) -> str:
    raw = "\0".join(str(x) for x in parts)
    return prefix + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


@dataclass
class ImportBatch:
    batch_id: str
    captured_at: str
    captures: list[dict[str, Any]] = field(default_factory=list)
    content_blocks: list[dict[str, Any]] = field(default_factory=list)
    proposals: list[dict[str, Any]] = field(default_factory=list)
    raw_messages: list[dict[str, Any]] = field(default_factory=list)
    timeline_rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    source_sha256: str = ""
    source_files: dict[str, str] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        roles: dict[str, int] = {}
        chat_rows = [r for r in self.raw_messages if r.get("record_type") != "form_submission"]
        form_rows = [r for r in self.raw_messages if r.get("record_type") == "form_submission"]
        for row in chat_rows:
            role = str(row.get("role") or "unknown")
            roles[role] = roles.get(role, 0) + 1
        conversations = {str(r.get("conversation_id")) for r in chat_rows if r.get("conversation_id")}
        return {
            "schema_version": SCHEMA_VERSION,
            "batch_id": self.batch_id,
            "captured_at": self.captured_at,
            "source_sha256": self.source_sha256,
            "source_files_sha256": self.source_files,
            "conversation_count": len(conversations),
            "message_count": len(chat_rows),
            "form_submission_count": len(form_rows),
            "role_counts": roles,
            "capture_count": len(self.captures),
            "content_block_count": len(self.content_blocks),
            "proposal_count": len(self.proposals),
            "timeline_row_count": len(self.timeline_rows),
            "error_count": len(self.errors),
            "database_writes": 0,
            "assistant_messages_used_as_personal_evidence": 0,
            "proposals_require_human_provenance_review": True,
        }


def convert_chatgpt_export(payload: Any, *, source_bytes: bytes | None = None,
                           captured_at: str | None = None,
                           device_id: str = DEFAULT_DEVICE_ID) -> ImportBatch:
    captured_at = captured_at or utc_now()
    conversations = _load_export(payload)
    if source_bytes is None:
        source_bytes = _json_bytes(payload)
    source_hash = _sha(source_bytes)
    batch = ImportBatch(
        batch_id="chatbatch_" + source_hash[:24], captured_at=captured_at,
        source_sha256=source_hash,
        source_files={"conversations.json": source_hash},
    )

    for conv_index, conversation in enumerate(conversations):
        conversation_id = str(conversation.get("id") or conversation.get("conversation_id") or f"conversation_{conv_index}")
        conversation_title = str(conversation.get("title") or "")[:300]
        for message in _iter_messages(conversation):
            role = message["role"].lower()
            message_id = message["message_id"]
            source_event_id = f"{conversation_id}:{message_id}"
            message_created_at = _epoch_or_iso(message.get("create_time"))
            message_updated_at = _epoch_or_iso(message.get("update_time"))
            parts = _content_parts(message.get("content"))
            text_parts = [text for part in parts if (text := _part_text(part)).strip()]
            full_text = "\n".join(text_parts).strip()
            raw_record = {
                "conversation_id": conversation_id,
                "conversation_title": conversation_title,
                "node_id": message["node_id"],
                "message_id": message_id,
                "parent_id": message.get("parent_id"),
                "children": message.get("children") or [],
                "role": role,
                "author_name": message.get("author_name"),
                "message_created_at": message_created_at,
                "message_updated_at": message_updated_at,
                "content": message.get("content"),
                "metadata": message.get("metadata") or {},
            }
            raw_ref = f"raw_messages.jsonl#{conversation_id}:{message_id}"
            batch.raw_messages.append(raw_record)
            raw_bytes = _json_bytes(raw_record)
            candidate = _candidate_segment(_evidence_text_for_candidate(full_text)) if role == "user" else None
            explicit_at = explicit_date = None
            time_basis = "not_an_event"
            actor, provenance_class, trust_class = ("AGENT" if role == "assistant" else "UNKNOWN", "non_user_role", "unverified_historical")
            if candidate:
                event_kind, quote = candidate
                explicit_at, explicit_date, time_basis = _explicit_event_time(quote)
                actor, provenance_class, trust_class = _actor_attribution(quote)
            else:
                event_kind, quote = "", ""

            envelope = from_bytes(
                content=raw_bytes,
                source_system="chatgpt_export",
                source_event_id=source_event_id,
                device_id=device_id,
                captured_at=captured_at,
                source_locator=f"chatgpt-export://conversation/{conversation_id}/message/{message_id}",
                mime_type="application/json",
                privacy_scope="PRIVATE_LOCAL",
                actor_attribution="USER" if role == "user" else ("AGENT" if role == "assistant" else "UNKNOWN"),
                ingest_method="chatgpt_export_import",
                consent_basis="explicit_user_export",
                occurred_at=message_created_at,
                origin_timezone="UTC",
                original_name="conversations.json",
                source_version=message_updated_at,
                raw_asset_ref=raw_ref,
            )
            batch.captures.append(asdict(envelope))

            block_ids: list[str] = []
            if parts:
                for part_index, part in enumerate(parts):
                    block_type = _part_type(part)
                    block_id = _stable_id("blk_", source_event_id, str(part_index), block_type)
                    selector = {
                        "conversation_id": conversation_id,
                        "message_id": message_id,
                        "node_id": message["node_id"],
                        "parent_id": message.get("parent_id"),
                        "child_ids": message.get("children") or [],
                        "role": role,
                        "message_created_at": message_created_at,
                        "part_index": part_index,
                        "conversation_title": conversation_title,
                    }
                    block = ContentBlock(
                        block_id=block_id,
                        capture_id=envelope.capture_id,
                        block_type=block_type,
                        source_anchor=SourceAnchor("message_id", selector),
                        content_ref=f"{raw_ref}/content/parts/{part_index}",
                        extraction_method="chatgpt_export_native_part",
                        confidence=1.0 if block_type == "text" else None,
                        ordinal=part_index,
                    )
                    batch.content_blocks.append({**asdict(block), "source_role": role})
                    if block_type == "text":
                        block_ids.append(block_id)
            elif full_text:
                block_id = _stable_id("blk_", source_event_id, "text")
                block = ContentBlock(
                    block_id=block_id, capture_id=envelope.capture_id,
                    block_type="text",
                    source_anchor=SourceAnchor("message_id", {
                        "conversation_id": conversation_id, "message_id": message_id,
                        "role": role, "message_created_at": message_created_at,
                    }),
                    content_ref=f"{raw_ref}/content", extraction_method="chatgpt_export_native_text",
                    confidence=1.0, ordinal=0,
                )
                batch.content_blocks.append({**asdict(block), "source_role": role})
                if role == "user":
                    block_ids.append(block_id)

            if candidate and block_ids:
                proposal_id = _stable_id("prop_", source_event_id, event_kind, quote)
                timeline_at = explicit_at or explicit_date or message_created_at
                timeline_kind = (
                    "event_timestamp" if explicit_at else
                    "event_date" if explicit_date else
                    "chat_recorded_at_not_event_time" if message_created_at else
                    "time_unknown"
                )
                fields = {
                    "event_kind": event_kind,
                    "title": quote[:120],
                    "description": quote,
                    "evidence_quote": quote,
                    "source_conversation_id": conversation_id,
                    "source_conversation_title": conversation_title,
                    "source_message_id": message_id,
                    "source_node_id": message["node_id"],
                    "source_parent_id": message.get("parent_id"),
                    "source_children": message.get("children") or [],
                    "message_created_at": message_created_at,
                    "event_occurred_at": explicit_at,
                    "event_occurred_date": explicit_date,
                    "timeline_at": timeline_at,
                    "timeline_time_kind": timeline_kind,
                    "temporal_basis": time_basis,
                    "actor_attribution": actor,
                    "provenance_class": provenance_class,
                    "trust_class": trust_class,
                    "review_status": "PENDING_HUMAN_PROVENANCE_REVIEW",
                    "memory_eligible": False,
                    "quote_verified": True,
                    "semantic_verified": False,
                    "source_ref": envelope.source_locator,
                    "capture_id": envelope.capture_id,
                    "eligibility_reason": "Chat message is a source record, not independent proof of the described event.",
                }
                proposal = DomainProposal(
                    proposal_id=proposal_id,
                    target_entity_type="event",
                    evidence_block_ids=tuple(block_ids),
                    proposed_fields=fields,
                    confidence=None,
                    review_state="PROPOSED",
                    mapped_record_id=None,
                )
                batch.proposals.append({**asdict(proposal), "source_role": role})
                batch.timeline_rows.append({
                    "proposal_id": proposal_id,
                    "timeline_at": timeline_at or "",
                    "timeline_time_kind": timeline_kind,
                    "event_kind": event_kind,
                    "title": quote[:120],
                    "actor_attribution": actor,
                    "trust_class": trust_class,
                    "review_status": "PENDING_HUMAN_PROVENANCE_REVIEW",
                    "conversation_title": conversation_title,
                    "conversation_id": conversation_id,
                    "message_id": message_id,
                    "message_created_at": message_created_at or "",
                    "event_occurred_at": explicit_at or "",
                    "event_occurred_date": explicit_date or "",
                    "evidence_quote": quote,
                })

    return batch


def convert_chatgpt_file(input_path: str | Path, *, captured_at: str | None = None) -> ImportBatch:
    path = Path(input_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    source_bytes = path.read_bytes()
    payload = json.loads(source_bytes.decode("utf-8-sig"))
    return convert_chatgpt_export(payload, source_bytes=source_bytes, captured_at=captured_at)


def validate_batch(batch: ImportBatch) -> None:
    """Validate every capture/block/proposal reference before emitting files."""
    captures = {item["capture_id"]: item for item in batch.captures}
    if len(captures) != len(batch.captures):
        raise ValueError("duplicate capture_id in batch")
    blocks_by_capture: dict[str, list[ContentBlock]] = {}
    for item in batch.content_blocks:
        raw = dict(item)
        raw.pop("source_role", None)
        raw["source_anchor"] = SourceAnchor(**raw["source_anchor"])
        block = ContentBlock(**raw)
        blocks_by_capture.setdefault(block.capture_id, []).append(block)
    proposals_by_capture: dict[str, list[DomainProposal]] = {}
    for item in batch.proposals:
        raw = dict(item)
        raw.pop("source_role", None)
        raw["evidence_block_ids"] = tuple(raw["evidence_block_ids"])
        proposal = DomainProposal(**raw)
        capture_id = str(proposal.proposed_fields.get("capture_id") or "")
        if capture_id not in captures:
            raise ValueError(f"proposal references missing capture: {proposal.proposal_id}")
        proposals_by_capture.setdefault(capture_id, []).append(proposal)
    for capture_id, capture in captures.items():
        env = CaptureEnvelope(**capture)
        safe_manifest(env, blocks_by_capture.get(capture_id, []), proposals_by_capture.get(capture_id, []))
    if set(blocks_by_capture) - set(captures):
        raise ValueError("content block references missing capture")


def write_batch(batch: ImportBatch, output_dir: str | Path) -> dict[str, Any]:
    validate_batch(batch)
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    _write_json(out / "batch_manifest.json", batch.summary())
    _write_jsonl(out / "captures.jsonl", batch.captures)
    _write_jsonl(out / "content_blocks.jsonl", batch.content_blocks)
    _write_jsonl(out / "domain_proposals.jsonl", batch.proposals)
    _write_jsonl(out / "raw_messages.jsonl", batch.raw_messages)
    _write_jsonl(out / "errors.jsonl", batch.errors)
    _write_csv(out / "timeline_preview.csv", batch.timeline_rows)
    review_rows = [{
        "proposal_id": row["proposal_id"],
        "review_decision": "pending",
        "reviewer": "",
        "confirmation_basis": "",
        "evidence_ref": row["proposed_fields"].get("source_ref", ""),
        "review_note": "",
        "evidence_quote": row["proposed_fields"].get("evidence_quote", ""),
        "actor_attribution": row["proposed_fields"].get("actor_attribution", "UNKNOWN"),
        "timeline_at": row["proposed_fields"].get("timeline_at", ""),
    } for row in batch.proposals]
    _write_csv(out / "review_template.csv", review_rows)
    report = {
        "summary": batch.summary(),
        "files": ["batch_manifest.json", "captures.jsonl", "content_blocks.jsonl",
                  "domain_proposals.jsonl", "raw_messages.jsonl", "timeline_preview.csv",
                  "review_template.csv", "errors.jsonl"],
        "write_policy": "staging files only; no authoritative database writes",
    }
    _write_json(out / "IMPORT_REPORT.json", report)
    return report


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(rows[0].keys()) if rows else ["proposal_id", "timeline_at", "title", "review_status"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
