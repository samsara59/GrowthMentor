"""Idempotent P9 metadata migration; preserves all registered project paths and entries."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.superagent.registry import CONFIG, load_projects, update_project


def migrate_registry(config_path: str | Path = CONFIG) -> dict:
    projects = load_projects(config_path)
    target = next((item for item in projects if item["id"] == "scholar_rsi"), None)
    if target is None:
        return {"status": "unchanged", "reason": "optional_scholar_integration_not_registered",
                "project_count": len(projects)}
    updates = {}
    if target.get("project_type", "general") == "general":
        updates["project_type"] = "research"
    if target.get("integration") is None:
        updates["integration"] = "scholar_rsi_readonly"
    if not updates:
        return {"status": "unchanged", "project_id": "scholar_rsi",
                "project_count": len(projects)}
    updated = update_project("scholar_rsi", updates, config_path=config_path)
    return {"status": "migrated", "project_id": "scholar_rsi",
            "updated_fields": sorted(updates), "path": updated["path"],
            "project_count": len(load_projects(config_path))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(CONFIG))
    args = parser.parse_args(argv)
    result = migrate_registry(args.config)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
