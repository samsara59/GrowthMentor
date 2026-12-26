"""Explicit command-line worker. Never launches at app startup or reads draft credentials."""

import argparse
from pathlib import Path
import sqlite3
import time

from app.core.paths import get_project_root
from app.desktop.workspace_sources import engine_path, load_projects_registry
from app.memory import skill_jobs
from app.memory.workspace_records import entries
from app.signoff_mode import require_write_allowed


def tick(root, project, *, monitor=False):
    require_write_allowed("本机任务调度")
    registry = load_projects_registry(Path(root))
    if not any(r["project_id"] == project for r in registry["rows"]):
        raise PermissionError("项目未注册或注册表不可读，调度已停止。")
    path = engine_path(root)
    if monitor:
        for row in entries(path, [skill_jobs.FLOW], project_id=project):
            if row["fields"]["status"] == "已启用":
                skill_jobs.monitor(path, row)
    return skill_jobs.run_due(path, project)


def main():
    parser = argparse.ArgumentParser(description="仅执行指定已注册项目中已审批的本机 JSON 任务")
    parser.add_argument("--project", required=True)
    parser.add_argument(
        "--watch",
        action="store_true",
        help="每五秒处理一项到期任务，每分钟复测已启用版本，按 Ctrl+C 退出",
    )
    args = parser.parse_args()
    root = get_project_root()
    next_check = 0
    try:
        while True:
            check = args.watch and time.monotonic() >= next_check
            try:
                job = tick(root, args.project, monitor=check)
                if check:
                    next_check = time.monotonic() + 60
                if job:
                    print("已处理任务", job[-8:], flush=True)
            except sqlite3.OperationalError as exc:
                if not args.watch or getattr(exc, "sqlite_errorcode", None) not in (
                    sqlite3.SQLITE_BUSY,
                    sqlite3.SQLITE_LOCKED,
                ):
                    raise
            if not args.watch:
                return
            time.sleep(5)
    except KeyboardInterrupt:
        return
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
