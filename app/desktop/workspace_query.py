"""Local lookup for the header and the current-page inspector. No model or index writes."""

from __future__ import annotations

from dataclasses import dataclass
import json

from app.core.paths import get_data_dir
from app.desktop.gm61_page_data import list_pages, load_entity, visible_record
from app.desktop.workspace_sources import scan

# Only eligible fields are searchable. Do not include traces, credentials or model payloads.
_TEXT = (
    "title",
    "name",
    "description",
    "goal_text",
    "summary",
    "owner",
    "due_date",
    "reference",
    "evidence_ref",
    "item_title",
    "action",
    "strength",
    "context",
    "trial",
    "evidence",
    "actions",
    "result",
    "error_description",
    "actual_result",
    "expected_result",
    "observation",
    "what_worked",
    "what_failed",
    "lessons_candidate",
    "next_actions",
    "content",
    "project_id",
    "domain_id",
    "date_label",
    "occurred_at",
    "source_ref",
)
_FEEDBACK_PAGES = {
    "personal": "growth.personal_errors",
    "project": "projects.project_errors",
    "skill": "skills.skill_errors",
}


@dataclass(frozen=True)
class Hit:
    title: str
    route: str
    source: str
    detail: str


def _hit(row, route, layer):
    fields = {**row, **(row.get("fields") or {})}
    parts = [str(fields[k]) for k in _TEXT if fields.get(k)]
    source = row.get("source_ref", "")
    return Hit(str(row.get("title") or source), route, layer, "\n".join(dict.fromkeys(parts)))


def _route(row, kind, default):
    fields = row.get("fields") or {}
    if kind in {"feedback", "reflection"}:
        domain = fields.get("domain_type") or ("project" if row.get("project_id") else "")
        target = _FEEDBACK_PAGES.get(domain, "rsi.cross_domain_feedback")
        return target.replace("_errors", "_reflections") if kind == "reflection" else target
    from app.memory.project_items import ITEMS

    if kind in ITEMS and "due_date" in fields:
        return ITEMS[kind][1]
    if kind == "skill" and fields.get("skill_id"):
        return "skills.skill_registry"
    if kind == "event" and row.get("project_id"):
        return "projects.project_timeline"
    if kind == "experience" and row.get("status") == "SELF_REPORTED":
        return "growth.life_timeline"
    if kind == "workflow_run" and fields.get("sync_id"):
        return "knowledge_data.ingestion_workbench"
    return default


def issues(sources):
    labels = {
        "READ_ERROR": "读取失败",
        "SCHEMA_MISMATCH": "字段不匹配",
        "SOURCE_MISSING": "来源缺失",
        "SCHEMA_MISSING": "表未建立",
    }
    for key, meta in sources.items():
        state = meta["provider_status"]
        if state in labels or meta.get("truncated"):
            yield f"{key} · {labels.get(state, '仅显示部分记录')}"


def page_hits(view):
    return [
        _hit(row, view.page_id, f"{row['_origin']} · {row.get('status', '未知')}")
        for row in view.rows
    ]


def search(root, query, limit=100):
    """Include matching routes, current rows, historical candidates and cleaned book text."""
    needle = query.strip().casefold()
    if not needle:
        return [], []
    hits = []
    routes = {
        "experience": "growth.work_experience",
        "evidence": "knowledge_data.evidence_center",
        "event": "growth.life_timeline",
        "goal": "growth.profile",
        "work_item": "autonomous.task_center",
        "evaluation": "rsi.independent_eval",
        "strength": "growth.strengths",
        "source": "knowledge_data.library",
        "project": "projects.project_overview",
        "rsi_cycle": "rsi.rsi_overview",
        "knowledge": "knowledge_data.library",
        "deliverable": "projects.project_deliverables",
    }
    for page in list_pages(root):
        pid = page["page_id"]
        if needle in page["title"].casefold() or needle == pid.casefold():
            hits.append(Hit(page["title"], pid, "页面", pid))
        if pid != "personal_control.overview":
            for kind in page["record_counts"]:
                routes.setdefault(kind, pid)
    current = scan(root, kinds=set(routes), display=True)
    notes = list(issues(current["sources"]))
    for layer in ("本机记录", "历史候选 · 未核验"):
        for kind, route in routes.items():
            if layer == "本机记录":
                rows = current["entities"].get(kind, {}).get("rows", [])
            else:
                rows = load_entity(root, kind)["rows"]
            for row in rows:
                if not visible_record(row, kind, None):
                    continue
                hit = _hit(row, _route(row, kind, route), layer)
                if needle in hit.detail.casefold():
                    hits.append(hit)
    from app.ingestion.document_index import library_rows
    from app.desktop.workspace_sources import engine_path
    import sqlite3

    try:
        for row in library_rows(engine_path(root), needle=needle, limit=limit + 1):
            hits.append(
                _hit(
                    row,
                    "knowledge_data.library",
                    "Joplin 笔记" if row["status"] == "IMPORTED" else row["status"],
                )
            )
    except (sqlite3.Error, OSError, ValueError):
        notes.append("本机笔记读取失败")
    path = get_data_dir(root=root) / "books_clean.json"
    if path.is_file():
        try:
            items = json.loads(path.read_text("utf-8-sig"))
            if not isinstance(items, list):
                raise ValueError()
            for item in items:
                if not isinstance(item, dict):
                    continue
                title = f"{item.get('source', '')} · {item.get('location', '')}"
                text = str(item.get("text", ""))
                if needle in text.casefold() or needle in title.casefold():
                    hits.append(Hit(title, "knowledge_data.library", "书籍原文", text))
                    if len(hits) > limit:
                        break
        except (OSError, ValueError):
            notes.append("书籍正文读取失败")
    if len(hits) > limit:
        notes.append(f"仅展示前 {limit} 条，请缩小关键词范围")
    return hits[:limit], notes


def notifications(root):
    state = scan(root, kinds={"attention", "feedback"}, display=True)
    result = []
    for kind, part in state["entities"].items():
        for row in part["rows"]:
            if not visible_record(row, kind, None) or str(row["status"]).lower() not in {
                "open",
                "reopened",
                "pending",
            }:
                continue
            route = (
                "rsi.rsi_overview"
                if row["fields"].get("attention_id")
                else "autonomous.quality_recovery"
            )
            result.append(_hit(row, _route(row, kind, route), "待处理"))
    warnings = [
        k
        for k, v in state["sources"].items()
        if v["provider_status"] != "READY" or v.get("truncated")
    ]
    from app.desktop.workspace_sources import engine_path
    from app.memory.workspace_records import entries, as_row
    from app.memory.project_items import ITEMS, overdue
    import sqlite3

    try:
        for item in entries(engine_path(root), ITEMS):
            if overdue(item):
                hit = _hit(as_row(item), ITEMS[item["kind"]][1], "逾期")
                result.append(Hit("逾期 · " + hit.title, hit.route, hit.source, hit.detail))
    except (OSError, ValueError, sqlite3.Error):
        warnings.append("项目事项")
    return result, warnings
