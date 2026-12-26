"""P1.3C: run the original experience/verification graph with safe SQLite commits.

The actual model and LangGraph are imported only when an analysis is requested.
No user-provided database path or arbitrary slash command is accepted by the CLI.
"""
from __future__ import annotations
from app.core.sqlite_utils import temporary_snapshot
from app.core.paths import get_data_dir

import hashlib
import json
import re
import sqlite3
from contextlib import closing
import sys
from app.core.value_codec import as_json
from pathlib import Path

from app.desktop.data import ROOT

DB = get_data_dir(root=ROOT) / "user_memory.db"
MARKER = "__GM_EXPERIENCE_RESULT__"
SID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
COMMAND_PATTERN = re.compile(
    r"/(?:start|compare|history|status|verification|retryverify|cancelverify)\Z"
    r"|/(?:verify|reanalyze) [1-9][0-9]*\Z"
)


def read_raw(conn, sid):
    try:
        row = conn.execute(
            "SELECT snapshot_json FROM agent_sessions WHERE session_id=?", (sid,)
        ).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            return None
        raise
    return row[0] if row else None


def revision(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest() if raw is not None else "absent"


def safe_message(text, stage):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 6000:
        raise ValueError("消息必须为1到6000个字符")
    text = text.strip()
    if text.startswith("/"):
        if not COMMAND_PATTERN.fullmatch(text):
            raise ValueError("当前仅开放经历、比较、验证和查询命令；删除与编辑须等待治理内核授权")
    elif stage not in (
        "awaiting_situation", "awaiting_action", "awaiting_outcome", "awaiting_verification"
    ):
        raise ValueError("当前没有待回答的访谈或验证；请先点击『开始经历访谈』")
    return text


def original_graph(db_path):
    from app.agent.graph_workflow import build_workflow
    from app.memory.store import MemoryStore
    from scripts.chat_agent import build_agent
    return build_workflow(agent=build_agent(), memory=MemoryStore(db_path))


def original_state(db_path, sid):
    from app.memory.store import MemoryStore
    return MemoryStore(db_path).load_session(sid)


def view(state):
    verification = getattr(state, "verification", None)
    report = getattr(state, "cross_report", None)
    return {
        "stage": state.stage,
        "draft": as_json(state.draft),
        "experiences": as_json(state.experiences),
        "assessments": as_json(state.assessments),
        "report": as_json(report),
        "verification": as_json(verification),
    }


def commit_if_unchanged(db_path, sid, before, after):
    """Compare-and-swap under one SQLite write transaction; prevents stale writes."""
    if before == after:
        return "unchanged"
    if after is None:
        raise RuntimeError("暂不支持删除旧会话（必须经过授权）")
    with closing(sqlite3.connect(db_path, timeout=20)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        current = read_raw(conn, sid)
        if current != before:
            raise RuntimeError("会话在执行期间被其他窗口修改；本轮结果未覆盖原数据库，请重新载入")
        conn.execute(
            "INSERT INTO agent_sessions (session_id,snapshot_json) VALUES (?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET "
            "snapshot_json=excluded.snapshot_json, updated_at=CURRENT_TIMESTAMP",
            (sid, after),
        )
    return "committed"


def handle(request, *, db_path=DB, graph_builder=None, state_loader=None):
    if not isinstance(request, dict):
        raise ValueError("请求必须为 JSON 对象")
    sid = request.get("session_id")
    if not isinstance(sid, str) or not SID_PATTERN.fullmatch(sid):
        raise ValueError("会话 ID 只允许字母、数字、_、-，最长64字符")
    operation = request.get("action")
    if operation not in ("load", "run"):
        raise ValueError("未知操作；仅允许 load/run")
    if not Path(db_path).is_file():
        raise FileNotFoundError("GrowthMentor 原始记忆数据库不存在")
    loader = state_loader or original_state
    builder = graph_builder or original_graph

    # A consistent, temporary copy. The model never writes to the live DB.
    with temporary_snapshot(db_path, prefix="gm_experience_") as staged:
        with closing(sqlite3.connect(staged)) as conn, conn:
            baseline = read_raw(conn, sid)
        state = loader(staged, sid)
        token = revision(baseline)
        if operation == "load":
            return {"status": "loaded", "token": token, "session": view(state),
                    "reply": None, "path": [], "save": "read_only"}

        if request.get("expected_token") != token:
            raise RuntimeError("会话状态已变化；请重新载入后执行，禁止覆盖旧结果")
        message = safe_message(request.get("message"), state.stage)
        graph = builder(staged)
        result = graph.invoke({"message": message, "session_id": sid})
        if result.get("skip_save"):
            raise RuntimeError("该动作会删除会话；本阶段不允许")
        if "reply" not in result or "path" not in result:
            raise RuntimeError("旧 LangGraph 未返回完整回复和轨迹")
        with closing(sqlite3.connect(staged)) as conn, conn:
            changed = read_raw(conn, sid)
        # Validate the staged output through the original MemoryStore before committing.
        updated = loader(staged, sid)
        rendered = view(updated)
        save = commit_if_unchanged(db_path, sid, baseline, changed)
        reply = result["reply"]
        return {
            "status": "completed", "save": save, "token": revision(changed),
            "session": rendered,
            "reply": {
                "message": reply.message, "mode": reply.mode,
                "status": getattr(reply, "status", None),
                "citations": as_json(getattr(reply, "citations", [])),
            },
            "path": list(result["path"]),
        }


def main():
    try:
        req = json.load(sys.stdin)
        result = handle(req)
        print(MARKER + json.dumps({"ok": True, "data": result}, ensure_ascii=False))
    except Exception as exc:
        print(MARKER + json.dumps({
            "ok": False, "error": f"{type(exc).__name__}: {exc}"
        }, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
