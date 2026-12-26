"""Read-only metadata adapter for the registered ScholarRSI-Agent project.

This module intentionally does not import ScholarRSI runtime code, execute its
scripts, run migrations, read manuscript/review text, or write to the external
project. SQLite access is URI mode=ro plus connection-level query_only; only
schema metadata is inspected.
"""
from __future__ import annotations

from app.core.sqlite_utils import connect_sqlite_readonly
import json
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

METADATA_FILES = (
    "README.md",
    "pyproject.toml",
    "requirements.txt",
    "docs/ROADMAP_V1.md",
)
DATABASE_RELATIVE_PATH = Path("data/core/scholar_rsi.sqlite3")
MAX_TABLES = 256
MAX_COLUMNS_PER_TABLE = 128


def _git_revision(root: Path) -> str | None:
    if not (root / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _database_schema(root: Path) -> dict[str, Any]:
    path = root / DATABASE_RELATIVE_PATH
    if not path.is_file() or path.is_symlink():
        return {
            "status": "missing",
            "relative_path": DATABASE_RELATIVE_PATH.as_posix(),
            "database_created": False,
            "read_only": True,
            "tables": [],
        }

    try:
        connection = connect_sqlite_readonly(path, timeout=3, query_only=True, row_factory=None)
        try:
            query_only = int(connection.execute("PRAGMA query_only").fetchone()[0])
            user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            rows = connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name LIMIT ?",
                (MAX_TABLES + 1,),
            ).fetchall()
            names = [str(row[0]) for row in rows[:MAX_TABLES]]
            truncated = len(rows) > MAX_TABLES
            schemas = []
            for name in names:
                quoted = '"' + name.replace('"', '""') + '"'
                columns = connection.execute(f"PRAGMA table_info({quoted})").fetchall()
                schemas.append({
                    "table": name,
                    "columns": [{
                        "name": str(column[1]),
                        "type": str(column[2] or ""),
                        "not_null": bool(column[3]),
                        "primary_key_position": int(column[5]),
                    } for column in columns[:MAX_COLUMNS_PER_TABLE]],
                    "columns_truncated": len(columns) > MAX_COLUMNS_PER_TABLE,
                })
            return {
                "status": "available" if query_only == 1 else "read_only_unconfirmed",
                "relative_path": DATABASE_RELATIVE_PATH.as_posix(),
                "database_created": False,
                "read_only": query_only == 1,
                "user_version": user_version,
                "table_names": names,
                "tables": schemas,
                "table_count": len(names),
                "table_list_truncated": truncated,
                "record_contents_read": False,
            }
        finally:
            connection.close()
    except (OSError, sqlite3.Error, ValueError) as exc:
        return {
            "status": "error",
            "relative_path": DATABASE_RELATIVE_PATH.as_posix(),
            "database_created": False,
            "read_only": True,
            "tables": [],
            "error": type(exc).__name__,
        }


def inspect_scholar_project(root: str | Path) -> dict[str, Any]:
    """Inspect fixed project metadata without changing the ScholarRSI tree."""
    folder = Path(root).expanduser().resolve()
    if not folder.is_dir():
        return {
            "project_id": "scholar_rsi",
            "exists": False,
            "access_mode": "read_only",
            "root_available": False,
            "git_revision": None,
            "metadata_files": [],
            "database": {"status": "not_checked", "read_only": True},
            "external_writes": 0,
            "runtime_started": False,
            "source_content_read": False,
        }

    present = [name for name in METADATA_FILES if (folder / name).is_file()]
    return {
        "project_id": "scholar_rsi",
        "exists": True,
        "access_mode": "read_only",
        "root_available": True,
        "git_revision": _git_revision(folder),
        "metadata_files": present,
        "database": _database_schema(folder),
        "external_writes": 0,
        "runtime_started": False,
        "source_content_read": False,
        "research_text_read": False,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Read-only ScholarRSI project inspection")
    parser.add_argument("--root", required=True, help="ScholarRSI-Agent project root")
    parser.add_argument("--json", action="store_true", help="Emit compact JSON")
    args = parser.parse_args(argv)
    result = inspect_scholar_project(args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["exists"] and result["database"].get("status") == "available" and result["database"].get("read_only") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
