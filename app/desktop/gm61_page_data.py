# -*- coding: utf-8 -*-
"""Read-only, canonical-status-aware provider for the 61 GrowthMentor pages.

Usage from existing PySide6 view classes:
  from app.desktop.gm61_page_data import load_page, load_entity, list_pages
  page = load_page(ROOT, 'growth.life_timeline')
  sections = page['sections']   # sections['event']['rows'] etc.
  authority = page['live_authority']  # real local repo records where available
The shipped page model is a *historical source-backed preview*, not a replacement
for canonical data. No setter, SQLite write, model execution, or auto-approval.
"""

from __future__ import annotations
import copy
import json
from pathlib import Path

from app.core.record_origin import example_source
from app.desktop.workspace_sources import scan, WORKSPACE_DOMAINS

DATA_DIR = Path("data") / "gm61"


def _read(p: Path):
    with p.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def list_pages(root):
    idx = _read(Path(root) / DATA_DIR / "page_index.json")
    if idx.get("page_count") != 61:
        raise ValueError("GM61_PAGE_COUNT_INVALID")
    return copy.deepcopy(idx["pages"])


def load_entity(root, entity_type):
    idx = _read(Path(root) / DATA_DIR / "page_index.json")
    if entity_type not in idx["entity_types"]:
        raise KeyError("UNKNOWN_GM61_ENTITY: " + str(entity_type))
    return copy.deepcopy(_read(Path(root) / DATA_DIR / "entities" / f"{entity_type}.json"))


def visible_record(row, kind, workspace, domain_id=None):
    fields = row.get("fields") or {}
    if workspace == "projects" and domain_id is not None and kind not in {"feedback", "reflection"}:
        if (row.get("project_id") or fields.get("project_id")) != domain_id:
            return False
    if kind in {"feedback", "reflection"}:
        domain = fields.get("domain_type") or row.get("domain_type")
        target = fields.get("domain_id") or row.get("domain_id") or row.get("project_id")
        if not domain and row.get("project_id"):
            domain = "project"
        expected = WORKSPACE_DOMAINS.get(workspace)
        if expected and domain != expected:
            return False
        if domain_id is not None and target != domain_id:
            return False
    if kind in {"experience", "strength", "evidence", "event", "feedback", "reflection"}:
        if example_source(
            row.get("trust_class"),
            fields.get("trust_class"),
            fields.get("session_id"),
            row.get("session_id"),
            row.get("source_ref"),
        ):
            return False
    return True


def load_page(root, page_id, *, domain_id=None):
    """Read current records on demand. A stale export cannot resurrect deleted rows."""
    folder = Path(root) / DATA_DIR
    if page_id not in {item["page_id"] for item in list_pages(root)}:
        raise KeyError("UNKNOWN_GM61_PAGE: " + str(page_id))
    page = _read(folder / "pages" / f"{page_id}.json")
    workspace = page["workspace"]
    current = scan(
        root, kinds=set(page["sections"]), display=True, workspace=workspace, domain_id=domain_id
    )
    page["source_status"] = current["sources"]
    page["live_authority"] = {}
    for dep in page["dependencies"]:
        kind = dep["entity_type"]
        section = page["sections"][kind]
        history = [r for r in section["rows"] if visible_record(r, kind, workspace, domain_id)]
        if history != section["rows"]:
            section.update(
                rows=history, count=len(history), source_refs=[r["source_ref"] for r in history]
            )
        data = current["entities"].get(kind, {})
        rows = [r for r in data.get("rows", []) if visible_record(r, kind, workspace, domain_id)]
        status = data.get("provider_status", "NOT_CONNECTED")
        page["live_authority"][kind] = dict(
            provider_status=status,
            count=len(rows),
            rows=rows,
            truncated=bool(data.get("truncated")),
        )
        dep["canonical_provider_status"] = status
    ready = page["dependencies"] and all(
        dep["canonical_provider_status"] == "READY" for dep in page["dependencies"]
    )
    page["provider_status"] = "READY" if ready else "NOT_CONNECTED"
    return page


def coverage(root):
    pages = list_pages(root)
    return {
        "pages": len(pages),
        "historical_snapshot_pages": sum(p["snapshot_status"] == "READY" for p in pages),
        "missing_snapshot_pages": [p["page_id"] for p in pages if p["snapshot_status"] != "READY"],
        "canonical_sources_need_local_verification": True,
    }
