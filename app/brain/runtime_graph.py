"""GrowthMentor's unified production runtime graph.

This graph calls the existing Planner directly.
Production SuperagentRuntime invokes it through execute_mentor_turn(mode="graph").
It does not call AdaptiveMentor.reply().
"""

from __future__ import annotations

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END

from app.agent.experiment_protocol import ExperimentDesigner
from app.brain.action_handoff import (
    build_action_handoff_graph,
    run_action_handoff,
)
from app.agent.adaptive_mentor import (
    ChatEntry,
    Decision,
    DecisionGenerationError,
    MentorState,
    MentorTurn,
)
from app.brain.routing import branch_for_action
from app.brain.exploration_handoff import review_exploration_question
from app.brain.knowledge_handoff import (
    build_knowledge_handoff_graph,
    run_knowledge_handoff,
)
from app.brain.reasoning_handoff import (
    build_reasoning_handoff_graph,
    run_reasoning_handoff,
)


from app.brain.exploration_state import (
    begin_interview,
    submit_interview_answer,
    cancel_interview,
)
from app.agent.experience_guard import (
    assess_autonomous_answer,
    selected_autonomous_notes,
    has_relevant_autonomous_notes,
    compose_autonomous_history_answer,
)

def _history_fallback_decision(user_text, mentor_state):
    """Build an evidence-only response when the planner cannot use supplied history."""
    raw_notes = getattr(mentor_state, "confirmed_notes", [])
    notes = selected_autonomous_notes(raw_notes, user_text)
    if not notes or not has_relevant_autonomous_notes(user_text, notes):
        return None
    message = compose_autonomous_history_answer(user_text, notes)
    if not message:
        return None
    return Decision(
        action="respond",
        message=message,
        query="",
        method_id=None,
        focus="general",
        experiment_mode=None,
        comparison_options=None,
    )


def _history_review_gate(user_text, decision, mentor_state):
    """Defense-in-depth gate before the graph routes an answer to exploration."""
    notes = selected_autonomous_notes(
        getattr(mentor_state, "confirmed_notes", []),
        user_text,
    )
    if decision.action == "retrieve_knowledge":
        return {
            "required": False,
            "accepted": True,
            "reason": "knowledge_retrieval_is_not_a_final_answer",
        }
    return assess_autonomous_answer(
        decision.message,
        notes,
        user_query=user_text,
        action=decision.action,
    )


class RuntimeState(TypedDict, total=False):
    mentor_state: MentorState
    user_text: str
    session_id: str

    observations: list[dict]
    sources: list[dict]
    trace: list[str]
    path: list[str]

    retrieved: bool
    retrieval_available: bool
    steps: int

    decision: Decision | None
    action_result: dict
    route: str
    method_id: str | None
    failure: str | None

    interview_message: str
    interview_completed: bool

    turn: MentorTurn


def build_runtime_graph(
    planner,
    registry,
    methods_catalog,
    *,
    response_validator=None,
    experiment_designer=None,
    max_steps: int = 3,
):
    if not 2 <= max_steps <= 5:
        raise ValueError("max_steps must be 2..5")

    # Specialist nodes reuse the existing tools.
    # Neither creates another Supervisor planner.
    knowledge_graph = build_knowledge_handoff_graph(registry)

    if (
        experiment_designer is None
        and hasattr(
            getattr(planner, "model", None),
            "generate_json",
        )
    ):
        experiment_designer = ExperimentDesigner(
            planner.model
        )

    action_graph = build_action_handoff_graph(
        experiment_designer
    )

    reasoning_graph = (
        build_reasoning_handoff_graph(response_validator)
        if response_validator is not None
        else None
    )

    def methods():
        return [
            {
                "id": m.method_id,
                "name": m.name,
                "intended_use": m.intended_use,
                "status": m.status,
                "caution": m.caution,
            }
            for m in methods_catalog.all()
        ]

    def initialize(state: RuntimeState):
        message = state["user_text"]

        if not isinstance(message, str) or not message.strip():
            raise ValueError("User message cannot be empty")

        # Work on a copy; never corrupt the caller's state.
        new_state = state["mentor_state"].model_copy(deep=True)

        new_state.history.append(
            ChatEntry(role="user", content=message.strip())
        )

        return {
            "mentor_state": new_state,
            "observations": [],
            "sources": [],
            "trace": [],
            "path": ["initialize"],
            "steps": 0,
            "retrieved": False,
            "retrieval_available": registry.is_bound(
                "knowledge.retrieve"
            ),
            "decision": None,
            "route": "plan",
            "method_id": None,
            "failure": None,
        }

    def plan(state: RuntimeState):
        trace = list(state["trace"])
        observations = list(state["observations"])
        path = state["path"] + ["plan"]

        if state["steps"] >= max_steps:
            trace.append("到达单轮最大步骤，安全停止")

            return {
                "route": "finish",
                "failure": "本轮未能形成可靠回复，已安全停止。",
                "trace": trace,
                "path": path,
            }

        try:
            decision = planner.plan(
                state["mentor_state"],
                observations,
                methods(),
                (
                    state["retrieval_available"]
                    and not state["retrieved"]
                ),
                trace,
            )
        except DecisionGenerationError as exc:
            fallback = _history_fallback_decision(
                state["user_text"], state["mentor_state"]
            )
            if fallback is None:
                trace.append(
                    type(exc).__name__ + "；本轮安全停止"
                )
                return {
                    "route": "finish",
                    "failure": (
                        "模型未能产生合法的行动决策，"
                        "请稍后重试。"
                    ),
                    "trace": trace,
                    "path": path,
                }
            decision = fallback
            trace.append(
                "V3_HISTORY_EVIDENCE_FALLBACK: planner decision failed; "
                "returned only retrieved, provenance-labelled history"
            )

        # A personal-history recap must not enter an unavailable textbook
        # retrieval loop.  Use the relevant personal records already supplied.
        if decision.action == "retrieve_knowledge":
            fallback = _history_fallback_decision(
                state["user_text"], state["mentor_state"]
            )
            if fallback is not None:
                decision = fallback
                trace.append(
                    "V3_HISTORY_EVIDENCE_FALLBACK: personal history is the requested source; "
                    "external textbook retrieval skipped"
                )
            elif (
                not state["retrieval_available"]
                or state["retrieved"]
            ):
                decision = Decision(
                    action="respond",
                    message=(
                        "当前教材原文检索不可用或本轮已达到检索次数限制，"
                        "因此我不能提供未经核实的教材引文。你可以提供教材原文，"
                        "我再基于原文回答。"
                    ),
                    focus="general",
                )
                trace.append(
                    "KNOWLEDGE_RETRIEVAL_FALLBACK: unavailable/repeated retrieval blocked"
                )

        # V3.9 defense in depth: if the model ignores relevant history, return
        # a deterministic evidence-only summary rather than a generic failure.
        history_verdict = _history_review_gate(
            state["user_text"],
            decision,
            state["mentor_state"],
        )
        if (
            history_verdict["required"]
            and not history_verdict["accepted"]
        ):
            trace.append(
                "runtime V3历史经验门禁拦截："
                + history_verdict["reason"]
            )
            fallback = _history_fallback_decision(
                state["user_text"], state["mentor_state"]
            )
            fallback_verdict = (
                _history_review_gate(
                    state["user_text"], fallback, state["mentor_state"]
                )
                if fallback is not None else None
            )
            if (
                fallback is not None
                and fallback_verdict is not None
                and fallback_verdict["accepted"]
            ):
                decision = fallback
                trace.append(
                    "V3_HISTORY_EVIDENCE_FALLBACK: replaced omitted/ungrounded answer"
                )
            else:
                return {
                    "decision": decision,
                    "route": "finish",
                    "failure": (
                        "已检索到与当前问题相关的历史经验，但无法生成满足证据约束的回复。"
                        "本轮没有要求你重复提供已经存在的历史信息。"
                    ),
                    "trace": trace,
                    "path": path,
                }

        # Keep the original method allowlist.
        allowed = {m.method_id for m in methods_catalog.all()}

        method_id = (
            decision.method_id
            if decision.method_id in allowed
            else None
        )

        if decision.method_id and method_id is None:
            trace.append("未注册的方法 ID 已忽略")

        branch = branch_for_action(decision.action)
        trace.append(
            "brain.route:" + branch
        )

        return {
            "decision": decision,
            "steps": state["steps"] + 1,
            "method_id": method_id,
            "route": (
                branch
                if branch in ("knowledge", "action")
                else "finish"
            ),
            "trace": trace,
            "path": path,
        }

    def knowledge(state: RuntimeState):
        observations = list(state["observations"])
        trace = list(state["trace"])
        path = state["path"] + ["knowledge"]

        if state["retrieved"]:
            observations.append({
                "status": "skipped",
                "reason": "本轮仅允许检索一次",
            })

        elif not state["retrieval_available"]:
            observations.append({
                "status": "unavailable",
                "reason": (
                    "教材原文索引未接入，"
                    "不得编造教材引文"
                ),
            })
            trace.append("教材原文检索不可用")

        else:
            handoff = run_knowledge_handoff(
                knowledge_graph,
                query=state["decision"].query,
                session_id=state["session_id"],
            )

            observations.append(handoff["observation"])
            trace.extend(handoff["trace"])

            return {
                "retrieved": True,
                "sources": handoff["sources"],
                "observations": observations,
                "trace": trace,
                "path": path,
            }

        return {
            "retrieved": True,
            "observations": observations,
            "trace": trace,
            "path": path,
        }

    def action(state: RuntimeState):
        decision = state["decision"]

        handoff = run_action_handoff(
            action_graph,
            goal=state["mentor_state"].task.goal,
            history=[
                entry.model_dump()
                for entry in state["mentor_state"].history
            ],
            draft=decision.message,
            options=decision.comparison_options or [],
            mode=decision.experiment_mode,
            session_id=state["session_id"],
        )

        return {
            "action_result": handoff,
            "trace": state["trace"] + handoff["trace"],
            "path": state["path"] + ["action"],
        }


    def exploration(state: RuntimeState):
        decision = state.get("decision")

        if (
            decision is None
            or decision.action != "ask_user"
        ):
            raise ValueError(
                "Exploration received an invalid decision"
            )

        review = review_exploration_question(
            decision=decision,
            history=state["mentor_state"].history,
            session_id=state["session_id"],
        )

        trace = list(state["trace"])

        trace.append(
            "brain.handoff:"
            "supervisor -> exploration -> supervisor"
        )
        trace.append(
            "exploration.request_id:" + review["request_id"]
        )

        update = {
            "trace": trace,
            "path": state["path"] + ["exploration"],
        }

        if review["status"] == "duplicate":
            trace.append(
                "Exploration blocked repeated question"
            )
            update["failure"] = (
                "Recent question repeated; "
                "this turn stopped safely."
            )

        return update


    def interview(state: RuntimeState):
        current_state = state["mentor_state"]
        current = current_state.exploration
        user_text = state["user_text"].strip()

        if user_text == "/cancel":
            result = cancel_interview(current)

        elif user_text in ("/start", "/interview"):
            result = begin_interview(current)

        elif current.stage != "idle":
            result = submit_interview_answer(
                current, user_text
            )

        else:
            raise ValueError(
                "Interview node received no active task"
            )

        # Do not modify the caller's input state.
        updated = current_state.model_copy(deep=True)
        updated.exploration = result.interview

        trace = list(state["trace"])
        trace.append(
            "brain.interview:"
            + current.stage
            + "->"
            + result.interview.stage
        )

        return {
            "mentor_state": updated,
            "interview_message": result.message,
            "interview_completed": result.completed,
            "trace": trace,
            "path": state["path"] + ["interview"],
        }

    def finish(state: RuntimeState):
        trace = list(state["trace"])
        sources = list(state["sources"])

        experiment_protocol = None

        if state.get("interview_message") is not None:
            decision = None
            message = state["interview_message"]
            action = (
                "respond"
                if state["interview_completed"]
                else "ask_user"
            )

        elif state.get("failure"):
            message = state["failure"]
            action = "system_error"
            decision = None
        else:
            decision = state["decision"]

            action = decision.action
            message = decision.message.strip()

            if action == "propose_experiment":
                result = state["action_result"]
                action = result["action"]
                message = result["message"]
                experiment_protocol = result["experiment_protocol"]


            if (
                action == "respond"
                and reasoning_graph is not None
                and (sources or state["retrieved"])
            ):
                review = run_reasoning_handoff(
                    reasoning_graph,
                    answer=message,
                    sources=sources,
                    session_id=state["session_id"],
                )
                message = review["message"]
                trace.extend(review["trace"])

        new_state = state["mentor_state"].model_copy(deep=True)
        new_state.history.append(
            ChatEntry(role="assistant", content=message)
        )

        turn = MentorTurn(
            message=message,
            action=action,
            trace=trace,
            sources=sources,
            method_id=(
                state.get("method_id")
                if decision is not None
                else None
            ),
            focus=(
                decision.focus
                if decision is not None
                else None
            ),
            experiment_protocol=experiment_protocol,
        )

        return {
            "mentor_state": new_state,
            "turn": turn,
            "trace": trace,
            "path": state["path"] + ["finish"],
        }

    graph = StateGraph(RuntimeState)

    graph.add_node("initialize", initialize)
    graph.add_node("plan", plan)
    graph.add_node("knowledge", knowledge)
    graph.add_node("action", action)
    graph.add_node("exploration", exploration)
    graph.add_node("interview", interview)
    graph.add_node("finish", finish)

    graph.add_edge(START, "initialize")
    graph.add_conditional_edges(
        "initialize",
        lambda state: (
            "interview"
            if (
                state["mentor_state"].exploration.stage
                != "idle"
                or state["user_text"].strip()
                in ("/start", "/interview")
            )
            else "plan"
        ),
        {
            "interview": "interview",
            "plan": "plan",
        },
    )

    graph.add_conditional_edges(
        "plan",
        lambda state: ("exploration" if state.get("failure") is None and state.get("decision") is not None and state["decision"].action == "ask_user" else state["route"]),
        {
            "knowledge": "knowledge",
            "action": "action",
            "exploration": "exploration",
            "finish": "finish",
        },
    )

    # Knowledge results return to the SAME Planner.
    graph.add_edge("knowledge", "plan")
    graph.add_edge("action", "finish")
    graph.add_edge("exploration", "finish")
    graph.add_edge("interview", "finish")
    graph.add_edge("finish", END)

    return graph.compile()


def run_runtime_graph(
    graph,
    mentor_state: MentorState,
    user_text: str,
    *,
    session_id: str | None = None,
):
    result = graph.invoke({
        "mentor_state": mentor_state,
        "user_text": user_text,
        "session_id": session_id or "test_" + uuid4().hex,
    })

    return (
        result["mentor_state"],
        result["turn"],
        result["path"],
    )
