"""P1.3D: adapt the existing PracticeStore to the desktop. No new practice tables.

Read operations run against a SQLite backup; mutations call the original PracticeStore
methods, which implement the authoritative status/validation rules. Commands are narrow.
"""
from __future__ import annotations
from app.core.sqlite_utils import temporary_snapshot
from app.core.paths import get_data_dir

import hashlib
import json
import re
import sys
from contextlib import contextmanager
from pathlib import Path

from app.desktop.data import ROOT

DB = get_data_dir(root=ROOT) / "user_memory.db"
MARKER = "__GM_PRACTICE_RESULT__"
SID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
PRACTICE_ACTIONS = {"load", "generate", "confirm", "cancel", "log", "complete"}
FEEDBACK_ACTIONS = {
    "feedback_status", "feedback_preview", "feedback_register",
    "feedback_evaluate", "feedback_close",
}
ACTIONS = PRACTICE_ACTIONS | FEEDBACK_ACTIONS


def _plan_id(value):
    if type(value) is not int or value <= 0:
        raise ValueError("plan_id 必须是正整数")
    return value


def _session_id(value):
    if not isinstance(value, str) or not SID_RE.fullmatch(value):
        raise ValueError("会话 ID 只能包含字母、数字、下划线或短横线（1-64位）")
    return value


@contextmanager
def _snapshot(db_path):
    if not Path(db_path).is_file():
        raise FileNotFoundError("现有 GrowthMentor 数据库不存在")
    with temporary_snapshot(db_path, prefix="gm_practice_") as target_path:
        yield target_path


def _read(store, sid):
    plans = store.list_plans(sid, limit=50)
    return [{**p, "logs": store.list_logs(sid, p["plan_id"])} for p in plans]


def _token(plans):
    return hashlib.sha256(json.dumps(plans, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _view(store, sid):
    plans = _read(store, sid)
    return {"plans": plans, "token": _token(plans)}


def _preview(db_path, sid, *, store_factory=None):
    with _snapshot(db_path) as path:
        if store_factory is None:
            from app.memory.practice_store import PracticeStore
            store = PracticeStore(path)
        else:
            store = store_factory(path)
        return _view(store, sid)


def _build_protocol(sid, a, b, db_path, *, designer=None, state=None):
    a, b = a.strip(), b.strip()
    if not 2 <= len(a) <= 120 or not 2 <= len(b) <= 120 or a == b:
        raise ValueError("方向 A 和 B 必须不同，长度均为 2-120 字符")
    if state is None:
        from app.memory.growth_store import GrowthMemoryStore
        # Avoid making a write-capable GrowthMemoryStore against the live database.
        with _snapshot(db_path) as temp:
            state, _ = GrowthMemoryStore(temp).load_session(sid)
    if state is None:
        raise ValueError("成长导师会话不存在：请先在『成长导师 · 对话』创建或载入同一会话")
    if designer is None:
        from app.desktop.mentor_worker import _build_mentor
        mentor = _build_mentor()
        designer = mentor.experiment_designer
    if designer is None:
        raise RuntimeError("当前模型适配器不支持结构化 A/B 实践生成；请使用支持的本地模型")
    plan = designer.build(
        goal=state.task.goal,
        history=[x.model_dump(mode="json") for x in state.history],
        draft="请围绕我指定的方向 A/B 设计可比较的实践；这是待确认方案，不能视为已完成",
        options=[a, b],
    )
    if plan.option_a.strip() != a or plan.option_b.strip() != b:
        raise ValueError("模型输出改变了用户的 A/B 方向，拒绝登记")
    return plan.model_dump(mode="json")


def _feedback_action(request, *, db_path=DB, practice=None, memory=None):
    """Run P15 against the existing PracticeStore/GrowthMemoryStore.

    Read operations use a SQLite backup. The only writes are the two explicit,
    user-confirmed notes written through the original GrowthMemoryStore.
    """
    from app.agent.practice_feedback_loop import (
        status as feedback_status,
        preview as feedback_preview,
        register as feedback_register,
        evaluate as feedback_evaluate,
        close as feedback_close,
    )

    action = request.get("action")
    sid = _session_id(request.get("session_id"))

    def execute(practice_store, memory_store, live_memory=None):
        if action == "feedback_status":
            return feedback_status(sid, practice_store, memory_store)
        if action == "feedback_preview":
            source_id = _plan_id(request.get("source_id"))
            metric = request.get("metric", "engagement")
            return feedback_preview(sid, source_id, practice_store, metric)
        if action == "feedback_evaluate":
            decision_id = _plan_id(request.get("decision_note_id"))
            return feedback_evaluate(sid, decision_id, practice_store, memory_store)
        if action == "feedback_register":
            if request.get("confirmed") is not True:
                raise PermissionError("登记事前决策必须经过 GUI 明确确认")
            expected = request.get("expected_source_fingerprint")
            if not isinstance(expected, str) or not expected:
                raise ValueError("必须先预览基线实践，再提交来源指纹")
            target_memory = live_memory or memory_store
            return feedback_register(
                sid,
                _plan_id(request.get("source_id")),
                _plan_id(request.get("followup_id")),
                request.get("metric", "engagement"),
                request.get("prediction"),
                request.get("reason"),
                practice_store,
                target_memory,
                confirmed=True,
                expected_source_fingerprint=expected,
            )
        if action == "feedback_close":
            if request.get("confirmed") is not True:
                raise PermissionError("确认实践结果必须经过 GUI 明确确认")
            expected_source = request.get("expected_source_fingerprint")
            expected_followup = request.get("expected_followup_fingerprint")
            if not isinstance(expected_source, str) or not expected_source:
                raise ValueError("必须先评估结果，再提交基线来源指纹")
            if not isinstance(expected_followup, str) or not expected_followup:
                raise ValueError("必须先评估结果，再提交后续来源指纹")
            target_memory = live_memory or memory_store
            return feedback_close(
                sid,
                _plan_id(request.get("decision_note_id")),
                request.get("reflection"),
                practice_store,
                target_memory,
                confirmed=True,
                expected_source_fingerprint=expected_source,
                expected_followup_fingerprint=expected_followup,
            )
        raise ValueError("不允许的 P15 操作")

    # Dependency-injected stores keep tests independent from the user's files.
    if practice is not None and memory is not None:
        return execute(practice, memory)

    if practice is not None or memory is not None:
        raise ValueError("P15 测试注入必须同时提供 PracticeStore 与 GrowthMemoryStore")

    with _snapshot(db_path) as snapshot:
        from app.memory.practice_store import PracticeStore
        from app.memory.growth_store import GrowthMemoryStore

        snapshot_practice = PracticeStore(snapshot)
        snapshot_memory = GrowthMemoryStore(snapshot)

        if action in {"feedback_status", "feedback_preview", "feedback_evaluate"}:
            return execute(snapshot_practice, snapshot_memory)

        # Explicit writes only: first verify the real mentor session, then write
        # a compact, user-confirmed note through the original memory service.
        live_memory = GrowthMemoryStore(db_path)
        state, _ = live_memory.load_session(sid)
        if state is None:
            raise ValueError("真实导师会话不存在；拒绝写入孤立的实践决策或结果")
        return execute(snapshot_practice, snapshot_memory, live_memory)


def handle(request, *, db_path=DB, store=None, designer=None, growth_state=None, memory=None):
    """Explicit user actions only; tests can inject a temporary store and fake designer."""
    if not isinstance(request, dict):
        raise ValueError("请求必须为 JSON 对象")
    action = request.get("action")
    if action not in ACTIONS:
        raise ValueError("不允许的实践操作")
    sid = _session_id(request.get("session_id"))

    if action in FEEDBACK_ACTIONS:
        feedback = _feedback_action(
            request, db_path=db_path, practice=store, memory=memory
        )
        return {"status": "completed", "session_id": sid, "feedback": feedback}

    # In production all views are read from a consistent copy of the original DB.
    if store is None:
        view = _preview(db_path, sid)
        from app.memory.practice_store import PracticeStore
        live = PracticeStore(db_path) if action != "load" else None
    else:
        # Test injection, no file system / model / live database required.
        live = store
        view = _view(store, sid)

    if action == "load":
        return {"status": "loaded", "session_id": sid, **view}

    expected = request.get("expected_token")
    if not isinstance(expected, str) or expected != view["token"]:
        raise RuntimeError("实践数据已更新；请先刷新实践列表，禁止基于旧状态执行")

    if action == "generate":
        if any(p["status"] in {"proposed", "active"} for p in view["plans"]):
            raise ValueError("已有待确认或正在执行的实践，请先完成或取消")
        a, b = request.get("option_a"), request.get("option_b")
        if not isinstance(a, str) or not isinstance(b, str):
            raise ValueError("必须输入方向 A 和 B")
        protocol = _build_protocol(sid, a, b, db_path, designer=designer, state=growth_state)
        plan_id = live.create_proposal(sid, protocol)
        status = f"方案 #{plan_id} 已保存为 proposed（待确认），尚未授权执行"
    elif action == "confirm":
        pid = _plan_id(request.get("plan_id"))
        live.confirm(sid, pid)
        status = f"方案 #{pid} 已由用户确认，状态 active"
    elif action == "cancel":
        pid = _plan_id(request.get("plan_id"))
        live.cancel(sid, pid)
        status = f"方案 #{pid} 已取消"
    elif action == "complete":
        pid = _plan_id(request.get("plan_id"))
        live.complete(sid, pid)
        status = f"方案 #{pid} 已完成（满足原 A/B 日志数量要求）"
    else:
        pid = _plan_id(request.get("plan_id"))
        arm = request.get("arm")
        reflection = request.get("reflection")
        if arm not in ("A", "B"):
            raise ValueError("活动只能选择 A 或 B")
        if not isinstance(reflection, str) or not reflection.strip():
            raise ValueError("请填写真实实践反馈")
        nums = tuple(request.get(k) for k in ("minutes", "willingness", "engagement"))
        if any(type(n) is not int for n in nums):
            raise ValueError("时长与体验评分必须为整数")
        log_id = live.add_log(sid, pid, arm, *nums, reflection)
        status = f"用户自述日志 #{log_id} 已保存；尚未独立核验"

    # Read only *after* the original store accepted the transition.
    updated = _preview(db_path, sid) if store is None else _view(live, sid)
    return {"status": "completed", "session_id": sid, "message": status, **updated}


def main():
    try:
        request = json.load(sys.stdin)
        data = handle(request)
        print(MARKER + json.dumps({"ok": True, "data": data}, ensure_ascii=False))
    except Exception as exc:
        print(MARKER + json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
