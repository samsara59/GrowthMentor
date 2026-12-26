"""P2: production Mentor turns enter the single Personal Superagent runtime.



Tests may inject a legacy fake Mentor directly. The production path uses the

unified Brain graph and never falls back to AdaptiveMentor.reply on graph error.

User messages are read from stdin, not command-line arguments.

"""
from app.core.sqlite_utils import temporary_snapshot
from app.core.paths import get_data_dir

import json

import os

import re


import sys


from pathlib import Path



from app.desktop.data import ROOT

from app.superagent.runtime import SuperagentRuntime



DB = get_data_dir(root=ROOT) / "user_memory.db"

MARKER = "__GROWTHMENTOR_RESULT__"





def _history(state):

    return [

        {"role": entry.role, "content": entry.content}

        for entry in state.history

    ] if state is not None else []





def _result(state, revision, status, *, turn=None, warning=None):

    return {

        "status": status,

        "revision": revision,

        "program_id": state.task.program_id if state else None,

        "goal": state.task.goal if state else None,

        "history": _history(state),

        "turn": turn.model_dump(mode="json") if turn is not None else None,

        "warning": warning,

    }





def _catalog():

    from app.programs.catalog import build_program_catalog

    return {p.program_id: p for p in build_program_catalog().all()}





def _read_only(sid):

    """Read a consistent snapshot without changing the source database."""

    from app.memory.growth_store import GrowthMemoryStore

    if not DB.is_file():

        raise FileNotFoundError(f"成长数据库不存在：{DB}")

    with temporary_snapshot(DB, prefix="gm_chat_read_") as target:
        return GrowthMemoryStore(target).load_session(sid)





def _new_state(program_id, goal, catalog):

    from app.agent.adaptive_mentor import MentorState

    from app.domain.contracts import GrowthTask

    if program_id not in catalog:

        raise ValueError("未知成长项目，禁止创建会话")

    goal = (goal or catalog[program_id].objective).strip()

    if not goal or len(goal) > 1000:

        raise ValueError("成长目标必须为1到1000个字符")

    return MentorState(task=GrowthTask(

        task_id="mentor-" + program_id,

        program_id=program_id,

        goal=goal,

    ))





def _build_mentor():

    """Build the one existing Mentor planner; no second planner is created."""

    from app.agent.adaptive_mentor import AdaptiveMentor, MentorPlanner, OllamaJsonModel

    from app.capabilities.registry import build_capability_registry

    from app.capabilities.source_search import connect_source_search

    from app.methods.catalog import build_method_catalog



    registry = build_capability_registry()

    connect_source_search(registry, ROOT)



    base_url = os.getenv("MODEL_BASE_URL", "").strip()

    model_name = os.getenv("MODEL_NAME", "").strip()

    if bool(base_url) != bool(model_name):

        raise ValueError("MODEL_BASE_URL 与 MODEL_NAME 必须同时配置")



    if base_url:

        from app.core.model_provider import provider_from_env

        from app.core.mentor_model_adapter import MentorModelAdapter

        from app.agent.response_validation import GroundedResponseValidator

        provider = provider_from_env()

        model = MentorModelAdapter(provider)

        validator = GroundedResponseValidator(provider)

    else:

        from app.agent.response_validation import GroundedResponseValidator

        from app.core.ollama_nli_adapter import OllamaNLIAdapter

        model = OllamaJsonModel(model=os.getenv("GROWTH_OLLAMA_MODEL", "gemma3:4b"))

        validator = GroundedResponseValidator(OllamaNLIAdapter(model))



    return AdaptiveMentor(

        MentorPlanner(model), registry, build_method_catalog(),

        response_validator=validator,

    )







def _autonomous_experience_notes(root, query, limit=8):
    """
    Adapt V3 facts into the existing Mentor confirmed_notes contract.
    """
    from app.superagent_kernel.autonomous_experience import (
        retrieve_experience_facts_readonly,
    )

    db_path = (
        Path(root).resolve()
        / "data"
        / "superagent_autonomous_experience_v3.db"
    )

    # Match the A/B harness retrieval budget and retain enough same-project
    # facts to include separate situation/action/outcome records.
    try:
        safe_limit = max(1, min(int(limit), 8))
    except (TypeError, ValueError):
        safe_limit = 8

    facts = retrieve_experience_facts_readonly(
        db_path,
        query,
        limit=safe_limit,
        include_demo=False,
    )

    trust_labels = {
        "source_backed_unverified": "有来源支持，尚未独立核验",
        "unverified_historical": "历史记录重建，尚未独立核验",
        "user_asserted": "用户自述，尚未独立核验",
    }

    notes = []

    for item in facts:
        content = str(item.get("content") or "").strip()
        quote = str(item.get("evidence_quote") or "").strip()
        trust = str(item.get("trust_class") or "unknown")
        project_id = str(item.get("project_id") or "").strip()
        fact_id = str(item.get("fact_id") or "").strip()
        fact_type = str(item.get("fact_type") or "").strip()

        # Project scope and fact identity are mandatory for V3 injection.
        # Unscoped records are retained in neither the prompt nor the audit.
        if (
            not content
            or not quote
            or not project_id
            or not fact_id
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", project_id)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", fact_id)
        ):
            continue

        try:
            confidence = float(item.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0.0

        text = (
            "个人经验候选（自动提取，非独立核验事实）\n"
            f"经验内容：{content[:1200]}\n"
            f"事实类型：{item.get('fact_type', '')}\n"
            f"所属项目：{item.get('project_id', '')}\n"
            f"来源可信度：{trust_labels.get(trust, '未知来源等级')}\n"
            f"原文证据：{quote[:1200]}\n"
            f"抽取置信度：{confidence:.3f}\n"
            f"事实ID：{item.get('fact_id', '')}\n"
            "使用限制：原文引用匹配不等于事实已被独立核实；"
            "不得单独据此推断客观能力或因果关系。"
        )

        notes.append({
            "category": "autonomous_experience_v3",
            "text": text,
            "project_id": project_id,
            "fact_id": fact_id,
            "fact_type": fact_type,
            "trust_class": trust,
            "confidence": confidence,
        })

    return notes



def handle(request, *, memory=None, mentor=None, practice=None, catalog=None, runtime=None):

    """Run one operation; dependency injection keeps tests isolated."""

    from app.memory.growth_store import check_session_id

    action = request.get("action")

    if action == "programs":

        programs = catalog if catalog is not None else _catalog()

        return {"programs": [

            {"id": p.program_id, "name": p.name, "objective": p.objective}

            for p in programs.values()

        ]}



    sid = check_session_id(request.get("session_id", ""))

    if action == "load":

        if memory is None:

            state, revision = _read_only(sid)

        else:

            state, revision = memory.load_session(sid)

        return _result(state, revision, "found" if state is not None else "not_found")



    if action not in ("create", "send"):

        raise ValueError("未知操作")

    if memory is None:

        from app.memory.growth_store import GrowthMemoryStore

        memory = GrowthMemoryStore(DB)



    state, revision = memory.load_session(sid)

    if action == "create":

        if state is not None:

            raise ValueError("会话已存在，使用载入功能；不会覆盖旧数据")

        programs = catalog if catalog is not None else _catalog()

        state = _new_state(request.get("program_id", ""), request.get("goal", ""), programs)

        return _result(state, memory.save_session(sid, state, 0), "created")



    expected_revision = request.get("revision")

    if not isinstance(expected_revision, int) or expected_revision != revision:

        raise RuntimeError("会话已在其他窗口更新；请重新载入后再发送")

    if state is None:

        raise ValueError("会话不存在，请先创建")

    message = request.get("message", "")

    if not isinstance(message, str) or not message.strip() or len(message) > 6000:

        raise ValueError("请输入1到6000字符的消息")



    # Completed, user-reported practice evidence is context, not a confirmed

    # personal label. Keep the existing evidence bridge unchanged in P2.

    from app.memory.growth_store import GrowthMemoryStore

    confirmed = memory.list_notes(sid, limit=5) if hasattr(memory, "list_notes") else []

    if practice is None and isinstance(memory, GrowthMemoryStore):

        from app.memory.practice_store import PracticeStore

        practice = PracticeStore(DB)

    reflections = practice.reflection_context(sid, limit=6) if (

        practice is not None and hasattr(practice, "reflection_context")

    ) else []

    state.confirmed_notes = [

        {"category": note["category"], "text": note["content"]}

        for note in confirmed

    ] + reflections

    if practice is not None:

        from app.agent.experience_learning import mentor_context

        state.confirmed_notes += mentor_context(sid, message, practice)



    # P3: only user-reviewed, provenance-bearing experience/project evidence is

    # injected from the separate ledger. The read path never creates or mutates it.

    from app.superagent.nonparametric_rsi import (
        mentor_context_from_db as p5_strategy_context,
        read_evidence_context,
    )

    data_dir = get_data_dir(root=ROOT)
    state.confirmed_notes += read_evidence_context(
        ROOT, data_dir, sid, message, max_cards=4, max_patterns=2
    )

    # V3: automatic personal experience retrieval.
    # Read-only; failures do not interrupt Mentor.
    try:
        state.confirmed_notes += _autonomous_experience_notes(
            ROOT, message, limit=8
        )
    except Exception:
        pass

    # Only approved and published overlays, never tool grants.
    state.confirmed_notes += p5_strategy_context(
        data_dir / "superagent_rsi.db", sid, message, max_strategies=3
    )

    # Historical claims are distinct from personal facts.
    from app.mao_rsi.engine import mentor_context_from_db as mao_method_context
    from app.historical.service import mentor_context_from_db as historical_context

    state.confirmed_notes += mao_method_context(
        data_dir / "mao_cognition_rsi.db", message, max_items=2
    )
    state.confirmed_notes += historical_context(
        data_dir / "historical_mentors.db", message, max_items=2
    )

    if mentor is not None and runtime is None:

        # Test-only compatibility path for existing injected FakeMentor tests.

        new_state, turn = mentor.reply(state, message)

    else:

        engine = mentor if mentor is not None else _build_mentor()

        runtime = runtime if runtime is not None else SuperagentRuntime()

        new_state, turn = runtime.mentor_turn(

            engine, state, message, session_id=sid

        )



    if turn.action == "system_error":

        return _result(state, revision, "model_error", turn=turn,

                       warning="模型决策失败，未保存该轮输入；请检查模型服务")



    new_revision = memory.save_session(sid, new_state, revision)

    warning = None

    if turn.experiment_protocol is not None:

        try:

            if practice is None:

                from app.memory.practice_store import PracticeStore

                practice = PracticeStore(DB)

            practice.create_proposal(sid, turn.experiment_protocol)

        except Exception as exc:

            warning = f"对话已保存，但实践方案登记失败：{type(exc).__name__}: {exc}"

    return _result(new_state, new_revision, "saved", turn=turn, warning=warning)





def main():

    try:

        payload = json.load(sys.stdin)

        if not isinstance(payload, dict):

            raise ValueError("请求必须是 JSON 对象")

        print(MARKER + json.dumps({"ok": True, "data": handle(payload)}, ensure_ascii=False))

    except Exception as exc:

        print(MARKER + json.dumps({

            "ok": False, "error": f"{type(exc).__name__}: {exc}"

        }, ensure_ascii=False))

        sys.exit(1)





if __name__ == "__main__":

    main()
