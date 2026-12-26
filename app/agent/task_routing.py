"""Shared deterministic routing for planned Agent tasks."""

from collections.abc import Mapping
from typing import Any


def route_planned_task(state: Mapping[str, Any]) -> str:
    """Return the current worker route, or coaching after the plan ends.

    The default cursor and completion behavior match the two original graph
    implementations. A cursor beyond the task count routes to ``coaching``.
    """
    tasks = state["plan"]["tasks"]
    index = state.get("cursor", 0)
    if index >= len(tasks):
        return "coaching"
    return tasks[index]["worker"]


def initial_plan_state(plan: dict) -> dict:
    """Start each approval with fresh task and response state."""
    return {
        "plan": plan,
        "approved": False,
        "cursor": 0,
        "worker_results": [],
        "answer": "",
        "evidence_ids": [],
        "limitations": "",
        "phase": "awaiting_approval",
    }


def approval_state(answer: object) -> dict:
    approved = answer is True
    return {"approved": approved, "phase": "approved" if approved else "cancelled"}


def completed_task(state: Mapping[str, Any], result: dict) -> dict:
    """Advance once without modifying a previous checkpoint's result list."""
    return {
        "worker_results": state.get("worker_results", []) + [result],
        "cursor": state["cursor"] + 1,
    }


def coaching_result(state: Mapping[str, Any], respond) -> dict:
    reply = respond(state["question"], state["goal"], state.get("worker_results", []))
    return {
        "answer": reply.answer,
        "evidence_ids": reply.evidence_ids,
        "limitations": reply.limitations,
        "phase": "completed",
    }


def begin_dispatch(state):
    return {"phase": "dispatching"}


def connect_plan_routes(builder, dispatch_node: str, select_task):
    """Keep the graph-specific dispatch and condition names used by checkpoints."""
    from langgraph.graph import START

    def after_approval(state):
        return dispatch_node if state.get("approved") else "cancel"

    builder.add_edge(START, "supervisor")
    builder.add_edge("supervisor", "approval")
    builder.add_conditional_edges(
        "approval", after_approval, {dispatch_node: dispatch_node, "cancel": "cancel"}
    )
    builder.add_conditional_edges(
        dispatch_node, select_task,
        {"knowledge": "knowledge", "practice": "practice", "coaching": "coaching"},
    )


def compile_plan(builder, checkpointer):
    from langgraph.graph import END

    builder.add_edge("coaching", END)
    builder.add_edge("cancel", END)
    return builder.compile(checkpointer=checkpointer)
