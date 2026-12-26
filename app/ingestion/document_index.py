"""Page-level local text and OCR with content-addressed original files."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from app.core.sqlite_utils import readonly_sqlite
from app.core.value_codec import sha256_bytes, sha256_text, utc_iso_z
from app.ingestion.joplin_library import _schema, _CONTENT, _FILES, _HISTORY
from app.memory.workspace_records import transaction

_TEXT = "gm_document_passages_v1"
_FORMATS = {".pdf", ".docx", ".png", ".jpg", ".jpeg"}
_MAX = 32 * 1024 * 1024


def _extract(raw, ext):
    from app.ingestion.loader import load_document

    with TemporaryDirectory() as tmp:
        p = Path(tmp) / ("document" + ext)
        p.write_bytes(raw)
        if ext == ".docx":
            with ZipFile(p) as archive:
                if sum(i.file_size for i in archive.infolist()) > 128 * 1024 * 1024:
                    raise ValueError("解压后文件过大")
        records = load_document(p, ocr_fallback=True, offline=True)
        if not records:
            raise ValueError("未识别到文字，请核对文件或离线 OCR 模型")
        return records


def _sources(path, files):
    if files is not None:
        for source in files:
            p = Path(source)
            yield sha256_text(str(p.parent.resolve())), p.name, None, p
        return
    with readonly_sqlite(path, query_only=True) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_FILES,)
        ).fetchone():
            return
        refs = db.execute(
            f"SELECT folder,name,digest FROM {_FILES} WHERE kind='attachment' AND active=1"
        ).fetchall()
    for folder, name, digest in refs:
        if Path(name).suffix.lower() in _FORMATS:
            yield folder, name, digest, None


def index_documents(path, files=None):
    """Process one document per transaction. None selects active Joplin resources."""
    if not Path(path).is_file():
        raise FileNotFoundError("主数据库缺失")
    result = dict(indexed=0, reused=0, passages=0, ocr=0, errors=[])
    for folder, name, digest, source in _sources(path, files):
        try:
            ext = Path(name).suffix.lower()
            if ext not in _FORMATS:
                raise ValueError("暂不支持此文件类型")
            with readonly_sqlite(path, query_only=True) as db:
                if source:
                    with source.open("rb") as stream:
                        raw = stream.read(_MAX + 1)
                    if len(raw) > _MAX:
                        raise ValueError("文件超过 32 MiB")
                    digest = sha256_bytes(raw)
                else:
                    raw = None
                cached = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_TEXT,)
                ).fetchone()
                if cached:
                    cached = db.execute(
                        f"SELECT 1 FROM {_TEXT} WHERE digest=? LIMIT 1", (digest,)
                    ).fetchone()
                if not cached and raw is None:
                    stored = db.execute(
                        f"SELECT body FROM {_CONTENT} WHERE digest=? AND length(body)<=?",
                        (digest, _MAX),
                    ).fetchone()
                    if not stored or sha256_bytes(stored[0]) != digest:
                        raise ValueError("附件缺失、校验不一致或超过 32 MiB，请核对原件。")
                    raw = stored[0]
            records = [] if cached else _extract(raw, ext)
            with transaction(path) as db:
                _schema(db)
                db.execute(f"""CREATE TABLE IF NOT EXISTS {_TEXT}(
                    digest TEXT, position INTEGER, location TEXT,method TEXT,content TEXT,
                    PRIMARY KEY(digest,position))""")
                if source:
                    ref = "docs:" + folder
                    old = db.execute(
                        f"SELECT digest FROM {_FILES} WHERE folder=? AND name=?", (ref, name)
                    ).fetchone()
                    if not old or old[0] != digest:
                        db.execute(f"INSERT OR IGNORE INTO {_CONTENT} VALUES(?,?)", (digest, raw))
                        db.execute(
                            f"INSERT OR REPLACE INTO {_FILES} VALUES(?,?,'document',?,1)",
                            (ref, name, digest),
                        )
                        db.execute(
                            f"INSERT INTO {_HISTORY} VALUES(?,?,?,?,1)",
                            (ref, name, digest, utc_iso_z()),
                        )
                db.executemany(
                    f"INSERT OR IGNORE INTO {_TEXT} VALUES (?,?,?,?,?)",
                    ((digest, i, r.location, r.method, r.text) for i, r in enumerate(records)),
                )
            result["reused" if cached else "indexed"] += 1
            result["passages"] += len(records)
            result["ocr"] += sum(r.method == "ocr" for r in records)
        except Exception as exc:
            result["errors"].append(f"{name} · {type(exc).__name__} · {str(exc)[:160]}")
    return result


def passages(path, needle="", limit=2500):
    if not Path(path).is_file():
        return []
    with readonly_sqlite(path, query_only=True, timeout=0.3) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_TEXT,)
        ).fetchone():
            return []
        rows = db.execute(f"""SELECT f.name,f.digest,t.position,t.location,t.method,t.content
           FROM {_FILES} f JOIN {_TEXT} t ON t.digest=f.digest
           WHERE f.active=1 AND f.kind IN ('attachment','document') ORDER BY f.rowid DESC,t.position""")
        hits = []
        seen = set()
        for name, digest, pos, loc, method, content in rows:
            if needle and needle not in (name + " " + content).casefold():
                continue
            ref = f"document:{digest}:{pos}"
            if ref in seen:
                continue
            seen.add(ref)
            label = "OCR 待核对" if method == "ocr" else "文档原文"
            hits.append(
                dict(
                    id=ref,
                    source_ref=ref,
                    entity_type="knowledge",
                    title=f"{name} · {loc}",
                    status=label,
                    project_id=None,
                    provenance=dict(source_ref=ref, trust_class="source_document", method=method),
                    fields=dict(content=content if needle else content[:1200], source_ref=ref),
                )
            )
            if len(hits) >= limit:
                break
        return hits


def library_rows(path, *, needle="", limit=2500):
    from app.ingestion.joplin_library import notes

    docs = passages(path, needle, limit)
    imported = notes(path, needle=needle, limit=limit)
    # Share the cap across providers so a large collection cannot hide the other.
    if not docs or not imported:
        return docs or imported
    doc_count = max(min(len(docs), (limit + 1) // 2), limit - len(imported))
    return docs[:doc_count] + imported[: max(0, limit - doc_count)]
