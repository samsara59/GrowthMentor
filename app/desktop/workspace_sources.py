"""Allowlisted, read-only source adapters shared by desktop and snapshot export."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3

from app.core.paths import get_data_dir, get_project_root
from app.core.sqlite_utils import readonly_sqlite
from app.memory.workspace_records import as_row, entries


def engine_path(root=None) -> Path:
    configured = os.environ.get("GROWTHMENTOR_ENGINE_DB")
    return (
        Path(configured)
        if configured
        else get_data_dir(root=root or get_project_root()) / "superagent_engine.db"
    )


WORKSPACE_DOMAINS = {"growth": "personal", "projects": "project", "skills": "skill"}

TABLES = {
    "data/superagent_engine.db": [
        ("explicit_goals_v1", "goal"),
        ("gm_data_sources_v1", "data_source"),
        ("gm_registered_projects_v1", "project"),
        ("gm_feedback_errors_v23", "feedback"),
        ("gm_feedback_reflections_v23", "reflection"),
    ],
    "data/superagent_evidence.db": [("evidence_cards_v1", "evidence")],
    "data/superagent_experience.db": [("experience_facts_v1", "experience")],
    "data/superagent_autonomous_experience_v3.db": [("experience_facts_v1", "experience")],
}
# Operational details are local-only. Adding a view never expands the snapshot export.
# Each source is restricted to workspaces where its records have the same meaning.
LIVE_TABLES = {
    "data/superagent_engine.db": {
        "tickets": ("work_item", {"projects", "autonomous", "personal_control"}),
        "project_events_v1": ("event", {"projects", "personal_control"}),
        "gm_data_objects_v1": ("source", {"knowledge_data"}),
        "gm_data_sync_runs_v1": ("workflow_run", {"knowledge_data", "settings"}),
        "professional_reports_v1": ("deliverable", {"projects", "autonomous"}),
        "gm_rsi_runs_v1": ("rsi_cycle", {"rsi", "personal_control"}),
        "gm_p10_evaluations_v1": ("evaluation", {"rsi"}),
        "autonomy_attention_v1": ("attention", {"autonomous"}),
    },
    "data/superagent_autonomous_rsi.db": {
        "rsi_cycles_v1": ("rsi_cycle", {"rsi", "personal_control"}),
        "rsi_attention_v1": ("attention", {"rsi"}),
    },
    "data/superagent_rsi.db": {
        "rsi_experiments_v1": ("evaluation", {"rsi"}),
    },
}
KEYS = {
    "work_item": ("id",),
    "deliverable": ("id",),
    "workflow_run": ("sync_id",),
    "event": ("id",),
    "source": ("object_id",),
    "rsi_cycle": ("cycle_id", "run_id"),
    "evaluation": ("evaluation_id", "experiment_id"),
    "attention": ("attention_id", "id"),
    "goal": ("goal_id", "id"),
    "data_source": ("source_id", "id"),
    "project": ("project_id", "id"),
    "feedback": ("error_id", "id"),
    "reflection": ("reflection_id", "id"),
    "evidence": ("evidence_id", "id"),
    "experience": ("fact_id", "id"),
}
TITLE = ["title", "name", "goal_text", "description", "summary", "short_title", "source_name"]
ALLOW_COLS = {
    "id",
    "goal_id",
    "source_id",
    "project_id",
    "error_id",
    "reflection_id",
    "evidence_id",
    "fact_id",
    "goal_text",
    "title",
    "name",
    "description",
    "summary",
    "domain_type",
    "domain_id",
    "status",
    "created_at",
    "updated_at",
    "importance",
    "source_refs",
    "evidence_refs",
    "target_date",
    "started_at",
    "ended_at",
    "confidence",
    "review_status",
    "trust_class",
    "source_type",
    "source_path",
    "source_uri",
    "data_type",
    "type",
    "category",
    "severity",
    "error_category",
    "expected_result",
    "actual_result",
    "error_description",
    "root_cause_hypothesis",
    "repair_candidate",
    "context",
    "observation",
    "what_worked",
    "what_failed",
    "why_hypothesis",
    "lessons_candidate",
    "next_actions",
    "completed",
    "result",
    "project",
    "source_kind",
    "state",
    "fact_type",
    "revision",
    "exists_flag",
    "integrity_status",
    "last_seen_at",
}


def scan_sqlite(
    path: Path, table: str, kind: str, limit: int, *, display=False, workspace=None, domain_id=None
):
    accepted = {pair for tables in TABLES.values() for pair in tables}
    if display:
        accepted.update((t, k) for group in LIVE_TABLES.values() for t, (k, _) in group.items())
    if (table, kind) not in accepted:
        raise ValueError("Unknown workspace source")
    # 'table' exclusively comes from constant allowlist, never from user input.
    with readonly_sqlite(path, timeout=0.15 if display else 1.5, query_only=True) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            return {"provider_status": "SCHEMA_MISSING", "table": table, "rows": [], "count": None}
        cols = [r[1] for r in db.execute('PRAGMA table_info("' + table + '")').fetchall()]
        conditions = {}
        if display and kind in {"feedback", "reflection"}:
            conditions = {"domain_type": WORKSPACE_DOMAINS.get(workspace), "domain_id": domain_id}
        elif display and workspace == "projects":
            conditions = {"project_id": domain_id}
        filters = {k: v for k, v in conditions.items() if v is not None and k in cols}
        where = " WHERE " + " AND ".join(k + "=?" for k in filters) if filters else ""
        count = db.execute(
            'SELECT COUNT(*) FROM "' + table + '"' + where, tuple(filters.values())
        ).fetchone()[0]
        selected = [c for c in cols if c in ALLOW_COLS]
        if display:
            selected.extend(
                c
                for c in (
                    "occurred_at",
                    "session_id",
                    "capability",
                    "sequence",
                    "relative_path",
                    "ticket_id",
                    "trigger_type",
                    "object_name",
                    "row_count",
                    "records_seen",
                    "kind",
                    "mode",
                    "passed",
                    "independent_evaluation",
                    "case_count",
                    "candidate_id",
                    "completed_at",
                    "source_ticket_id",
                    *KEYS[kind],
                )
                if c in cols and c not in selected
            )
            if kind == "experience" and "content" in cols:
                selected.append("content")
        if not selected:
            return {
                "provider_status": "SCHEMA_MISMATCH",
                "table": table,
                "rows": [],
                "count": count,
            }
        rows = []
        order = next((c for c in ("updated_at", "created_at") if c in selected), None)
        sort = f' ORDER BY "{order}" DESC' if display and order else ""
        cursor = db.execute(
            "SELECT "
            + ",".join('"' + c + '"' for c in selected)
            + ' FROM "'
            + table
            + '"'
            + where
            + sort
            + " LIMIT ?",
            (*filters.values(), limit + 1),
        )
        for i, r in enumerate(cursor):
            if i == limit:
                break
            data = dict(r)
            pk = next((str(data[x]) for x in KEYS[kind] if data.get(x) not in (None, "")), None)
            if not pk:
                pk = hashlib.sha256(
                    json.dumps(data, sort_keys=True, default=str).encode()
                ).hexdigest()[:16]
            title = next((str(data[x]) for x in TITLE if data.get(x)), f"{kind} {pk}")
            if display:
                label = next(
                    (
                        data[k]
                        for k in (
                            "capability",
                            "object_name",
                            "relative_path",
                            "trigger_type",
                            "kind",
                            "mode",
                            "candidate_id",
                        )
                        if data.get(k)
                    ),
                    None,
                )
                if label:
                    title = str(label)
                if kind == "event" and "sequence" in data:
                    title = f"{data.get('project_id', '')} · 项目变动 #{data['sequence']}"
                if kind == "workflow_run":
                    title = f"数据同步 · {data.get('records_seen', '未知')} 条"
                if kind == "evaluation" and data.get("passed") is not None:
                    data["status"] = "passed" if data["passed"] else "failed"
            if kind == "experience" and data.get("content"):
                title = str(data["content"])[:120]
            rows.append(
                {
                    "id": f"authority:{path.stem}:{table}:{pk}",
                    "entity_type": kind,
                    "title": title,
                    "source_ref": f"{path.name}:{table}:{pk}",
                    "status": data.get("status") or data.get("state") or "NOT_VERIFIED",
                    "occurred_at": data.get("occurred_at"),
                    "created_at": data.get("created_at"),
                    "updated_at": data.get("updated_at"),
                    "project_id": data.get("project_id") or data.get("domain_id"),
                    "provenance": {
                        "source_id": path.name,
                        "source_ref": f"{path.name}:{table}:{pk}",
                        "trust_class": "local_authoritative_repository_row_not_independently_validated",
                        "review_status": data.get("review_status") or "UNKNOWN",
                    },
                    "fields": data,
                }
            )
        return {
            "provider_status": "READY",
            "table": table,
            "rows": rows,
            "count": count,
            "truncated": count > limit,
        }


def load_projects_registry(root):
    f = root / "config" / "superagent_projects.json"
    if not f.is_file():
        return {"provider_status": "SOURCE_MISSING", "rows": [], "count": None}
    try:
        data = json.loads(f.read_text("utf-8-sig"))
        items = data.get("projects", []) if isinstance(data, dict) else data
    except Exception as ex:
        return {"provider_status": "READ_ERROR", "rows": [], "error": type(ex).__name__}
    rows = []
    for x in items:
        if not isinstance(x, dict) or not x.get("id"):
            continue
        rid = str(x["id"])
        rows.append(
            {
                "id": "authority:registry:project:" + rid,
                "entity_type": "project",
                "title": x.get("name") or rid,
                "project_id": rid,
                "source_ref": "registry:project:" + rid,
                "status": x.get("status") or "NOT_VERIFIED",
                "occurred_at": None,
                "created_at": None,
                "updated_at": None,
                "provenance": {
                    "source_id": "superagent_projects.json",
                    "review_status": "SOURCE_REGISTERED_NOT_INDEPENDENTLY_EVALUATED",
                },
                "fields": {
                    "id": rid,
                    "name": x.get("name"),
                    "role": x.get("role"),
                    "integration": x.get("integration"),
                },
            }
        )
    return {"provider_status": "READY", "rows": rows, "count": len(rows), "truncated": False}


def scan(root, limit=2500, *, kinds=None, display=False, workspace=None, domain_id=None):
    root = Path(root)
    data = get_data_dir(root=root) if display else root / "data"
    out = {
        "schema": "GrowthMentor.ReadOnlyCanonicalSnapshot.v1",
        "entities": {},
        "sources": {},
        "notes": [],
        "scan_scope": "allowlisted_local_growthmentor_sources_only",
        "source_mutation": False,
    }
    sources = {rel: list(specs) for rel, specs in TABLES.items()}
    if display:
        for rel, tables in LIVE_TABLES.items():
            sources.setdefault(rel, []).extend(
                (table, kind)
                for table, (kind, scope) in tables.items()
                if workspace is None or workspace in scope
            )
    for rel, specs in sources.items():
        path = data / Path(rel).name
        if display and rel == "data/superagent_engine.db":
            path = engine_path(root)
        for table, kind in specs:
            if kinds is not None and kind not in kinds:
                continue
            key = f"{rel}:{table}"
            if not path.is_file():
                r = {"provider_status": "SOURCE_MISSING", "rows": [], "count": None}
            else:
                try:
                    r = scan_sqlite(
                        path,
                        table,
                        kind,
                        limit,
                        display=display,
                        workspace=workspace,
                        domain_id=domain_id,
                    )
                except (sqlite3.Error, OSError, ValueError) as ex:
                    r = {"provider_status": "READ_ERROR", "rows": [], "error": type(ex).__name__}
            out["sources"][key] = {k: v for k, v in r.items() if k != "rows"}
            if r.get("provider_status") == "READY":
                part = out["entities"].setdefault(
                    kind, {"provider_status": "READY", "rows": [], "count": 0, "truncated": False}
                )
                part["rows"] += r["rows"]
                part["count"] += r.get("count", 0)
                part["truncated"] |= bool(r.get("truncated"))
    if display:
        include_entries(out, engine_path(root), workspace, kinds, limit, domain_id)
        if workspace == "knowledge_data" and (not kinds or "knowledge" in kinds):
            from app.ingestion.document_index import library_rows

            key = "superagent_engine.db:gm_joplin_files_v1"
            try:
                rows = library_rows(engine_path(root), limit=limit + 1)
                if rows:
                    _merge(out, key, "knowledge", rows[:limit], len(rows) > limit)
            except (OSError, sqlite3.Error, ValueError):
                out["sources"][key] = {"provider_status": "READ_ERROR"}
    if kinds is not None and "project" not in kinds:
        return out
    reg = load_projects_registry(root)
    out["sources"]["config/superagent_projects.json"] = {
        k: v for k, v in reg.items() if k != "rows"
    }
    if reg["provider_status"] == "READY":
        part = out["entities"].setdefault(
            "project", {"provider_status": "READY", "rows": [], "count": 0, "truncated": False}
        )
        # registry is authority for registered project IDs. Remove duplicate catalog ID copies.
        registered_ids = {r.get("project_id") for r in reg["rows"]}
        part["rows"] = [r for r in part["rows"] if r.get("project_id") not in registered_ids] + reg[
            "rows"
        ]
        part["count"] = len(part["rows"])
    out["notes"].append(
        "仅反映被检查的已知权威仓库；未覆盖所有27类实体。源不存在不代表业务记录为零。"
    )
    return out


def include_entries(out, path, workspace, kinds, limit, domain_id):
    """Expose only user records relevant to the page, once per source."""
    from app.memory.project_items import ITEMS

    available = {}
    if workspace in {None, "autonomous", "personal_control", "skills"}:
        available.update(agent="agent", agent_skill_grant="agent_skill_grant")
    if workspace in {None, "autonomous"}:
        available.update(
            workflow="workflow",
            workflow_run="workflow_run",
            recipe_version="workflow",
            recipe_job="workflow_run",
        )
    if workspace in {None, "skills", "rsi"}:
        available.update(evaluation="evaluation")
    if workspace in {None, "projects", "personal_control"}:
        available.update({k: k for k in ITEMS})
    if workspace in {None, "skills", "autonomous", "personal_control", "rsi"}:
        target = "skill" if not kinds or "skill" in kinds else "skill_version"
        available["builtin_skill"] = target
        if workspace in {None, "skills"}:
            available["skill"] = target
    if workspace in {None, "growth", "knowledge_data", "personal_control", "projects"}:
        available["experience"] = "experience" if not kinds or "experience" in kinds else "evidence"
    for source, kind in available.items():
        if kinds is not None and kind not in kinds:
            continue
        key = f"superagent_engine.db:gm_workspace_entries_v1/{source}"
        try:
            records = entries(
                path,
                [source],
                limit=limit + 1,
                project_id=domain_id if workspace == "projects" else None,
            )
        except (sqlite3.Error, OSError, ValueError):
            out["sources"][key] = {"provider_status": "READ_ERROR"}
            continue
        if not records:
            continue
        rows = []
        for record in records[:limit]:
            row = as_row(record)
            row["entity_type"] = kind
            f = row["fields"]
            if source in {"recipe_job", "recipe_version"}:
                # Inputs, results and examples are only visible in the job dialog.
                row["fields"] = {
                    k: f[k]
                    for k in ("title", "project_id", "status", "due", "finished_at")
                    if k in f
                }
            elif source == "experience":
                if workspace == "projects" and not f.get("project_id"):
                    continue
                if kind == "evidence" and not (f.get("action") and f.get("result")):
                    continue
                row.update(
                    date_label=f.get("occurred_at") or "日期未填",
                    lane="life",
                    actions=[f["action"]],
                    result=f["result"],
                )
            elif source in ITEMS:
                row.update(due_date=f["due_date"], owner=f["owner"], description=f["description"])
            elif source in {"skill", "builtin_skill"}:
                row.update(
                    skill_id=f["skill_id"], version=f["version"], release_state=f["release_state"]
                )
            rows.append(row)
        if not rows:
            continue
        truncated = len(records) > limit
        _merge(out, key, kind, rows, truncated)


def _merge(out, key, kind, rows, truncated):
    out["sources"][key] = {
        "provider_status": "READY",
        "count": len(rows),
        "truncated": truncated,
    }
    part = out["entities"].setdefault(
        kind, {"provider_status": "READY", "rows": [], "count": 0, "truncated": False}
    )
    part["rows"][:0] = rows
    part["count"] += len(rows)
    part["truncated"] |= truncated
