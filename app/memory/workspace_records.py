"""Append-only user entries in the existing engine. Reads never provision storage."""

from __future__ import annotations

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from app.core.sqlite_utils import readonly_sqlite
from app.core.value_codec import strict_canonical_json, utc_iso_z

_TABLE = "gm_workspace_entries_v1"
_SCHEMA = f"""CREATE TABLE IF NOT EXISTS {_TABLE}(
    entry_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL,
    fields TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    PRIMARY KEY(entry_id,revision)
)"""


def entries(path, kinds, *, include_inactive=False, limit=None, project_id=None):
    """Only current revisions. A withdrawal never resurrects an older revision."""
    if not kinds or not Path(path).is_file():
        return []
    with readonly_sqlite(path, timeout=0.25, query_only=True) as conn:
        return current_entries(
            conn, kinds, include_inactive=include_inactive, limit=limit, project_id=project_id
        )


def current_entries(
    conn,
    kinds,
    *,
    include_inactive=False,
    limit=None,
    project_id=None,
    entry_id=None,
    status=None,
    due_before=None,
):
    """Use the caller's transaction for dependent reads and writes."""
    conn.row_factory = sqlite3.Row
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,)
    ).fetchone():
        return []
    where = "" if include_inactive else " AND a.state='active'"
    params = list(kinds)
    if entry_id is not None:
        where += " AND a.entry_id=?"
        params.append(entry_id)
    if project_id is not None:
        where += " AND json_extract(a.fields,'$.project_id')=?"
        params.append(project_id)
    order = "a.rowid DESC"
    if status is not None:
        where += " AND json_extract(a.fields,'$.status')=?"
        params.append(status)
    if due_before is not None:
        where += " AND json_extract(a.fields,'$.due')<=?"
        params.append(due_before)
        order = "json_extract(a.fields,'$.due') ASC,a.rowid ASC"
    query = f"""SELECT a.* FROM {_TABLE} a
       WHERE a.kind IN ({",".join("?" for _ in kinds)}) {where}
         AND NOT EXISTS (SELECT 1 FROM {_TABLE} b
             WHERE a.entry_id=b.entry_id AND a.revision < b.revision)
       ORDER BY {order} LIMIT ?"""
    return [
        dict(dict(r), fields=json.loads(r["fields"]))
        for r in conn.execute(query, (*params, limit if limit is not None else -1))
    ]


@contextmanager
def transaction(path):
    """All desktop writes require an existing engine and commit as a unit."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("找不到当前工作台数据库，请先检查数据目录。")
    with (
        closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)) as conn,
        conn,
    ):
        conn.execute("BEGIN IMMEDIATE")
        yield conn


def append_entry(path, kind, fields, *, entry_id=None, revision=0, state="active"):
    with transaction(path) as conn:
        return add_revision(conn, kind, fields, entry_id=entry_id, revision=revision, state=state)


def add_revision(conn, kind, fields, *, entry_id=None, revision=0, state="active"):
    entry_id = entry_id or uuid4().hex
    content = strict_canonical_json(fields)
    conn.execute(_SCHEMA)
    last = conn.execute(
        f"SELECT revision,kind,state,fields FROM {_TABLE} WHERE entry_id=? ORDER BY revision DESC LIMIT 1",
        (entry_id,),
    ).fetchone()
    if last and last[1:] == (kind, state, content):
        return entry_id
    if (last and (last[0] != revision or last[1] != kind or last[2] != "active")) or (
        not last and revision
    ):
        raise ValueError("记录已变化，请刷新后重新核对。")
    conn.execute(
        f"INSERT INTO {_TABLE} VALUES(?,?,?,?,?,?)",
        (entry_id, revision + 1, kind, state, content, utc_iso_z()),
    )
    return entry_id


def withdraw(path, entry):
    return append_entry(
        path,
        entry["kind"],
        entry["fields"],
        entry_id=entry["entry_id"],
        revision=entry["revision"],
        state="withdrawn",
    )


def as_row(entry):
    fields = entry["fields"]
    ref = f"{_TABLE}:{entry['entry_id']}:v{entry['revision']}"
    return dict(
        id=f"local:{entry['entry_id']}",
        title=fields["title"],
        entity_type=entry["kind"],
        fields=fields,
        source_ref=ref,
        updated_at=entry["changed_at"],
        status=fields.get("status", "SELF_REPORTED"),
        project_id=fields.get("project_id"),
        occurred_at=fields.get("occurred_at"),
        provenance=dict(
            source_ref=fields.get("source_ref") or ref,
            source_id=entry["entry_id"],
            review_status="NOT_INDEPENDENTLY_VERIFIED",
            trust_class="user_self_report",
        ),
    )


def current_entry(conn, kind, key):
    if not isinstance(key, str) or not key:
        return None
    rows = current_entries(conn, [kind], entry_id=key, limit=1)
    return rows[0] if rows else None


def require_entry(conn, kind, key):
    row = current_entry(conn, kind, key)
    if row is None:
        raise ValueError("找不到对应版本，请刷新。")
    return row


def revise(conn, row, **changes):
    return add_revision(
        conn,
        row["kind"],
        dict(row["fields"], **changes),
        entry_id=row["entry_id"],
        revision=row["revision"],
    )
