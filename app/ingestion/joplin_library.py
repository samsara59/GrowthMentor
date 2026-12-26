"""Content-addressed, local-only Joplin Markdown and resources in the engine DB."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing

from app.core.value_codec import sha256_bytes, sha256_text, utc_iso_z
from app.core.sqlite_utils import readonly_sqlite
from app.memory.workspace_records import transaction

# Keep the old bytes available for references to previous versions.
_CONTENT = "gm_joplin_content_v1"
_FILES = "gm_joplin_files_v1"
_HISTORY = "gm_joplin_history_v1"


def _schema(conn):
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {_CONTENT}(digest TEXT PRIMARY KEY,body BLOB NOT NULL)"
    )
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {_FILES}(
        folder TEXT, name TEXT, kind TEXT, digest TEXT, active INTEGER, PRIMARY KEY(folder,name))""")
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {_HISTORY}(
        folder TEXT, name TEXT, digest TEXT, changed_at TEXT, active INTEGER)""")


def import_export(path, report):
    if report.truncated or not report.markdown_files:
        raise ValueError("请先选取包含 Markdown 笔记的完整目录，可分目录导入。")
    folder = sha256_text(str(report.root))
    stamp = utc_iso_z()
    stats = dict(added=0, changed=0, unchanged=0, duplicates=0, missing=0, attachments=0, failed=[])
    # Stage outside the live database so slow disk reads never hold its write lock.
    with (
        tempfile.TemporaryDirectory() as tmp,
        closing(sqlite3.connect(Path(tmp) / "batch.db")) as stage,
    ):
        stage.execute("CREATE TABLE files(name TEXT PRIMARY KEY, kind TEXT,digest TEXT,body BLOB)")
        files = [(note.path, "note") for note in report.markdown_files]
        files.extend((item, "attachment") for item in report.attachments)
        for file, kind in files:
            rel = file.relative_to(report.root).as_posix()
            try:
                if file.resolve() != file.absolute() or not file.is_file():
                    raise ValueError("文件已变化或为链接")
                limit = (8 if kind == "note" else 32) * 1024 * 1024
                with file.open("rb") as stream:
                    raw = stream.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError("超过单文件大小上限")
                if kind == "note":
                    raw.decode("utf-8-sig")
                stage.execute(
                    "INSERT INTO files VALUES(?,?,?,?)", (rel, kind, sha256_bytes(raw), raw)
                )
            except (OSError, ValueError) as exc:
                stats["failed"].append(f"{rel} · {exc}")
        with transaction(path) as db:
            _schema(db)
            old = dict(
                db.execute(
                    f"SELECT name,digest FROM {_FILES} WHERE folder=? AND active=1", (folder,)
                )
            )
            for name, kind, digest, raw in stage.execute("SELECT * FROM files"):
                previous = old.pop(name, None)
                stats["attachments"] += int(kind == "attachment")
                if previous == digest:
                    stats["unchanged"] += 1
                    continue
                cursor = db.execute(f"INSERT OR IGNORE INTO {_CONTENT} VALUES(?,?)", (digest, raw))
                stats["duplicates"] += int(cursor.rowcount == 0)
                stats["added" if not previous else "changed"] += 1
                db.execute(
                    f"INSERT OR REPLACE INTO {_FILES} VALUES(?,?,?,?,1)",
                    (folder, name, kind, digest),
                )
                db.execute(
                    f"INSERT INTO {_HISTORY} VALUES(?,?,?,?,1)", (folder, name, digest, stamp)
                )
            if not stats["failed"]:
                for name, digest in old.items():
                    db.execute(
                        f"UPDATE {_FILES} SET active=0 WHERE folder=? AND name=?", (folder, name)
                    )
                    db.execute(
                        f"INSERT INTO {_HISTORY} VALUES(?,?,?,?,0)", (folder, name, digest, stamp)
                    )
                stats["missing"] = len(old)
    return stats


def notes(path, *, needle="", limit=2500):
    if not Path(path).is_file():
        return []
    with readonly_sqlite(path, timeout=0.25, query_only=True) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_FILES,)
        ).fetchone():
            return []
        rows = db.execute(f"""SELECT f.name,f.folder,f.digest,c.body FROM {_FILES} f
            JOIN {_CONTENT} c ON c.digest=f.digest
            WHERE f.active=1 AND f.kind='note' ORDER BY f.rowid DESC""")
        hits = []
        for name, folder, digest, raw in rows:
            text = raw.decode("utf-8-sig")
            if needle and needle not in name.casefold() and needle not in text.casefold():
                continue
            ref = f"joplin:{folder[:12]}:{name}#{digest[:16]}"
            hits.append(
                dict(
                    id=ref,
                    title=Path(name).stem,
                    entity_type="knowledge",
                    status="IMPORTED",
                    source_ref=ref,
                    project_id=None,
                    provenance={"source_ref": ref, "trust_class": "source_document"},
                    fields=dict(content=text if needle else text[:1200], source_ref=ref),
                )
            )
            if len(hits) >= limit:
                break
        return hits
