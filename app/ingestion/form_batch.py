"""Form ingestion shared by the CLI, file picker and local inbox."""

from __future__ import annotations

import io
import json
from collections.abc import Iterable
from pathlib import Path

from app.core.value_codec import sha256_bytes, sha256_text, sha256_file
from app.ingestion.chat_history_event_converter import (
    ImportBatch,
    utc_now,
    convert_chatgpt_file,
    write_batch,
)
from app.ingestion.form_data_converter import convert_form_submission


def parse_form_lines(lines: Iterable[str], *, object_error: str) -> list[dict]:
    rows = []
    for line_no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(object_error.format(line_no=line_no))
        rows.append(row)
    return rows


def add_form_file(batch: ImportBatch, path: Path, *, object_error: str) -> None:
    """Use the same bytes for both the source digest and the staged records."""
    raw = path.read_bytes()
    with io.StringIO(raw.decode("utf-8-sig"), newline=None) as lines:
        rows = parse_form_lines(lines, object_error=object_error)
    batch.source_files[path.name] = sha256_bytes(raw)
    # Existing batch IDs include the default JSON whitespace.
    batch.source_sha256 = sha256_text(
        json.dumps(batch.source_files, ensure_ascii=False, sort_keys=True)
    )
    batch.batch_id = "ingestbatch_" + batch.source_sha256[:24]
    append_forms(batch, rows)


def append_forms(
    batch: ImportBatch, form_rows: Iterable[dict], *, device_id: str = "device_not_reported"
) -> None:
    for row in form_rows:
        converted = convert_form_submission(row, captured_at=batch.captured_at, device_id=device_id)
        proposal = converted["proposal"]
        batch.captures.append(converted["capture"])
        batch.content_blocks.extend(converted["content_blocks"])
        batch.proposals.append(proposal)
        batch.raw_messages.append({"record_type": "form_submission", **converted["raw_form"]})
        if proposal["target_entity_type"] in {"event", "experience", "decision", "reflection"}:
            fields = proposal["proposed_fields"]
            explicit_time = fields.get("event_occurred_at_raw")
            form_time = fields.get("form_submitted_at")
            title = str(
                fields.get("title") or fields.get("name") or fields.get("description") or ""
            ).strip()
            batch.timeline_rows.append(
                {
                    "proposal_id": proposal["proposal_id"],
                    "timeline_at": explicit_time or form_time or "",
                    "timeline_time_kind": "user_entered_event_time_raw"
                    if explicit_time
                    else "form_recorded_at_not_event_time",
                    "event_kind": proposal["target_entity_type"],
                    "title": title,
                    "actor_attribution": fields.get("actor_attribution", "UNKNOWN"),
                    "trust_class": "user_asserted",
                    "review_status": "PENDING_HUMAN_PROVENANCE_REVIEW",
                    "conversation_title": "",
                    "conversation_id": "",
                    "message_id": "",
                    "message_created_at": "",
                    "event_occurred_at": explicit_time or "",
                    "event_occurred_date": "",
                    "evidence_quote": fields.get("evidence_quote", ""),
                }
            )


def make_forms_batch(data: bytes, device_id: str) -> ImportBatch:
    text = data.decode("utf-8-sig")
    rows = parse_form_lines(text.splitlines(), object_error="FORMS_JSONL_LINE_{line_no}_NOT_OBJECT")
    if not rows:
        raise ValueError("FORMS_JSONL_EMPTY")
    # Do not guess that arbitrary JSONL is a GrowthMentor form stream.
    for line_no, row in enumerate(rows, 1):
        if not isinstance(row.get("fields"), dict) or not row.get("source_page"):
            raise ValueError(f"JSONL_NOT_GROWTHMENTOR_FORM_LINE_{line_no}")
    stamp = utc_now()
    source_hash = sha256_bytes(data)
    batch = ImportBatch(
        batch_id="formsbatch_" + source_hash[:24],
        captured_at=stamp,
        source_sha256=source_hash,
        source_files={"forms.jsonl": source_hash},
    )
    append_forms(batch, rows, device_id=device_id)
    return batch


def _fingerprints(folder):
    return {
        name: sha256_file(folder / name)
        for name in (
            "batch_manifest.json",
            "domain_proposals.jsonl",
            "captures.jsonl",
            "content_blocks.jsonl",
            "raw_messages.jsonl",
            "errors.jsonl",
            "IMPORT_REPORT.json",
        )
    }


def stage_file(source: Path, data_dir: Path) -> tuple[bool, int]:
    """Publish only a complete batch. Never move the selected original or overwrite an import."""
    from tempfile import TemporaryDirectory

    if source.suffix.lower() == ".jsonl":
        batch = make_forms_batch(source.read_bytes(), "desktop")
    elif source.suffix.lower() == ".json":
        batch = convert_chatgpt_file(source)
    else:
        raise ValueError("请选择 ChatGPT 的 conversations.json 或工作台表单 JSONL。")
    if not batch.captures:
        raise ValueError("没有可识别的输入记录。")
    folder = data_dir / "storage/normalized/batches"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / batch.batch_id
    if dest.exists():
        manifest = dest / "batch_manifest.json"
        if (
            not manifest.is_file()
            or not (dest / "domain_proposals.jsonl").is_file()
            or json.loads(manifest.read_text(encoding="utf-8-sig")).get("source_sha256")
            != batch.source_sha256
        ):
            raise ValueError("同名批次不完整或来源不一致，原目录已保留。")
        digest = dest / "file_hashes.json"
        fingerprints = _fingerprints(dest)
        if digest.exists() and json.loads(digest.read_text(encoding="utf8")) != fingerprints:
            raise ValueError("批次文件已变化，已保留原件，请核对后再导入。")
        return False, len(batch.proposals)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / batch.batch_id
        write_batch(batch, stage)
        (stage / "file_hashes.json").write_text(json.dumps(_fingerprints(stage)), encoding="utf8")
        stage.rename(dest)
    return True, len(batch.proposals)
