"""Read-only sources for the desktop workspace."""
import json
import re
import subprocess
import sys
from pathlib import Path
from app.superagent.registry import ROOT, snapshot
from app.core.paths import get_artifacts_dir, get_data_dir


def runtime_python():
    folder = get_artifacts_dir(root=ROOT)
    for path in sorted(folder.glob("superagent_baseline_*.json"), reverse=True):
        try:
            executable = json.loads(path.read_text(encoding="utf-8-sig"))["hardware"]["python"]
            if Path(executable).is_file():
                return executable
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sys.executable


SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def load_cognition(session_id):
    if not SESSION_ID.fullmatch(session_id or ""):
        raise ValueError("会话ID只允许字母、数字、下划线和连字符（最多80字符）")
    return read_session_snapshot(session_id, growth=False)


def read_session_snapshot(session_id: str, *, growth: bool) -> dict:
    """Run the selected read model outside the GUI process, with no inference."""
    db = get_data_dir(root=ROOT) / "user_memory.db"
    if not db.is_file():
        raise FileNotFoundError(f"找不到原有数据库：{db}" if growth else f"找不到原始数据库：{db}")
    view = "growth" if growth else "cognition"
    try:
        result = subprocess.run(
            [runtime_python(), "-m", "app.desktop.session_reader", view, session_id],
            cwd=str(ROOT), text=True, capture_output=True, encoding="utf-8",
            errors="replace", timeout=30 if growth else 20, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        message = "成长状态读取失败" if growth else "读取会话失败"
        raise RuntimeError(f"{message}：{exc}") from exc
    if result.returncode:
        fallback = "读取成长状态失败" if growth else "会话读取失败"
        limit = 1200 if growth else 900
        raise RuntimeError((result.stderr or fallback)[-limit:])
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        message = "成长状态读取未返回合法 JSON" if growth else "会话读取没有返回有效的结构化数据"
        raise RuntimeError(message) from exc
