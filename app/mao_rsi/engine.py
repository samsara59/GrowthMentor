"""Evidence-grounded cognitive RSI over the user's local Mao corpus.

This module is deliberately independent of P5/P6/P7. It owns a separate SQLite
ledger, reads GrowthMentor conversation history in read-only mode, indexes local
source files without modifying them, and requires practice feedback plus a
human approval before a method version becomes active.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import uuid
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from app.historical.matcher import tokens

from app.core.value_codec import canonical_json as _json, clip_text as _clip, parse_model_json, sha256_file as _sha_file, sha256_text as _sha_text
from app.memory.session_history import session_exchanges
from app.core.sqlite_utils import SQLiteStore, connect_sqlite_readonly

DEFAULT_SOURCE_DIR = Path.home() / "GrowthMentor" / "sources" / "history"
DEFAULT_SESSION_ID = "my_growth"
HISTORICAL_PERSON_ID = "mao_zedong"
KNOWLEDGE_CATEGORY = "historical_figures_sources"
DEFAULT_GENERATOR_MODEL = "gemma3:4b"
DEFAULT_EVALUATOR_MODEL = "qwen3:4b"
SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}
MAX_SOURCE_BYTES = 200 * 1024 * 1024
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180


def _parse_json(raw: str) -> dict[str, Any]:
    value = parse_model_json(str(raw or ""))
    if not isinstance(value, dict):
        raise ValueError("模型输出必须是 JSON 对象")
    return value


def _safe_list(value: Any, field: str, *, maximum: int = 12, length: int = 500) -> list[str]:
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{field} 必须是最多 {maximum} 项的列表")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > length:
            raise ValueError(f"{field} 包含无效文本")
        result.append(item.strip())
    return list(dict.fromkeys(result))


def chunk_page_text(text: str, page_number: int, *, chunk_size: int = CHUNK_SIZE,
                    overlap: int = CHUNK_OVERLAP) -> list[dict[str, Any]]:
    """Split one extracted page while retaining its page and character offsets."""
    if not isinstance(text, str) or not text.strip():
        return []
    if not 300 <= chunk_size <= 5000 or not 0 <= overlap < chunk_size // 2:
        raise ValueError("chunk_size/overlap 参数无效")
    normalized = re.sub(r"\x00", " ", text).strip()
    chunks: list[dict[str, Any]] = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + chunk_size)
        if end < len(normalized):
            boundaries = [
                normalized.rfind("\n", start, end),
                normalized.rfind("。", start, end),
                normalized.rfind("！", start, end),
                normalized.rfind("？", start, end),
                normalized.rfind("；", start, end),
            ]
            boundary = max(boundaries)
            if boundary > start + chunk_size // 2:
                end = boundary + 1
        content = normalized[start:end].strip()
        if content:
            chunks.append({
                "page_number": int(page_number),
                "chunk_index": len(chunks),
                "char_start": start,
                "char_end": end,
                "content": content,
                "content_sha256": _sha_text(content),
            })
        if end >= len(normalized):
            break
        start = max(start + 1, end - overlap)
    return chunks


def extract_document_pages(path: str | Path) -> list[tuple[int, str]]:
    """Extract page-level text. PDF page numbers are 1-based; TXT/MD use page 0."""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"毛选资料文件不存在：{source}")
    if source.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("资料文件超过 200 MB，拒绝索引")
    suffix = source.suffix.casefold()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("索引 PDF 需要 pypdf；请在当前 GrowthMentor 环境安装后重试") from exc
        reader = PdfReader(str(source), strict=False)
        return [(index + 1, page.extract_text() or "") for index, page in enumerate(reader.pages)]
    if suffix in {".txt", ".md"}:
        return [(0, source.read_text(encoding="utf-8-sig", errors="replace"))]
    raise ValueError("仅支持 PDF、TXT、Markdown 文件")


def _decode_cycle(row, fields=("candidate", "evaluation"), *, keep_raw=False):
    if row is None:
        return None
    item = dict(row)
    for field in fields:
        key = field + "_json"
        raw = item[key] if keep_raw else item.pop(key)
        item[field] = json.loads(raw or ("[]" if field == "evidence" else "{}"))
    return item



class MaoRSIStore(SQLiteStore):
    """Dedicated, append-preserving local ledger for Mao cognitive RSI."""

    def ensure_schema(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS mao_sources_v1 (
                    source_id TEXT PRIMARY KEY,
                    source_key TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_sha256 TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    modified_ns INTEGER NOT NULL,
                    is_current INTEGER NOT NULL DEFAULT 1,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(source_key,file_sha256)
                );
                CREATE INDEX IF NOT EXISTS idx_mao_sources_current_v1
                    ON mao_sources_v1(is_current,source_key);
                CREATE TABLE IF NOT EXISTS mao_chunks_v1 (
                    chunk_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    char_start INTEGER NOT NULL,
                    char_end INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(source_id) REFERENCES mao_sources_v1(source_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_mao_chunks_source_v1
                    ON mao_chunks_v1(source_id,page_number,chunk_index);
                CREATE TABLE IF NOT EXISTS mao_cycles_v1 (
                    cycle_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    source_hash TEXT NOT NULL UNIQUE,
                    question TEXT NOT NULL,
                    assistant_answer TEXT NOT NULL DEFAULT '',
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    candidate_json TEXT NOT NULL DEFAULT '{}',
                    evaluation_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL,
                    error_text TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_mao_cycles_recent_v1
                    ON mao_cycles_v1(session_id,created_at DESC);
                CREATE TABLE IF NOT EXISTS mao_feedback_v1 (
                    feedback_id TEXT PRIMARY KEY,
                    cycle_id TEXT NOT NULL,
                    feedback_text TEXT NOT NULL,
                    evaluation_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(cycle_id) REFERENCES mao_cycles_v1(cycle_id)
                );
                CREATE TABLE IF NOT EXISTS mao_method_versions_v1 (
                    version_id TEXT PRIMARY KEY,
                    method_key TEXT NOT NULL,
                    version_no INTEGER NOT NULL,
                    method_name TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    source_cycle_id TEXT NOT NULL,
                    parent_version_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(method_key,version_no),
                    FOREIGN KEY(source_cycle_id) REFERENCES mao_cycles_v1(cycle_id)
                );
                CREATE INDEX IF NOT EXISTS idx_mao_method_active_v1
                    ON mao_method_versions_v1(method_key,status,version_no);
                CREATE TABLE IF NOT EXISTS mao_actions_v1 (
                    action_id TEXT PRIMARY KEY,
                    cycle_id TEXT NOT NULL DEFAULT '',
                    version_id TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS mao_rsi_metadata_v1 (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
            db.execute(
                "INSERT OR IGNORE INTO mao_rsi_metadata_v1(key,value) VALUES('person_id',?)",
                (HISTORICAL_PERSON_ID,),
            )
            db.execute(
                "INSERT OR IGNORE INTO mao_rsi_metadata_v1(key,value) VALUES('knowledge_category',?)",
                (KNOWLEDGE_CATEGORY,),
            )

    def status(self) -> dict[str, Any]:
        result = {
            "database_exists": self.path.is_file(), "sources": 0, "current_sources": 0,
            "chunks": 0, "cycles": 0, "awaiting_practice": 0, "pending_review": 0,
            "active_methods": 0, "latest_cycle": None,
            "person_id": HISTORICAL_PERSON_ID,
            "knowledge_category": KNOWLEDGE_CATEGORY,
        }
        if not self.path.is_file():
            return result
        with closing(self.connect_readonly()) as db:
            metadata_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='mao_rsi_metadata_v1'"
            ).fetchone()
            if metadata_table:
                metadata = dict(db.execute(
                    "SELECT key,value FROM mao_rsi_metadata_v1"
                ).fetchall())
                result["person_id"] = metadata.get("person_id", HISTORICAL_PERSON_ID)
                result["knowledge_category"] = metadata.get(
                    "knowledge_category", KNOWLEDGE_CATEGORY
                )
            for table, key in (
                ("mao_sources_v1", "sources"), ("mao_chunks_v1", "chunks"),
                ("mao_cycles_v1", "cycles"), ("mao_method_versions_v1", "active_methods"),
            ):
                if table == "mao_method_versions_v1":
                    result[key] = db.execute(
                        "SELECT COUNT(*) FROM mao_method_versions_v1 WHERE status='active'"
                    ).fetchone()[0]
                else:
                    result[key] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            result["current_sources"] = db.execute(
                "SELECT COUNT(*) FROM mao_sources_v1 WHERE is_current=1"
            ).fetchone()[0]
            result["awaiting_practice"] = db.execute(
                "SELECT COUNT(*) FROM mao_cycles_v1 WHERE status='awaiting_practice'"
            ).fetchone()[0]
            result["pending_review"] = db.execute(
                "SELECT COUNT(*) FROM mao_cycles_v1 WHERE status='evaluated_ready'"
            ).fetchone()[0]
            row = db.execute(
                "SELECT cycle_id,status,question,candidate_json,evaluation_json,created_at "
                "FROM mao_cycles_v1 ORDER BY created_at DESC,rowid DESC LIMIT 1"
            ).fetchone()
            if row:
                result["latest_cycle"] = _decode_cycle(row, keep_raw=True)
        return result

    def has_source_hash(self, source_hash: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        with closing(self.connect_readonly()) as db:
            row = db.execute(
                "SELECT cycle_id,status,question,created_at FROM mao_cycles_v1 WHERE source_hash=?",
                (source_hash,),
            ).fetchone()
        return dict(row) if row else None

    def latest_pending_cycle(self, session_id: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        with closing(self.connect_readonly()) as db:
            row = db.execute(
                "SELECT * FROM mao_cycles_v1 WHERE session_id=? AND status='awaiting_practice' "
                "ORDER BY created_at DESC,rowid DESC LIMIT 1", (session_id,),
            ).fetchone()
        return _decode_cycle(row, ("candidate", "evidence", "evaluation"))

    def add_cycle(self, *, cycle_id: str, session_id: str, source_hash: str, question: str,
                  assistant_answer: str, evidence: list[dict], candidate: dict,
                  status: str, error_text: str = "") -> dict[str, Any]:
        self.ensure_schema()
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO mao_cycles_v1(cycle_id,session_id,source_hash,question,assistant_answer,"
                "evidence_json,candidate_json,status,error_text) VALUES(?,?,?,?,?,?,?,?,?)",
                (cycle_id, session_id, source_hash, question, assistant_answer,
                 _json(evidence), _json(candidate), status, _clip(error_text, 1200)),
            )
        return {"cycle_id": cycle_id, "status": status}

    def get_cycle(self, cycle_id: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        with closing(self.connect_readonly()) as db:
            row = db.execute("SELECT * FROM mao_cycles_v1 WHERE cycle_id=?", (cycle_id,)).fetchone()
        return _decode_cycle(row, ("evidence", "candidate", "evaluation"))

    def record_feedback(self, cycle_id: str, feedback_text: str, evaluation: dict, status: str) -> dict[str, Any]:
        self.ensure_schema()
        feedback_id = "mfeedback_" + uuid.uuid4().hex[:16]
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO mao_feedback_v1(feedback_id,cycle_id,feedback_text,evaluation_json) VALUES(?,?,?,?)",
                (feedback_id, cycle_id, feedback_text, _json(evaluation)),
            )
            db.execute(
                "UPDATE mao_cycles_v1 SET evaluation_json=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE cycle_id=?",
                (_json(evaluation), status, cycle_id),
            )
        return {"feedback_id": feedback_id, "cycle_id": cycle_id, "status": status}

    def active_method(self, method_key: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        with closing(self.connect_readonly()) as db:
            row = db.execute(
                "SELECT * FROM mao_method_versions_v1 WHERE method_key=? AND status='active' "
                "ORDER BY version_no DESC LIMIT 1", (method_key,),
            ).fetchone()
        return dict(row) if row else None

    def promote_cycle(self, cycle_id: str, note: str = "") -> dict[str, Any]:
        cycle = self.get_cycle(cycle_id)
        if not cycle or cycle["status"] != "evaluated_ready":
            raise ValueError("只有独立评估通过、等待审核的候选才允许采纳")
        candidate = cycle["candidate"]
        method_name = str(candidate.get("method_name") or "").strip()
        if not method_name:
            raise ValueError("候选缺少方法名称，禁止采纳")
        method_key = _sha_text(method_name.casefold())[:24]
        self.ensure_schema()
        version_id = "mversion_" + uuid.uuid4().hex[:16]
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT version_id,version_no FROM mao_method_versions_v1 "
                "WHERE method_key=? AND status='active' ORDER BY version_no DESC LIMIT 1",
                (method_key,),
            ).fetchone()
            previous_id = previous["version_id"] if previous else ""
            version_no = int(previous["version_no"]) + 1 if previous else 1
            if previous_id:
                db.execute(
                    "UPDATE mao_method_versions_v1 SET status='superseded' WHERE version_id=?",
                    (previous_id,),
                )
            db.execute(
                "INSERT INTO mao_method_versions_v1(version_id,method_key,version_no,method_name,"
                "content_json,source_cycle_id,parent_version_id,status) VALUES(?,?,?,?,?,?,?,'active')",
                (version_id, method_key, version_no, method_name, _json(candidate),
                 cycle_id, previous_id),
            )
            db.execute(
                "UPDATE mao_cycles_v1 SET status='accepted',updated_at=CURRENT_TIMESTAMP WHERE cycle_id=?",
                (cycle_id,),
            )
            db.execute(
                "INSERT INTO mao_actions_v1(action_id,cycle_id,version_id,action,note) VALUES(?,?,?,?,?)",
                ("maction_" + uuid.uuid4().hex[:16], cycle_id, version_id, "promote", _clip(note, 800)),
            )
        return {"version_id": version_id, "method_name": method_name,
                "version_no": version_no, "parent_version_id": previous_id, "status": "active"}

    def rollback_latest_method(self, note: str = "用户请求回滚") -> dict[str, Any]:
        self.ensure_schema()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT * FROM mao_method_versions_v1 WHERE status='active' "
                "ORDER BY created_at DESC,rowid DESC LIMIT 1"
            ).fetchone()
            if not current:
                raise ValueError("没有可回滚的已采纳方法版本")
            parent_id = current["parent_version_id"]
            parent = db.execute(
                "SELECT * FROM mao_method_versions_v1 WHERE version_id=?", (parent_id,)
            ).fetchone() if parent_id else None
            db.execute(
                "UPDATE mao_method_versions_v1 SET status='rolled_back' WHERE version_id=?",
                (current["version_id"],),
            )
            if parent:
                db.execute(
                    "UPDATE mao_method_versions_v1 SET status='active' WHERE version_id=?",
                    (parent_id,),
                )
            db.execute(
                "INSERT INTO mao_actions_v1(action_id,version_id,action,note) VALUES(?,?,?,?)",
                ("maction_" + uuid.uuid4().hex[:16], current["version_id"], "rollback", _clip(note, 800)),
            )
        return {
            "rolled_back_version_id": current["version_id"],
            "restored_version_id": parent_id,
            "status": "rolled_back",
        }

    def history(self, limit: int = 8) -> dict[str, Any]:
        if not self.path.is_file():
            return {"cycles": [], "methods": []}
        limit = max(1, min(int(limit), 30))
        with closing(self.connect_readonly()) as db:
            cycles = [_decode_cycle(row) for row in db.execute(
                "SELECT cycle_id,status,question,candidate_json,evaluation_json,created_at "
                "FROM mao_cycles_v1 ORDER BY created_at DESC,rowid DESC LIMIT ?", (limit,)
            )]
            methods = [dict(row) for row in db.execute(
                "SELECT version_id,method_key,version_no,method_name,status,parent_version_id,created_at "
                "FROM mao_method_versions_v1 ORDER BY created_at DESC,rowid DESC LIMIT ?", (limit,)
            )]
        return {"cycles": cycles, "methods": methods}


class MaoRSIService:
    """Orchestrates observation → retrieval → hypothesis → practice → evaluation → versioning."""

    def __init__(self, root: str | Path, *, source_dir: str | Path | None = None,
                 db_path: str | Path | None = None, user_memory_path: str | Path | None = None,
                 session_id: str = DEFAULT_SESSION_ID,
                 generator_model: str | None = None, evaluator_model: str | None = None,
                 model_factory: Callable[[str], Any] | None = None,
                 generator: Callable[[str], str] | None = None,
                 evaluator: Callable[[str], str] | None = None):
        self.root = Path(root).resolve()
        self.source_dir = Path(source_dir) if source_dir is not None else Path(
            os.getenv("MAO_RSI_SOURCE_DIR", str(DEFAULT_SOURCE_DIR))
        )
        self.db_path = Path(db_path) if db_path is not None else self.root / "data" / "mao_cognition_rsi.db"
        self.user_memory_path = Path(user_memory_path) if user_memory_path is not None else self.root / "data" / "user_memory.db"
        self.session_id = session_id
        self.generator_model = (generator_model or os.getenv("MAO_RSI_GENERATOR_MODEL", DEFAULT_GENERATOR_MODEL)).strip()
        self.evaluator_model = (evaluator_model or os.getenv("MAO_RSI_EVALUATOR_MODEL", DEFAULT_EVALUATOR_MODEL)).strip()
        self.model_factory = model_factory
        self.generator = generator
        self.evaluator = evaluator
        self.store = MaoRSIStore(self.db_path)
        self._clients: dict[str, Any] = {}
        if not self.generator_model or not self.evaluator_model:
            raise ValueError("毛选 RSI 必须配置生成模型和独立评估模型")

    def _client(self, model: str):
        if model not in self._clients:
            if self.model_factory is not None:
                self._clients[model] = self.model_factory(model)
            else:
                from app.knowledge.ollama_client import OllamaClient
                self._clients[model] = OllamaClient(model=model, timeout=240, response_format="json")
        return self._clients[model]

    def _generate(self, prompt: str) -> str:
        # GM_MAO_ZH_GENERATION_V1
        if self.generator is not None or self.model_factory is not None:
            return self.generator(prompt) if self.generator is not None else self._client(self.generator_model).generate(prompt)
        prompt = '你是中文学术研究助手。所有自然语言字段必须使用简体中文。仅保留JSON键名、固定枚举值、文献ID及原文引用不翻译。不允许编造页码、出处或实践结果。\\n' + prompt
        first = self.generator(prompt) if self.generator is not None else self._client(self.generator_model).generate(prompt)
        if _gm_mao_zh_valid(first):
            return first
        prompt = '上次的JSON含有非中文叙述。请仅将自然语言值改写为简体中文，保持JSON键名、枚举、所有出处ID和引用原文不变。仅返回完整JSON。\\n' + first
        second = self.generator(prompt) if self.generator is not None else self._client(self.generator_model).generate(prompt)
        if not _gm_mao_zh_valid(second):
            raise ValueError("MAO_RSI_CHINESE_OUTPUT_INVALID")
        return second

    def _evaluate(self, prompt: str) -> str:
        if self.evaluator is None and self.model_factory is None:
            prompt = '评估理由与自然语言解释必须使用简体中文；固定JSON键名与枚举值保持原样。\\n' + prompt
        if self.generator_model == self.evaluator_model:
            raise PermissionError("毛选 RSI 的独立评估模型不能与生成模型相同")
        return self.evaluator(prompt) if self.evaluator is not None else self._client(self.evaluator_model).generate(prompt)

    def sync_sources(self) -> dict[str, Any]:
        """Index local PDF/TXT/MD files; original source files are never modified."""
        self.store.ensure_schema()
        if not self.source_dir.is_dir():
            return {"status": "source_dir_missing", "source_dir": str(self.source_dir),
                    "indexed": 0, "unchanged": 0, "chunks_added": 0, "errors": []}
        files = sorted(
            path for path in self.source_dir.rglob("*")
            if path.is_file() and path.suffix.casefold() in SUPPORTED_SUFFIXES
        )
        present_keys: set[str] = set()
        indexed = unchanged = chunks_added = 0
        errors: list[dict[str, str]] = []
        for path in files:
            try:
                resolved = path.resolve()
                source_key = _sha_text(str(resolved).casefold())
                present_keys.add(source_key)
                if resolved.stat().st_size > MAX_SOURCE_BYTES:
                    raise ValueError("文件超过 200 MB")
                digest = _sha_file(resolved)
                source_id = _sha_text(source_key + ":" + digest)[:32]
                existing = None
                if self.store.path.is_file():
                    with closing(self.store.connect_readonly()) as db:
                        existing = db.execute(
                            "SELECT source_id FROM mao_sources_v1 WHERE source_id=?", (source_id,)
                        ).fetchone()
                if existing:
                    with closing(self.store.connect()) as db, db:
                        db.execute("UPDATE mao_sources_v1 SET is_current=0 WHERE source_key=?", (source_key,))
                        db.execute("UPDATE mao_sources_v1 SET is_current=1 WHERE source_id=?", (source_id,))
                    unchanged += 1
                    continue
                pages = extract_document_pages(resolved)
                chunks: list[dict[str, Any]] = []
                for page_number, page_text in pages:
                    chunks.extend(chunk_page_text(page_text, page_number))
                if not chunks:
                    raise ValueError("没有可索引正文（可能是扫描版 PDF，需要 OCR），未保存空来源")
                with closing(self.store.connect()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("UPDATE mao_sources_v1 SET is_current=0 WHERE source_key=?", (source_key,))
                    db.execute(
                        "INSERT INTO mao_sources_v1(source_id,source_key,source_path,file_name,file_sha256,"
                        "file_size,modified_ns,is_current,page_count,chunk_count) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (source_id, source_key, str(resolved), resolved.name, digest,
                         resolved.stat().st_size, resolved.stat().st_mtime_ns, 1, len(pages), len(chunks)),
                    )
                    for chunk in chunks:
                        db.execute(
                            "INSERT INTO mao_chunks_v1(chunk_id,source_id,page_number,chunk_index,char_start,"
                            "char_end,content,content_sha256) VALUES(?,?,?,?,?,?,?,?)",
                            ("mchunk_" + uuid.uuid4().hex[:18], source_id, chunk["page_number"],
                             chunk["chunk_index"], chunk["char_start"], chunk["char_end"],
                             chunk["content"], chunk["content_sha256"]),
                        )
                indexed += 1
                chunks_added += len(chunks)
            except Exception as exc:
                errors.append({"file": path.name, "error": f"{type(exc).__name__}: {str(exc)[:240]}"})
        # Missing files are retained for historical provenance but no longer retrieved.
        if self.store.path.is_file():
            with closing(self.store.connect()) as db, db:
                current_rows = db.execute(
                    "SELECT DISTINCT source_key FROM mao_sources_v1 WHERE is_current=1"
                ).fetchall()
                missing_keys = [row[0] for row in current_rows if row[0] not in present_keys]
                for key in missing_keys:
                    db.execute("UPDATE mao_sources_v1 SET is_current=0 WHERE source_key=?", (key,))
        return {"status": "completed", "source_dir": str(self.source_dir),
                "files_seen": len(files), "indexed": indexed, "unchanged": unchanged,
                "chunks_added": chunks_added, "errors": errors}

    def retrieve_evidence(self, query: str, *, top_k: int = 5) -> list[dict[str, Any]]:
        if not self.store.path.is_file() or not query.strip():
            return []
        if not 1 <= top_k <= 20:
            raise ValueError("top_k 必须为 1-20")
        with closing(self.store.connect_readonly()) as db:
            rows = [dict(row) for row in db.execute(
                "SELECT c.chunk_id,c.source_id,c.page_number,c.chunk_index,c.content,"
                "s.file_name,s.source_path,s.file_sha256 "
                "FROM mao_chunks_v1 c JOIN mao_sources_v1 s ON s.source_id=c.source_id "
                "WHERE s.is_current=1 ORDER BY s.file_name,c.page_number,c.chunk_index"
            )]
        if not rows:
            return []
        query_terms = tokens(query)
        if not query_terms:
            return []
        token_sets = [tokens(row["content"]) for row in rows]
        df = Counter(term for terms in token_sets for term in terms)
        average_length = max(1.0, sum(len(items) for items in token_sets) / len(token_sets))
        total = len(rows)
        scored: list[dict[str, Any]] = []
        for row, terms in zip(rows, token_sets):
            common = query_terms & terms
            if not common:
                continue
            tf = Counter(terms)
            score = 0.0
            for term in common:
                idf = math.log(1.0 + (total - df[term] + 0.5) / (df[term] + 0.5))
                freq = tf[term]
                denominator = freq + 1.2 * (0.25 + 0.75 * len(terms) / average_length)
                score += idf * (freq * 2.2 / denominator)
            scored.append({**row, "evidence_id": row["chunk_id"],
                           "retrieval_score": round(score, 6),
                           "matched_terms": sorted(common)[:20]})
        return sorted(scored, key=lambda item: item["retrieval_score"], reverse=True)[:top_k]

    def latest_interaction(self, session_id: str | None = None) -> dict[str, str] | None:
        """Read the latest saved GrowthMentor interaction; never writes user_memory.db."""
        session_id = session_id or self.session_id
        pairs, pending = session_exchanges(self.user_memory_path, session_id)
        if pending and (not pairs or self._is_feedback(pending)):
            return {"session_id": session_id, "question": pending, "answer": ""}
        return pairs[-1] if pairs else None

    @staticmethod
    def _is_feedback(text: str) -> bool:
        return text.strip().startswith(("实践反馈：", "实践反馈:", "实践结果：", "实践结果:"))

    @staticmethod
    def _strip_feedback_prefix(text: str) -> str:
        return re.sub(r"^\s*实践(?:反馈|结果)\s*[:：]\s*", "", text, count=1).strip()

    def run_from_text(self, text: str, *, session_id: str | None = None, progress=None) -> dict[str, Any]:
        session_id = session_id or self.session_id
        value = str(text or "").strip()
        if value and self._is_feedback(value):
            return self.submit_feedback(self._strip_feedback_prefix(value), session_id=session_id, progress=progress)
        if value:
            return self.run_cycle(value, session_id=session_id, source_kind="manual", progress=progress)
        return self.run_from_latest_interaction(session_id=session_id, progress=progress)

    def run_from_latest_interaction(self, *, session_id: str | None = None, progress=None) -> dict[str, Any]:
        session_id = session_id or self.session_id
        interaction = self.latest_interaction(session_id)
        if not interaction or not interaction.get("question"):
            return {"status": "no_new_input", "message": "没有找到新的 GrowthMentor 对话；请输入当前问题。"}
        question = interaction["question"]
        answer = interaction.get("answer", "")
        source_hash = _sha_text(_json([session_id, question, answer]))
        if self._is_feedback(question):
            if not self.store.latest_pending_cycle(session_id):
                return {"status": "no_pending_feedback",
                        "message": "最近对话标记为实践反馈，但当前没有等待反馈的候选。"}
            return self.submit_feedback(self._strip_feedback_prefix(question), session_id=session_id, progress=progress)
        return self.run_cycle(question, assistant_answer=answer, session_id=session_id,
                              source_hash=source_hash, source_kind="growth_session", progress=progress)

    def _build_reasoning_prompt(self, question: str, assistant_answer: str,
                                evidence: list[dict[str, Any]]) -> str:
        evidence_text = "\n\n".join(
            f"[EVIDENCE_ID={item['evidence_id']} | SOURCE={item['file_name']} | PAGE={item['page_number']} | SHA={item['file_sha256'][:12]}]\n"
            f"{_clip(item['content'], 1800)}"
            for item in evidence
        )
        return (
            "你是个人认知系统中的历史思想方法分析器。任务不是复述毛选，也不是模仿历史人物发言。"
            "你必须只依据下列本地原文片段，分析它们是否能帮助处理当前问题。"
            "必须区分原文明确表达、你的解释、现代情境迁移假设；不得把历史条件等同于今天。"
            "如果证据不适用，applicability 必须为 not_applicable，并说明原因；不能为了给建议而强行套用。"
            "不要虚构原文、章节、页码、作者观点或实践结果。evidence_ids 只能从给定 ID 中选择。"
            "输出严格 JSON，不要 Markdown。字段：applicability(applicable/partial/not_applicable),"
            "method_name, problem_reframing, source_grounded_principle, conditions(list), limitations(list),"
            "transfer_hypothesis, practice_action, expected_observation, evidence_ids(list), caution。\n\n"
            f"当前问题：\n{_clip(question, 2500)}\n\n"
            f"GrowthMentor 最近回答（仅作为上下文，不视为实践结果）：\n{_clip(assistant_answer, 2500)}\n\n"
            f"可用原文证据：\n{evidence_text}\n\n"
            "评分与方法迁移要求：提出一个小而可检验的行动；给出可观察结果；指出至少一个适用边界。"
        )

    def _validate_candidate(self, raw: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
        value = _parse_json(raw)
        applicability = value.get("applicability")
        if applicability not in {"applicable", "partial", "not_applicable"}:
            raise ValueError("候选 applicability 无效")
        candidate = {
            "applicability": applicability,
            "method_name": _clip(value.get("method_name"), 120),
            "problem_reframing": _clip(value.get("problem_reframing"), 1200),
            "source_grounded_principle": _clip(value.get("source_grounded_principle"), 1800),
            "conditions": _safe_list(value.get("conditions", []), "conditions"),
            "limitations": _safe_list(value.get("limitations", []), "limitations"),
            "transfer_hypothesis": _clip(value.get("transfer_hypothesis"), 1800),
            "practice_action": _clip(value.get("practice_action"), 1800),
            "expected_observation": _clip(value.get("expected_observation"), 1200),
            "caution": _clip(value.get("caution"), 1200),
        }
        if applicability != "not_applicable":
            required = ("method_name", "problem_reframing", "source_grounded_principle",
                        "transfer_hypothesis", "practice_action", "expected_observation")
            if any(not candidate[key] for key in required):
                raise ValueError("适用候选缺少必要字段")
            if not candidate["conditions"] or not candidate["limitations"]:
                raise ValueError("候选必须明确适用条件和适用边界")
        evidence_ids = _safe_list(value.get("evidence_ids", []), "evidence_ids", maximum=10, length=100)
        valid_ids = {item["evidence_id"] for item in evidence}
        if any(item not in valid_ids for item in evidence_ids):
            raise ValueError("模型引用了本轮检索结果之外的证据 ID")
        if applicability != "not_applicable" and not evidence_ids:
            raise ValueError("适用候选必须引用至少一条检索证据")
        candidate["evidence_ids"] = evidence_ids
        candidate["evidence_refs"] = [
            {"evidence_id": item["evidence_id"], "file_name": item["file_name"],
             "page_number": item["page_number"], "source_path": item["source_path"],
             "file_sha256": item["file_sha256"], "excerpt": _clip(item["content"], 900)}
            for item in evidence if item["evidence_id"] in set(evidence_ids)
        ]
        return candidate

    def run_cycle(self, question: str, *, assistant_answer: str = "",
                  session_id: str | None = None, source_hash: str = "",
                  source_kind: str = "manual", progress=None) -> dict[str, Any]:
        session_id = session_id or self.session_id
        question = _clip(question, 2500)
        assistant_answer = _clip(assistant_answer, 3500)
        if len(question) < 3:
            raise ValueError("当前问题至少需要 3 个字符")
        base_hash = source_hash or _sha_text(_json([session_id, source_kind, question, assistant_answer]))
        if progress: progress("observe")
        sync = self.sync_sources()
        if self.store.path.is_file():
            with closing(self.store.connect_readonly()) as db:
                source_ids = [row[0] for row in db.execute(
                    "SELECT source_id FROM mao_sources_v1 WHERE is_current=1 ORDER BY source_id"
                )]
        else:
            source_ids = []
        corpus_hash = _sha_text(_json(source_ids))
        dedupe_hash = _sha_text(base_hash + ":" + corpus_hash)
        existing = self.store.has_source_hash(dedupe_hash)
        if existing:
            if existing["status"] == "generation_failed" and source_kind == "manual":
                dedupe_hash = _sha_text(dedupe_hash + ":manual-retry:" + uuid.uuid4().hex)
            else:
                return {"status": "duplicate", "cycle_id": existing["cycle_id"],
                        "message": "相同输入和资料版本已经处理过，没有重复创建 RSI 记录。"}
        if progress: progress("retrieve")
        evidence = self.retrieve_evidence(question + "\n" + assistant_answer, top_k=5)
        cycle_id = "maocycle_" + uuid.uuid4().hex[:16]
        if not evidence:
            self.store.add_cycle(
                cycle_id=cycle_id, session_id=session_id, source_hash=dedupe_hash,
                question=question, assistant_answer=assistant_answer, evidence=[], candidate={},
                status="no_evidence", error_text="当前资料库没有检索到足够相关的原文片段",
            )
            return {"status": "no_evidence", "cycle_id": cycle_id, "sync": sync,
                    "message": "未检索到足够相关的毛选原文；本轮不生成迁移建议。"}
        try:
            prompt = self._build_reasoning_prompt(question, assistant_answer, evidence)
            if progress: progress("hypothesis")
            candidate = self._validate_candidate(self._generate(prompt), evidence)
        except Exception as exc:
            self.store.add_cycle(
                cycle_id=cycle_id, session_id=session_id, source_hash=dedupe_hash,
                question=question, assistant_answer=assistant_answer, evidence=evidence,
                candidate={}, status="generation_failed",
                error_text=f"{type(exc).__name__}: {str(exc)[:1000]}",
            )
            return {"status": "generation_failed", "cycle_id": cycle_id, "sync": sync,
                    "evidence": evidence, "error": f"{type(exc).__name__}: {str(exc)[:600]}"}
        status = "not_applicable" if candidate["applicability"] == "not_applicable" else "awaiting_practice"
        if progress: progress("practice" if status == "awaiting_practice" else "evaluate")
        self.store.add_cycle(
            cycle_id=cycle_id, session_id=session_id, source_hash=dedupe_hash,
            question=question, assistant_answer=assistant_answer, evidence=evidence,
            candidate=candidate, status=status,
        )
        return {
            "status": status, "cycle_id": cycle_id, "sync": sync,
            "evidence": candidate["evidence_refs"], "candidate": candidate,
            "message": ("原文证据不支持直接迁移，本轮只记录不适用判断。" if status == "not_applicable"
                        else "已形成待实践验证的方法假设；尚未将其标记为有效方法。"),
        }

    def submit_feedback(self, feedback_text: str, *, session_id: str | None = None, progress=None) -> dict[str, Any]:
        session_id = session_id or self.session_id
        feedback_text = _clip(feedback_text, 3000)
        if len(feedback_text) < 5:
            raise ValueError("实践反馈至少需要 5 个字符")
        pending = self.store.latest_pending_cycle(session_id)
        if not pending:
            raise ValueError("当前没有等待实践反馈的毛选 RSI 候选")
        if self.generator_model == self.evaluator_model:
            raise PermissionError("生成模型与独立评估模型相同，阻止本轮 RSI 评估")
        candidate = pending["candidate"]
        method_key = _sha_text(str(candidate.get("method_name", "")).casefold())[:24]
        previous = self.store.active_method(method_key)
        previous_text = "无历史已采纳版本"
        if previous:
            previous_text = previous["content_json"]
        prompt = (
            "你是独立评估器。评估一项思想方法迁移假设在一次真实实践中的结果。"
            "不能因为结果符合预期就宣称普遍有效，也不能把一次失败直接视为原文思想错误。"
            "区分执行质量、外部条件、证据充分性和方法本身。若反馈没有真实结果，outcome=insufficient。"
            "同时比较历史已采纳版本（如果存在）与本候选，但不能虚构统计显著性。"
            "只输出严格 JSON：outcome(supports/mixed/contradicts/insufficient), score(1-5),"
            "reason, strengths(list), weaknesses(list), regression_risks(list), comparison_to_previous,"
            "revision_suggestion, next_test。\n\n"
            f"当前问题：\n{_clip(pending['question'], 1800)}\n\n"
            f"原文依据与候选方法：\n{_clip(_json(candidate), 5000)}\n\n"
            f"预期观察：\n{candidate.get('expected_observation','')}\n\n"
            f"实际实践反馈：\n{feedback_text}\n\n"
            f"历史已采纳版本：\n{_clip(previous_text, 3000)}"
        )
        if progress: progress("evaluate")
        try:
            evaluation = _parse_json(self._evaluate(prompt))
            outcome = evaluation.get("outcome")
            score = evaluation.get("score")
            if outcome not in {"supports", "mixed", "contradicts", "insufficient"}:
                raise ValueError("评估 outcome 无效")
            if type(score) is not int or not 1 <= score <= 5:
                raise ValueError("评估 score 必须为 1-5 整数")
            evaluation = {
                "outcome": outcome, "score": score,
                "reason": _clip(evaluation.get("reason"), 1800),
                "strengths": _safe_list(evaluation.get("strengths", []), "strengths"),
                "weaknesses": _safe_list(evaluation.get("weaknesses", []), "weaknesses"),
                "regression_risks": _safe_list(evaluation.get("regression_risks", []), "regression_risks"),
                "comparison_to_previous": _clip(evaluation.get("comparison_to_previous"), 1200),
                "revision_suggestion": _clip(evaluation.get("revision_suggestion"), 1200),
                "next_test": _clip(evaluation.get("next_test"), 1200),
                "scope_note": "这是单次实践的方向性评估，不代表统计显著或跨场景普遍有效。",
            }
        except Exception as exc:
            evaluation = {
                "outcome": "evaluation_failed", "score": 1,
                "reason": f"{type(exc).__name__}: {str(exc)[:800]}",
                "strengths": [], "weaknesses": [], "regression_risks": [],
                "comparison_to_previous": "未完成", "revision_suggestion": "检查独立评估器输出后重试",
                "next_test": "补充可核验的实际结果", "scope_note": "评估失败，不允许采纳。",
            }
            status = "evaluation_failed"
            saved = self.store.record_feedback(pending["cycle_id"], feedback_text, evaluation, status)
            return {"status": status, **saved, "evaluation": evaluation}
        if outcome in {"supports", "mixed"} and score >= 3:
            status = "evaluated_ready"
        elif outcome == "contradicts":
            status = "evaluated_revise"
        else:
            status = "evaluated_insufficient"
        saved = self.store.record_feedback(pending["cycle_id"], feedback_text, evaluation, status)
        if progress: progress("update" if status == "evaluated_ready" else "evaluate")
        return {"status": status, **saved, "evaluation": evaluation,
                "message": "独立评估完成；通过候选仍需你明确采纳，系统不会自动改变有效方法版本。"}

    def approve_candidate(self, cycle_id: str, note: str = "") -> dict[str, Any]:
        return self.store.promote_cycle(cycle_id, note)

    def rollback_latest_method(self, note: str = "用户请求回滚") -> dict[str, Any]:
        return self.store.rollback_latest_method(note)

    def status(self) -> dict[str, Any]:
        result = self.store.status()
        result.update({
            "source_dir": str(self.source_dir),
            "generator_model": self.generator_model,
            "evaluator_model": self.evaluator_model,
            "automatic_execution": "disabled_by_default",
            "writes_to_user_memory": False,
            "writes_to_original_sources": False,
            "uses_p5_p6_p7": False,
        })
        return result

    def history(self, limit: int = 8) -> dict[str, Any]:
        return self.store.history(limit)


def mentor_context_from_db(db_path: str | Path, question: str, *, max_items: int = 2) -> list[dict[str, str]]:
    """Read only human-approved, active method cards; never creates or changes a DB."""
    path = Path(db_path)
    if not path.is_file() or not isinstance(question, str) or not question.strip():
        return []
    max_items = max(1, min(int(max_items), 3))
    try:
        db = connect_sqlite_readonly(path, timeout=3, query_only=True)
        try:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='mao_method_versions_v1'"
            ).fetchone():
                return []
            rows = db.execute(
                "SELECT method_name,content_json,version_no FROM mao_method_versions_v1 "
                "WHERE status='active' ORDER BY created_at DESC,rowid DESC LIMIT 50"
            ).fetchall()
            q_tokens = tokens(question)
            notes = []
            for row in rows:
                candidate = json.loads(row["content_json"] or "{}")
                key_text = " ".join(str(candidate.get(k, "")) for k in
                    ("method_name", "problem_reframing", "transfer_hypothesis", "conditions"))
                if q_tokens and not (q_tokens & tokens(key_text)):
                    continue
                cites = []
                for ref in candidate.get("evidence_refs", [])[:3]:
                    if isinstance(ref, dict):
                        cites.append(f"{ref.get('file_name','')} 第{ref.get('page_number','?')}页")
                notes.append({
                    "category": "mao_human_approved_method",
                    "text": (
                        f"【本人已确认的毛选思想方法 v{row['version_no']}】"
                        f"方法：{row['method_name']}；"
                        f"实践假设：{candidate.get('transfer_hypothesis','')}；"
                        f"适用条件：{candidate.get('conditions', [])}；"
                        f"边界：{candidate.get('limitations', [])}；"
                        f"史料定位：{'；'.join(cites)}。"
                        "只作为可检验的方法参考，不视为已证明的现实事实，也不等同历史情境。"
                    ),
                })
                if len(notes) >= max_items:
                    break
            return notes
        finally:
            db.close()
    except (sqlite3.Error, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return []


def _gm_mao_zh_valid(raw):
    import re
    try:
        data = _parse_json(raw)
    except (ValueError, TypeError, KeyError):
        return False
    excluded = {"applicability", "status", "decision", "evidence_refs", "source_ids", "source_ref", "file_sha256", "cycle_id", "version_id"}
    texts = []
    def collect(value, key=""):
        if key in excluded or key.endswith("_id") or key.endswith("_ids"):
            return
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for k, v in value.items():
                collect(v, str(k))
        elif isinstance(value, list):
            for v in value:
                collect(v, key)
    collect(data)
    narrative = [s for s in texts if len(s.strip()) >= 12]
    if not narrative:
        return False
    for s in narrative:
        english = len(re.findall(r"[A-Za-z]", s))
        han = len(re.findall(r"[\u4e00-\u9fff]", s))
        if english >= 24 and han < max(3, english // 10):
            return False
    return sum(len(re.findall(r"[\u4e00-\u9fff]", s)) for s in narrative) >= 8
