#!/usr/bin/env python3
"""GrowthMentor local drop-folder importer.

Watches data/inbox, preserves original files in data/storage/raw, converts
ChatGPT exports and GrowthMentor form JSONL through the V1.2 contract, and
registers other supported files as source captures without pretending they
have been semantically parsed. No business database or memory writes occur.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ingestion.chat_history_event_converter import (
    ImportBatch,
    convert_chatgpt_export,
    utc_now,
    write_batch,
)
from app.ingestion.form_batch import make_forms_batch
from app.core.value_codec import canonical_json_bytes as canonical_json, sha256_bytes, sha256_file
from app.ingestion.multisource_contract_v1_1 import (
    CaptureEnvelope,
    ContentBlock,
    SourceAnchor,
)

MAX_INPUT_BYTES = 50 * 1024 * 1024 * 1024
MAX_CHATGPT_BYTES = 512 * 1024 * 1024
MAX_FORM_BYTES = 100 * 1024 * 1024
MAX_INLINE_EXTRACT_BYTES = 50 * 1024 * 1024
SKIP_DIRS = {"processed", "quarantine", ".git", "__pycache__"}
CHATGPT_NAME = "conversations.json"

TEXT_EXTS = {".txt", ".md", ".markdown", ".rst", ".log"}
TABLE_EXTS = {".csv", ".tsv", ".xlsx", ".xls", ".ods"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}


def safe_name(name: str) -> str:
    base = Path(name).name
    base = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", base, flags=re.UNICODE).strip("._")
    return (base or "unnamed_file")[:180]


def append_jsonl_unique(path: Path, rows: list[dict[str, Any]], key: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    if path.exists():
        with path.open("r", encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    if obj.get(key) is not None:
                        seen.add(str(obj[key]))
                except json.JSONDecodeError:
                    # Do not silently append to a damaged authoritative stream.
                    raise RuntimeError(f"JSONL_REGISTRY_CORRUPT: {path}")
    added = 0
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            value = str(row.get(key) or "")
            if not value or value in seen:
                continue
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")
            seen.add(value)
            added += 1
    return added


def load_registry(storage: Path) -> tuple[set[str], set[str]]:
    registry = storage / "registry" / "source_registry.jsonl"
    raw_hashes: set[str] = set()
    semantic_hashes: set[str] = set()
    if not registry.exists():
        return raw_hashes, semantic_hashes
    with registry.open("r", encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"SOURCE_REGISTRY_CORRUPT_LINE_{line_no}") from exc
            if row.get("source_sha256"):
                raw_hashes.add(str(row["source_sha256"]) + "|" + str(row.get("source_relative_path") or ""))
            if row.get("semantic_sha256"):
                semantic_hashes.add(str(row["semantic_sha256"]))
    return raw_hashes, semantic_hashes


def is_chatgpt_payload(payload: Any) -> bool:
    if isinstance(payload, list):
        return bool(payload) and all(isinstance(x, dict) for x in payload) and any(
            "mapping" in x or "messages" in x for x in payload
        )
    if isinstance(payload, dict):
        if isinstance(payload.get("conversations"), list):
            return True
        return "mapping" in payload or "messages" in payload
    return False


def read_chatgpt_zip_path(path: Path) -> tuple[bytes, str]:
    with zipfile.ZipFile(path, "r") as archive:
        candidates = [info for info in archive.infolist()
                      if not info.is_dir() and Path(info.filename).name.lower() == CHATGPT_NAME]
        if len(candidates) == 0:
            return b"", ""
        if len(candidates) != 1:
            raise ValueError(f"CHATGPT_ZIP_EXPECTED_ONE_CONVERSATIONS_JSON_FOUND_{len(candidates)}")
        info = candidates[0]
        if info.file_size > MAX_CHATGPT_BYTES:
            return b"", ""
        payload_bytes = archive.read(info)
        return payload_bytes, info.filename


def classify_block(ext: str) -> str:
    if ext in TEXT_EXTS:
        return "text"
    if ext in TABLE_EXTS:
        return "table"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in {".json", ".jsonl", ".xml"}:
        return "structured"
    return "attachment"


def infer_source_system(relative: Path) -> str:
    lower_name = relative.name.lower()
    if lower_name == CHATGPT_NAME or "chatgpt" in lower_name:
        return "chatgpt_export"
    if lower_name.endswith(".jsonl") and ("form" in lower_name or "submission" in lower_name):
        return "growthmentor_forms"
    if len(relative.parts) >= 2:
        return "folder_drop_" + safe_name(relative.parts[0].lower())
    return "local_file_drop"


def infer_device_id(relative: Path, default_device_id: str) -> str:
    # Folder convention: inbox/<source_system>/<device_id>/<file>.
    if len(relative.parts) >= 3:
        return safe_name(relative.parts[1])[:80]
    return default_device_id


class InboxImporter:
    def __init__(self, root: Path, *, device_id: str = "local_device", stable_seconds: float = 1.0):
        self.root = root.resolve()
        self.inbox = self.root / "data" / "inbox"
        self.storage = self.root / "data" / "storage"
        self.device_id = device_id
        self.stable_seconds = max(0.0, stable_seconds)
        self.raw_hashes, self.semantic_hashes = load_registry(self.storage)

    def initialize(self) -> None:
        for rel in ("raw", "normalized/batches", "normalized/source_records", "normalized/extracted/text",
                    "normalized/extracted/tables", "normalized/extracted/structured", "registry", "logs", "quarantine"):
            (self.storage / rel).mkdir(parents=True, exist_ok=True)
        self.inbox.mkdir(parents=True, exist_ok=True)
        readme = self.inbox / "把文件放到这里即可自动导入.txt"
        if not readme.exists():
            readme.write_text(
                "把文件或文件夹复制到此目录。支持 ChatGPT conversations.json / ChatGPT 导出 ZIP、GrowthMentor 表单 JSONL，以及 PDF/DOCX/XLSX/CSV/TXT/MD/图片/音频/视频等原始资料。\n"
                "运行 scripts\\start_data_inbox_watcher.ps1 后自动扫描。成功文件会移入 processed；失败文件会移入 quarantine。\n"
                "原文件会保存在 data\\storage\\raw；结构化候选保存在 data\\storage\\normalized；不会直接写入业务数据库或个人记忆。\n",
                encoding="utf-8")
        storage_readme = self.storage / "数据存储结构说明.txt"
        if not storage_readme.exists():
            storage_readme.write_text(
                "raw/ 原始文件不可变副本\n"
                "normalized/batches/ ChatGPT 与 GrowthMentor 表单标准化批次\n"
                "normalized/source_records/ 其他来源的采集信封与内容块\n"
                "normalized/extracted/ 已完成确定性抽取的文本、表格和结构化内容\n"
                "registry/source_registry.jsonl 来源索引与去重依据\n"
                "registry/captures.jsonl 统一采集信封流\n"
                "registry/content_blocks.jsonl 内容块与证据锚点\n"
                "registry/domain_proposals.jsonl 业务候选流（待审核）\n"
                "registry/raw_messages.jsonl 聊天/表单原始消息流\n"
                "logs/import_errors.jsonl 导入错误记录\n"
                "本版本不写入业务数据库或个人记忆。\n",
                encoding="utf-8")
    def _wait_stable(self, path: Path) -> bool:
        if self.stable_seconds <= 0:
            return path.exists() and path.is_file()
        try:
            first = (path.stat().st_size, path.stat().st_mtime_ns)
            time.sleep(self.stable_seconds)
            second = (path.stat().st_size, path.stat().st_mtime_ns)
            return first == second
        except OSError:
            return False

    def scan_files(self) -> list[Path]:
        found = []
        for path in self.inbox.rglob("*"):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(self.inbox).parts
            if any(part.lower() in SKIP_DIRS for part in rel_parts[:-1]):
                continue
            if path.name.startswith(("~$", ".")) or path.name.endswith((".tmp", ".part", ".crdownload")):
                continue
            if path.name == "把文件放到这里即可自动导入.txt":
                continue
            found.append(path)
        return sorted(found, key=lambda p: str(p).lower())

    def _store_raw(self, source: Path, source_system: str, digest: str) -> Path:
        target_dir = self.storage / "raw" / source_system / digest[:2]
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{digest}_{safe_name(source.name)}"
        if not target.exists():
            temp = target.with_name(target.name + ".tmp")
            shutil.copy2(source, temp)
            if sha256_file(temp) != digest:
                temp.unlink(missing_ok=True)
                raise RuntimeError("RAW_COPY_HASH_MISMATCH")
            os.replace(temp, target)
        elif sha256_file(target) != digest:
            raise RuntimeError("EXISTING_RAW_ASSET_HASH_MISMATCH")
        return target

    def _append_batch(self, batch: ImportBatch, batch_dir: Path) -> dict[str, Any]:
        report = write_batch(batch, batch_dir)
        registry = self.storage / "registry"
        append_jsonl_unique(registry / "captures.jsonl", batch.captures, "capture_id")
        append_jsonl_unique(registry / "content_blocks.jsonl", batch.content_blocks, "block_id")
        append_jsonl_unique(registry / "domain_proposals.jsonl", batch.proposals, "proposal_id")
        raw_rows = []
        for row in batch.raw_messages:
            copy = dict(row)
            copy["registry_record_id"] = str(row.get("form_id") or
                (str(row.get("conversation_id") or "") + ":" + str(row.get("message_id") or row.get("node_id") or "")))
            raw_rows.append(copy)
        append_jsonl_unique(registry / "raw_messages.jsonl", raw_rows, "registry_record_id")
        return report

    def _register_generic(self, source: Path, relative: Path, data: bytes | None, digest: str,
                          size_bytes: int, source_system: str, device_id: str, raw_path: Path) -> dict[str, Any]:
        ext = source.suffix.lower()
        mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
        captured = utc_now()
        source_key = digest + "|" + relative.as_posix()
        source_id = "src_" + hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:24]
        raw_rel = raw_path.relative_to(self.root).as_posix()
        block_type = classify_block(ext)
        content_rel = raw_rel
        extraction_method = "raw_capture_only_parser_not_run"
        parser_status = "RAW_CAPTURED_PARSER_PENDING"
        confidence = None
        anchor_type = "document_section"
        anchor_selector = {"section": "raw_file"}
        extracted_path: Path | None = None
        extracted_payload: Any = None

        # Small deterministic parsers run locally. Office/PDF and media formats
        # remain raw captures until their dedicated parsers are installed.
        if data is not None and ext in TEXT_EXTS:
            text_value = None
            for encoding in ("utf-8-sig", "gb18030"):
                try:
                    text_value = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            if text_value is not None:
                extracted_path = self.storage / "normalized" / "extracted" / "text" / f"{source_id}.txt"
                extracted_path.parent.mkdir(parents=True, exist_ok=True)
                if not extracted_path.exists():
                    extracted_path.write_text(text_value, encoding="utf-8")
                content_rel = extracted_path.relative_to(self.root).as_posix()
                extraction_method = "plain_text_decode_utf8_or_gb18030"
                parser_status = "TEXT_EXTRACTED"
                confidence = 1.0
                anchor_type, anchor_selector = "document_section", {"section": "full_text"}
        elif data is not None and ext in {".csv", ".tsv"}:
            text_value = None
            encoding_used = None
            for encoding in ("utf-8-sig", "gb18030"):
                try:
                    text_value = data.decode(encoding)
                    encoding_used = encoding
                    break
                except UnicodeDecodeError:
                    continue
            if text_value is not None:
                delimiter = "\t" if ext == ".tsv" else ","
                rows = list(csv.reader(io.StringIO(text_value), delimiter=delimiter))
                extracted_payload = {"format": ext.lstrip("."), "encoding": encoding_used,
                                     "row_count": len(rows), "rows": rows}
                extracted_path = self.storage / "normalized" / "extracted" / "tables" / f"{source_id}.json"
                extracted_path.parent.mkdir(parents=True, exist_ok=True)
                if not extracted_path.exists():
                    extracted_path.write_text(json.dumps(extracted_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                content_rel = extracted_path.relative_to(self.root).as_posix()
                block_type = "table"
                extraction_method = "python_csv_reader"
                parser_status = "TABLE_EXTRACTED"
                confidence = 1.0
                anchor_type, anchor_selector = "row", {"rows": "all"}
        elif data is not None and ext == ".json":
            extracted_payload = json.loads(data.decode("utf-8-sig"))
            extracted_path = self.storage / "normalized" / "extracted" / "structured" / f"{source_id}.json"
            extracted_path.parent.mkdir(parents=True, exist_ok=True)
            if not extracted_path.exists():
                extracted_path.write_text(json.dumps(extracted_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            content_rel = extracted_path.relative_to(self.root).as_posix()
            block_type = "structured"
            extraction_method = "json_parse"
            parser_status = "STRUCTURED_EXTRACTED"
            confidence = 1.0
            anchor_type, anchor_selector = "json_path", {"path": "$"}
        elif data is not None and ext == ".jsonl":
            parsed_rows = []
            for line_no, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
                if not line.strip():
                    continue
                value = json.loads(line)
                parsed_rows.append(value)
            extracted_path = self.storage / "normalized" / "extracted" / "structured" / f"{source_id}.json"
            extracted_path.parent.mkdir(parents=True, exist_ok=True)
            if not extracted_path.exists():
                extracted_path.write_text(json.dumps(parsed_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            content_rel = extracted_path.relative_to(self.root).as_posix()
            block_type = "structured"
            extraction_method = "jsonl_line_parse"
            parser_status = "STRUCTURED_EXTRACTED"
            confidence = 1.0
            anchor_type, anchor_selector = "json_path", {"path": "$[*]"}

        event_key = hashlib.sha256(
            f"{source_system}\0{source_id}\0{digest}".encode("utf-8")
        ).hexdigest()
        envelope = CaptureEnvelope(
            capture_id="cap_" + event_key[:28],
            source_system=source_system,
            source_event_id=source_id,
            device_id=device_id,
            captured_at=captured,
            source_locator=f"growthmentor-inbox://{relative.as_posix()}",
            mime_type=mime,
            sha256_hex=digest,
            size_bytes=size_bytes,
            privacy_scope="PRIVATE_LOCAL",
            actor_attribution="UNKNOWN",
            ingest_method="watched_folder_drop",
            consent_basis="explicit_user_configured_local_folder",
            original_name=source.name,
            source_version=digest,
            raw_asset_ref=raw_rel,
            capture_state="PARSED" if confidence is not None else "CAPTURED",
        )
        block_id = "blk_" + hashlib.sha256((envelope.capture_id + ":raw").encode()).hexdigest()[:24]
        block = ContentBlock(
            block_id=block_id,
            capture_id=envelope.capture_id,
            block_type=block_type,
            source_anchor=SourceAnchor(anchor_type, anchor_selector),
            content_ref=content_rel,
            extraction_method=extraction_method,
            confidence=confidence,
            ordinal=0,
        )
        record = {
            "source_id": source_id,
            "source_sha256": digest,
            "semantic_sha256": digest,
            "original_name": source.name,
            "source_relative_path": relative.as_posix(),
            "source_system": source_system,
            "device_id": device_id,
            "mime_type": mime,
            "size_bytes": size_bytes,
            "captured_at": captured,
            "capture": envelope.__dict__,
            "content_blocks": [{**block.__dict__, "source_anchor": block.source_anchor.__dict__}],
            "raw_asset_path": raw_rel,
            "normalized_content_path": content_rel if content_rel != raw_rel else None,
            "extraction_method": extraction_method,
            "ingestion_status": parser_status,
            "domain_proposals_created": 0,
            "business_database_writes": 0,
            "memory_eligible": False,
        }
        out = self.storage / "normalized" / "source_records" / f"{source_id}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        if not out.exists():
            tmp = out.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
            os.replace(tmp, out)
        append_jsonl_unique(self.storage / "registry" / "captures.jsonl", [envelope.__dict__], "capture_id")
        append_jsonl_unique(self.storage / "registry" / "content_blocks.jsonl", [{**block.__dict__, "source_anchor": block.source_anchor.__dict__}], "block_id")
        return {"status": parser_status, "source_id": source_id, "capture_id": envelope.capture_id,
                "parser_status": parser_status, "source_record": out.relative_to(self.root).as_posix(),
                "raw_asset": raw_rel}

    def _move_processed(self, path: Path, *, duplicate: bool = False) -> None:
        try:
            month = datetime.now().strftime("%Y-%m")
            bucket = "duplicates" if duplicate else "processed"
            target_dir = self.inbox / bucket / month
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / path.name
            if target.exists():
                target = target_dir / f"{path.stem}_{int(time.time())}{path.suffix}"
            shutil.move(str(path), str(target))
        except OSError:
            # A locked source stays in inbox; registry-based SHA dedupe prevents re-import.
            pass

    def _quarantine(self, path: Path, error: Exception, digest: str | None = None) -> None:
        log = {
            "source_name": path.name,
            "source_sha256": digest or "",
            "failed_at": utc_now(),
            "error_type": type(error).__name__,
            "error": str(error),
        }
        append_jsonl_unique(self.storage / "logs" / "import_errors.jsonl",
                            [{**log, "error_id": hashlib.sha256(canonical_json(log)).hexdigest()}], "error_id")
        try:
            target_dir = self.inbox / "quarantine"
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / path.name
            if target.exists():
                target = target_dir / f"{path.stem}_{int(time.time())}{path.suffix}"
            shutil.move(str(path), str(target))
        except OSError:
            pass

    def process_file(self, path: Path) -> dict[str, Any]:
        path = path.resolve()
        if not path.is_file() or not path.is_relative_to(self.inbox.resolve()):
            raise ValueError("SOURCE_MUST_BE_FILE_INSIDE_INBOX")
        if not self._wait_stable(path):
            return {"status": "WAITING_FOR_STABLE_FILE", "path": str(path)}
        size_bytes = path.stat().st_size
        if size_bytes <= 0:
            raise ValueError("EMPTY_SOURCE_FILE")
        if size_bytes > MAX_INPUT_BYTES:
            raise ValueError("SOURCE_FILE_TOO_LARGE")
        digest = sha256_file(path)
        relative = path.relative_to(self.inbox)
        source_system = infer_source_system(relative)
        file_device_id = infer_device_id(relative, self.device_id)
        source_key = digest + "|" + relative.as_posix()
        if source_key in self.raw_hashes:
            self._move_processed(path, duplicate=True)
            return {"status": "DUPLICATE_SKIPPED", "source_sha256": digest}

        ext = path.suffix.lower()
        data: bytes | None = None
        if ext == ".zip":
            pass  # ZIP is opened as a stream; only the conversations.json member is read.
        elif ext == ".json" and size_bytes <= MAX_CHATGPT_BYTES:
            data = path.read_bytes()
        elif ext == ".jsonl" and size_bytes <= MAX_FORM_BYTES:
            data = path.read_bytes()
        elif ext in TEXT_EXTS | TABLE_EXTS and size_bytes <= MAX_INLINE_EXTRACT_BYTES:
            data = path.read_bytes()
        semantic_hash = digest
        conversion_kind = "raw_source_capture"
        result: dict[str, Any]
        batch: ImportBatch | None = None

        try:
            raw_path = self._store_raw(path, source_system, digest)
            if ext == ".zip":
                try:
                    chat_bytes, _member_name = read_chatgpt_zip_path(path)
                except ValueError as exc:
                    if str(exc).startswith("CHATGPT_ZIP_EXPECTED_ONE_CONVERSATIONS_JSON_FOUND_0"):
                        chat_bytes = b""
                    else:
                        raise
                except (zipfile.BadZipFile, KeyError):
                    chat_bytes = b""
                if chat_bytes:
                    payload = json.loads(chat_bytes.decode("utf-8-sig"))
                    if not is_chatgpt_payload(payload):
                        raise ValueError("ZIP_CONVERSATIONS_JSON_NOT_CHATGPT_EXPORT")
                    batch = convert_chatgpt_export(payload, source_bytes=chat_bytes, captured_at=utc_now(), device_id=file_device_id)
                    semantic_hash = sha256_bytes(chat_bytes)
                    conversion_kind = "chatgpt_export_zip"
            elif ext == ".json" and data is not None and path.name.lower() == CHATGPT_NAME:
                payload = json.loads(data.decode("utf-8-sig"))
                if not is_chatgpt_payload(payload):
                    raise ValueError("CONVERSATIONS_JSON_SCHEMA_NOT_RECOGNIZED")
                batch = convert_chatgpt_export(payload, source_bytes=data, captured_at=utc_now(), device_id=file_device_id)
                semantic_hash = digest
                conversion_kind = "chatgpt_export_json"
            elif ext == ".jsonl" and data is not None:
                try:
                    batch = make_forms_batch(data, file_device_id)
                    semantic_hash = digest
                    conversion_kind = "growthmentor_forms_jsonl"
                except ValueError as exc:
                    if str(exc).startswith("JSONL_NOT_GROWTHMENTOR_FORM_LINE_"):
                        batch = None
                    else:
                        raise
            elif ext == ".json" and data is not None:
                payload = json.loads(data.decode("utf-8-sig"))
                if is_chatgpt_payload(payload):
                    batch = convert_chatgpt_export(payload, source_bytes=data, captured_at=utc_now(), device_id=file_device_id)
                    conversion_kind = "chatgpt_export_json"
                else:
                    batch = None
            if batch is not None:
                semantic_hash = batch.source_sha256 or semantic_hash
                batch_dir = self.storage / "normalized" / "batches" / batch.batch_id
                if semantic_hash in self.semantic_hashes:
                    record = {"source_id": "src_" + hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:24], "source_sha256": digest,
                              "semantic_sha256": semantic_hash, "original_name": path.name,
                              "source_relative_path": relative.as_posix(), "source_system": source_system,
                              "device_id": file_device_id, "size_bytes": size_bytes,
                              "captured_at": utc_now(), "ingestion_status": "DUPLICATE_CONTENT_NOT_RECONVERTED",
                              "conversion_kind": conversion_kind, "raw_asset_path": raw_path.relative_to(self.root).as_posix(),
                              "duplicate_semantic_content": True, "business_database_writes": 0,
                              "memory_eligible": False}
                    self._register_source(record)
                    self._move_processed(path, duplicate=True)
                    self.raw_hashes.add(source_key)
                    return {"status": "DUPLICATE_CONTENT_SKIPPED", **record}
                report = self._append_batch(batch, batch_dir)
                result = {"status": "SEMANTIC_CONVERSION_COMPLETE", "conversion_kind": conversion_kind,
                          "batch_id": batch.batch_id, "batch_summary": report["summary"],
                          "batch_path": batch_dir.relative_to(self.root).as_posix(),
                          "raw_asset": raw_path.relative_to(self.root).as_posix()}
            else:
                result = self._register_generic(path, relative, data, digest, size_bytes, source_system, file_device_id, raw_path)
                conversion_kind = "raw_source_capture_only"

            record = {
                "source_id": "src_" + hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:24],
                "source_sha256": digest,
                "semantic_sha256": semantic_hash,
                "original_name": path.name,
                "source_relative_path": relative.as_posix(),
                "source_system": source_system,
                "device_id": file_device_id,
                "size_bytes": size_bytes,
                "mime_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                "captured_at": utc_now(),
                "conversion_kind": conversion_kind,
                "ingestion_status": result["status"],
                "raw_asset_path": raw_path.relative_to(self.root).as_posix(),
                "result": result,
                "business_database_writes": 0,
                "memory_eligible": False,
            }
            self._register_source(record)
            self.raw_hashes.add(source_key)
            self.semantic_hashes.add(semantic_hash)
            self._move_processed(path)
            return {"status": result["status"], **result}
        except Exception as exc:
            self._quarantine(path, exc, digest)
            raise

    def _register_source(self, record: dict[str, Any]) -> None:
        append_jsonl_unique(self.storage / "registry" / "source_registry.jsonl", [record], "source_id")

    def scan_once(self) -> list[dict[str, Any]]:
        self.initialize()
        results = []
        for path in self.scan_files():
            try:
                result = self.process_file(path)
            except Exception as exc:
                result = {"status": "QUARANTINED", "file": path.name,
                          "error_type": type(exc).__name__, "error": str(exc)}
            results.append(result)
        return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch GrowthMentor data/inbox and import files into data/storage")
    parser.add_argument("--root", type=Path, default=ROOT, help="GrowthMentor project root")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="scan once and exit")
    mode.add_argument("--watch", action="store_true", help="watch continuously (default)")
    parser.add_argument("--interval", type=float, default=5.0, help="watch polling interval seconds")
    parser.add_argument("--stable-seconds", type=float, default=1.0, help="wait for file size/time to stabilize")
    parser.add_argument("--device-id", default="local_windows_device", help="local device identifier")
    args = parser.parse_args()
    importer = InboxImporter(args.root, device_id=args.device_id, stable_seconds=args.stable_seconds)
    importer.initialize()
    if args.once:
        results = importer.scan_once()
        print(json.dumps({"processed_count": len(results), "results": results}, ensure_ascii=False, indent=2, default=str))
        return 0 if all(r.get("status") != "QUARANTINED" for r in results) else 2
    print(f"GROWTHMENTOR_INBOX_WATCHER_STARTED: {importer.inbox}")
    print(f"STORAGE: {importer.storage}")
    print("Press Ctrl+C to stop. Files are imported after they stop changing.")
    try:
        while True:
            results = importer.scan_once()
            for row in results:
                print(json.dumps(row, ensure_ascii=False, default=str))
            time.sleep(max(1.0, args.interval))
    except KeyboardInterrupt:
        print("GROWTHMENTOR_INBOX_WATCHER_STOPPED")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
