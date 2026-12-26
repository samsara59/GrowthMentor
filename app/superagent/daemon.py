"""Headless scheduler for GrowthMentor's existing Personal Superagent."""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from app.superagent.registry import ROOT, load_projects
from app.superagent.runtime import SuperagentRuntime
from app.superagent.project_semantics import ProjectSemanticEngine
from app.rsi.autonomous_engine import AutonomousRSIService, load_policy


class SingleInstanceLock:
    """OS lock: automatically released if the process crashes."""

    def __init__(self, path: Path):
        self.path, self.handle, self.locked = path, None, False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0, os.SEEK_END)
                if self.handle.tell() == 0:
                    self.handle.write(b"\0")
                    self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.locked = True
            return True
        except OSError:
            self.handle.close()
            self.handle = None
            return False

    def release(self) -> None:
        if self.handle is None:
            return
        try:
            if self.locked:
                self.handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()
            self.handle, self.locked = None, False


def make_logger(root: Path, level: str) -> logging.Logger:
    folder = root / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("growthmentor.headless")
    logger.setLevel(getattr(logging, level))
    logger.handlers.clear()
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )
    file_handler = RotatingFileHandler(
        folder / "superagent_runtime.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    for handler in (file_handler, logging.StreamHandler(sys.stdout)):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def check_environment() -> dict[str, Any]:
    """Read-only preflight: imports and config only; no DB-backed objects."""
    root = Path(ROOT).resolve()
    projects = load_projects()
    policy_file = root / "config" / "rsi_autonomy_policy.json"

    if policy_file.is_file():
        policy = load_policy(policy_file)
        policy_info = {
            "file_exists": True,
            "enabled": policy["enabled"],
            "interval_seconds": policy["interval_seconds"],
            "judge_model": policy["judge_model"],
        }
    else:
        policy_info = {
            "file_exists": False,
            "enabled": False,
            "reason": "策略文件不存在，后台不会用代码默认值自动启动 RSI",
        }

    return {
        "ok": True,
        "root": str(root),
        "python": sys.executable,
        "python_version": sys.version.split()[0],
        "project_count": len(projects),
        "project_ids": [p["id"] for p in projects],
        "rsi_policy": policy_info,
        "database_accessed": False,
        "database_modified": False,
    }


class HeadlessRuntime:

    def __init__(
        self,
        root: Path,
        interval: int,
        limit: int,
        observe_only: bool,
        no_rsi: bool,
        logger: logging.Logger,
    ):
        self.root = root.resolve()
        self.interval, self.limit = interval, limit
        self.observe_only, self.no_rsi = observe_only, no_rsi
        self.logger = logger
        self.stop_event = threading.Event()
        self.state_file = (
            self.root / "data" / "superagent_runtime_state.json"
        )
        self.state = self._load_state()
        self.runtime = self.semantics = self.rsi = None
        self.initialized = self.recovered = False

    def _load_state(self) -> dict[str, Any]:
        try:
            value = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
            return value if isinstance(value, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            self.logger.warning(
                "状态文件读取失败，使用空状态：%s", exc
            )
            return {}

    def _save_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.state_file.with_suffix(".tmp")
        temp.write_text(
            json.dumps(self.state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp, self.state_file)

    def initialize(self) -> None:
        if self.initialized:
            return

        if self.observe_only:
            self.semantics = ProjectSemanticEngine()
        else:
            self.runtime = SuperagentRuntime()
            self.semantics = ProjectSemanticEngine(
                self.runtime.autonomy.db_path
            )
            self.rsi = AutonomousRSIService(self.root)

        self.initialized = True
        self.logger.info(
            "后台总控已初始化；复用现有 Brain / Governance / RSI 模块"
        )

    def _attempt(self, name: str, action, result: dict) -> None:
        try:
            result[name] = action()
        except Exception as exc:
            result[name] = {
                "error": f"{type(exc).__name__}: {exc}"
            }
            result["ok"] = False
            self.logger.exception("%s 执行失败", name)

    def _scan_projects(self) -> dict[str, Any]:
        scan = self.semantics.scan_all_semantic()
        items = scan.get("scans", [])
        errors = [
            x for x in items if x.get("status") == "error"
        ]

        return {
            "total": len(items),
            "baseline": sum(
                x.get("status") == "baseline" for x in items
            ),
            "changed": sum(
                x.get("status") == "changed" for x in items
            ),
            "unchanged": sum(
                x.get("status") == "unchanged" for x in items
            ),
            "errors": errors,
            "dashboard": scan.get("dashboard", {}),
        }

    def _run_rsi_if_due(self) -> dict[str, Any]:

        if self.observe_only:
            return {
                "status": "skipped",
                "reason": "observe_only",
            }

        if self.no_rsi:
            return {
                "status": "skipped",
                "reason": "disabled_by_command_line",
            }

        policy_file = (
            self.root / "config" / "rsi_autonomy_policy.json"
        )

        if not policy_file.is_file():
            return {
                "status": "skipped",
                "reason": "explicit_policy_file_missing",
            }

        policy = load_policy(policy_file)

        if not policy.get("enabled"):
            return {
                "status": "disabled",
                "reason": "policy_enabled_false",
            }

        interval = int(policy["interval_seconds"])
        now = time.time()
        last = float(
            self.state.get("last_rsi_attempt_at", 0)
        )

        remaining = interval - (now - last)

        if remaining > 0:
            return {
                "status": "waiting",
                "next_run_in_seconds": int(remaining),
            }

        self.state["last_rsi_attempt_at"] = now
        result = self.rsi.run_cycle()
        self.state["last_rsi_run_at"] = time.time()

        return result

    def run_iteration(self) -> dict[str, Any]:

        self.initialize()

        result: dict[str, Any] = {
            "ok": True,
            "timestamp_utc": datetime.now(
                timezone.utc
            ).isoformat(),
        }

        if not self.observe_only and not self.recovered:
            self._attempt(
                "recovery",
                self.runtime.autonomy.recover_interrupted,
                result,
            )
            self.recovered = (
                "error" not in result.get("recovery", {})
            )

        self._attempt(
            "project_scan",
            self._scan_projects,
            result,
        )

        if result.get("project_scan", {}).get("errors"):
            result["ok"] = False

        if self.observe_only:
            result["authorized_dispatch"] = {
                "status": "skipped",
                "reason": "observe_only",
            }
        else:
            self._attempt(
                "authorized_dispatch",
                lambda: self.runtime.process_authorized(
                    self.limit
                ),
                result,
            )

        self._attempt(
            "rsi",
            self._run_rsi_if_due,
            result,
        )

        self.state["last_heartbeat_at"] = time.time()
        self.state["last_result"] = {
            "ok": result["ok"],
            "timestamp_utc": result["timestamp_utc"],
        }

        try:
            self._save_state()
        except Exception:
            result["ok"] = False
            self.logger.exception("运行状态保存失败")

        self.logger.info(
            "本轮结果：%s",
            json.dumps(
                result,
                ensure_ascii=False,
                default=str,
            ),
        )

        return result

    def run_forever(self) -> None:

        self.logger.info(
            "后台总控启动：interval=%ss observe_only=%s no_rsi=%s",
            self.interval,
            self.observe_only,
            self.no_rsi,
        )

        self.initialize()

        while not self.stop_event.is_set():
            started = time.monotonic()
            self.run_iteration()

            self.stop_event.wait(
                max(
                    1,
                    self.interval - (time.monotonic() - started),
                )
            )

        self.logger.info("后台总控已安全停止")

    def stop(self, *_args) -> None:
        self.stop_event.set()


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="GrowthMentor Headless Runtime"
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查配置和导入，不访问数据库",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="运行一轮后退出",
    )
    parser.add_argument(
        "--observe-only",
        action="store_true",
        help="只扫描项目，不恢复或执行工单，不运行 RSI",
    )
    parser.add_argument(
        "--no-rsi",
        action="store_true",
        help="本进程不运行 RSI",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=120,
    )
    parser.add_argument(
        "--process-limit",
        type=int,
        default=10,
    )
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
    )

    args = parser.parse_args(argv)

    if not 30 <= args.interval_seconds <= 86400:
        parser.error(
            "--interval-seconds 必须为 30 到 86400"
        )

    if not 1 <= args.process_limit <= 30:
        parser.error(
            "--process-limit 必须为 1 到 30"
        )

    if args.check:
        try:
            print(
                json.dumps(
                    check_environment(),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1

    root = Path(ROOT).resolve()
    logger = make_logger(root, args.log_level)

    lock = SingleInstanceLock(
        root / "data" / "superagent_runtime.lock"
    )

    try:
        if not lock.acquire():
            logger.error(
                "检测到另一个后台总控实例，拒绝重复启动"
            )
            return 2

        daemon = HeadlessRuntime(
            root,
            args.interval_seconds,
            args.process_limit,
            args.observe_only,
            args.no_rsi,
            logger,
        )

        if args.once:
            result = daemon.run_iteration()
            return 0 if result.get("ok") else 1

        signal.signal(signal.SIGINT, daemon.stop)
        signal.signal(signal.SIGTERM, daemon.stop)

        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, daemon.stop)

        daemon.run_forever()
        return 0

    except Exception:
        logger.exception("后台总控异常退出")
        return 1

    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())