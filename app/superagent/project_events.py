"""Persistent project-change events -> scoped, atomic, deduplicated autonomous tickets.

First observation establishes a baseline. Later meaningful changes (repo HEAD or
small, allowlisted marker file contents) produce one event per transition.
No source code or marker contents are stored in SQLite. No external writes, no
background daemon and no AI-generated actions. Existing AutonomyEngine is the
sole executor and still enforces the mandate at dispatch time.
"""

import argparse
import hashlib
import json
import time
import uuid
from contextlib import closing

from app.superagent.autonomy import AutonomyEngine, CAPABILITY, available_mandate, queue_inspection
from app.superagent.registry import (
    load_projects, project_status, resolve_project_path, ROOT,
)

MARKERS = (
    "README.md", "pyproject.toml", "requirements.txt",
    "status.json", "artifacts/status.json", "outputs/status.json",
)
MAX_MARKER_BYTES = 256 * 1024


def _stable_hash(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sample_project(project):
    """Read bounded, non-recursive signals. No file contents leave this function."""
    status = project_status(project)
    if not isinstance(status, dict):
        raise ValueError("project_status 必须返回字典")
    folder, _, resolution_issue = resolve_project_path(project, root=ROOT)
    exists = (
        resolution_issue is None
        and folder is not None
        and bool(status.get("exists"))
        and folder.is_dir()
    )
    if folder is None:
        folder = ROOT / ".unresolved_external_project"
    markers = {}
    if exists:
        for label in MARKERS:
            item = folder / label
            # No symlinks or traversal; never hash a huge output or secret tree.
            if item.is_symlink() or any(p.is_symlink() for p in list(item.parents)[:2]):
                continue
            try:
                if not item.is_file() or not item.resolve().is_relative_to(folder):
                    continue
                size = item.stat().st_size
                if size > MAX_MARKER_BYTES:
                    markers[label] = "oversize"  # size changes do not create events
                    continue
                with item.open("rb") as stream:
                    content = stream.read(MAX_MARKER_BYTES + 1)
                markers[label] = ("oversize" if len(content) > MAX_MARKER_BYTES
                                  else hashlib.sha256(content).hexdigest())
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise RuntimeError(f"无法读取项目状态文件 {label}: {type(exc).__name__}") from exc

    # Do not use the parent's repository HEAD for a nested non-repo project.
    own_git = exists and (folder / ".git").exists()
    revision = status.get("revision") if own_git else None
    if own_git and not revision:
        raise RuntimeError("Git HEAD 暂不可读，跳过本次扫描以避免伪变化事件")
    if revision is not None and not isinstance(revision, str):
        revision = str(revision)
    return {
        "exists": exists,
        "revision": revision,
        "markers": markers,
        "registered_path_hash": hashlib.sha256(str(folder).encode("utf-8")).hexdigest(),
    }


def describe_change(old, new):
    changes = []
    if old.get("exists") != new.get("exists"):
        changes.append("目录存在状态")
    if old.get("registered_path_hash") != new.get("registered_path_hash"):
        changes.append("注册路径")
    if old.get("revision") != new.get("revision"):
        changes.append("Git 版本")
    for name in sorted(set(old.get("markers", {})) | set(new.get("markers", {}))):
        if old.get("markers", {}).get(name) != new.get("markers", {}).get(name):
            changes.append(name)
    return ", ".join(changes)[:240] or "项目状态变化"


class ProjectEventEngine(AutonomyEngine):
    def __init__(self, db_path=None):
        super().__init__(db_path)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS project_event_sources_v1 (
                    project_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    sampled_ns INTEGER NOT NULL,
                    sequence INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS project_events_v1 (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    old_fingerprint TEXT NOT NULL,
                    new_fingerprint TEXT NOT NULL,
                    changed_signals TEXT NOT NULL,
                    state TEXT NOT NULL,
                    ticket_id TEXT UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(project_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS idx_project_events_recent_v1
                ON project_events_v1(project_id,sequence);
            """)

    @staticmethod
    def _enqueue_locked(db, project_id, event_id):
        """Queue + event linking in ONE transaction; no orphan ticket on crash.

        Dispatch revalidates mandate, scope and budget before execution.
        """
        selected = available_mandate(db, project_id)
        allowed = selected is not None
        reason = "项目变化在有效持续授权范围内" if allowed else "无有效只读授权；仅记录事件"
        cursor = db.execute(
            "INSERT INTO decisions (project_id,capability,source,outcome,reason) "
            "VALUES (?,?,?,?,?)",
            (project_id, CAPABILITY, "project_event:" + event_id,
             "accepted" if allowed else "observed", reason),
        )
        if not allowed:
            return None
        ticket_id = queue_inspection(db, project_id, cursor.lastrowid, selected["id"])
        db.execute(
            "UPDATE project_events_v1 SET state='queued',ticket_id=? WHERE id=?",
            (ticket_id, event_id),
        )
        db.execute(
            "INSERT INTO ticket_events(ticket_id,event,detail) VALUES (?, ?, ?)",
            (ticket_id, "accepted", "持久化项目事件：" + event_id),
        )
        return ticket_id

    def scan_one(self, project, *, enqueue=True):
        """Atomic baseline/diff admission, safe under repeated/concurrent scans."""
        project_id = project["id"]
        registered = self._project(project_id)  # ignore paths passed by untrusted callers
        sampled_ns = time.time_ns()
        snapshot = sample_project(registered)
        fingerprint = _stable_hash(snapshot)
        source_json = json.dumps(snapshot, sort_keys=True, ensure_ascii=False)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM project_event_sources_v1 WHERE project_id=?",
                (project_id,),
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO project_event_sources_v1 "
                    "(project_id,fingerprint,snapshot_json,sampled_ns,sequence) "
                    "VALUES (?,?,?,?,0)",
                    (project_id, fingerprint, source_json, sampled_ns),
                )
                return {"project_id": project_id, "status": "baseline", "ticket_id": None}
            if row["sampled_ns"] > sampled_ns:
                return {"project_id": project_id, "status": "stale", "ticket_id": None}
            if row["fingerprint"] == fingerprint:
                db.execute(
                    "UPDATE project_event_sources_v1 SET sampled_ns=?,updated_at=CURRENT_TIMESTAMP "
                    "WHERE project_id=?", (sampled_ns, project_id),
                )
                return {"project_id": project_id, "status": "unchanged", "ticket_id": None}
            old = json.loads(row["snapshot_json"])
            summary = describe_change(old, snapshot)
            sequence = row["sequence"] + 1
            event_id = uuid.uuid4().hex
            db.execute(
                "INSERT INTO project_events_v1 "
                "(id,project_id,sequence,old_fingerprint,new_fingerprint,changed_signals,state) "
                "VALUES (?,?,?,?,?,?,'observed')",
                (event_id, project_id, sequence, row["fingerprint"], fingerprint, summary),
            )
            db.execute(
                "UPDATE project_event_sources_v1 SET fingerprint=?,snapshot_json=?,"
                "sampled_ns=?,sequence=?,updated_at=CURRENT_TIMESTAMP WHERE project_id=?",
                (fingerprint, source_json, sampled_ns, sequence, project_id),
            )
            ticket_id = self._enqueue_locked(db, project_id, event_id) if enqueue else None
            return {"project_id": project_id, "status": "queued" if ticket_id else "observed",
                    "event_id": event_id, "changed_signals": summary, "ticket_id": ticket_id}

    def scan_all(self, *, enqueue=True):
        results = []
        for project in load_projects():
            try:
                results.append(self.scan_one(project, enqueue=enqueue))
            except Exception as exc:
                results.append({"project_id": project.get("id", "unknown"),
                                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return results

    def events_dashboard(self):
        with closing(self._connect()) as db:
            sources = [dict(row) for row in db.execute(
                "SELECT project_id,sequence,updated_at FROM project_event_sources_v1 "
                "ORDER BY project_id")]
            events = [dict(row) for row in db.execute(
                "SELECT e.id,e.project_id,e.sequence,e.changed_signals,e.ticket_id,"
                "COALESCE(t.state,e.state) AS state,e.created_at "
                "FROM project_events_v1 e LEFT JOIN tickets t ON t.id=e.ticket_id "
                "ORDER BY e.created_at DESC,e.id DESC LIMIT 40")]
        return {"sources": sources, "events": events}

    def cycle(self, *, limit=10):
        scans = self.scan_all()
        jobs = self.process(limit)
        return {"scans": scans, "executed": jobs, "events": self.events_dashboard()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["scan", "status", "cycle"])
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    engine = ProjectEventEngine()
    if args.action == "scan":
        result = engine.scan_all()
    elif args.action == "status":
        result = engine.events_dashboard()
    else:
        result = engine.cycle(limit=args.limit)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
