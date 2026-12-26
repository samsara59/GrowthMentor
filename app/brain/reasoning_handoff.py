"""Reasoning handoff through the existing evidence validator."""

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END

from app.brain.messages import AgentMessage


class ReasoningState(TypedDict, total=False):
    session_id: str
    request_id: str
    answer: str
    sources: list[dict]

    task: AgentMessage
    result: AgentMessage

    message: str
    verdict: str
    path: list[str]
    trace: list[str]


def build_reasoning_handoff_graph(validator):
    """Delegate verification without creating another planner."""

    def supervisor_dispatch(state: ReasoningState):
        task = AgentMessage(
            session_id=state["session_id"],
            request_id=state["request_id"],
            sender="supervisor",
            recipient="reasoning",
            message_type="task_request",
            payload={
                "answer": state["answer"],
                "sources": state["sources"],
            },
        )
        return {
            "task": task,
            "path": ["supervisor_dispatch"],
        }

    def reasoning_worker(state: ReasoningState):
        task = state["task"]

        try:
            verdict = validator(
                answer=task.payload["answer"],
                sources=task.payload["sources"],
            )

            supported = (
                isinstance(verdict, dict)
                and verdict.get("verdict") == "supported"
            )

            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="reasoning",
                recipient="supervisor",
                message_type="review_result",
                parent_id=task.message_id,
                payload={
                    "status": (
                        "supported"
                        if supported
                        else "unsupported"
                    ),
                },
            )

        except Exception as exc:
            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="reasoning",
                recipient="supervisor",
                message_type="error",
                parent_id=task.message_id,
                payload={
                    "status": "error",
                    "exception_type": type(exc).__name__,
                },
            )

        return {
            "result": result,
            "path": state["path"] + ["reasoning_worker"],
        }

    def supervisor_receive(state: ReasoningState):
        task = state["task"]
        result = state["result"]

        # Deterministic correlation checks.
        if (
            result.parent_id != task.message_id
            or result.session_id != task.session_id
            or result.request_id != task.request_id
            or result.sender != "reasoning"
            or result.recipient != "supervisor"
            or result.message_type not in (
                "review_result", "error"
            )
        ):
            raise ValueError(
                "Invalid Reasoning Handoff correlation"
            )

        status = result.payload["status"]

        if status == "supported":
            message = state["answer"]
            detail = "Semantic evidence supported"

        elif status == "unsupported":
            message = (
                "Evidence does not adequately support "
                "this conclusion."
            )
            detail = "Semantic evidence not supported"

        elif status == "error":
            message = (
                "Evidence verification is temporarily "
                "unavailable."
            )
            detail = (
                "Semantic verification failed: "
                + result.payload["exception_type"]
            )

        else:
            raise ValueError("Unknown review status")

        return {
            "message": message,
            "verdict": status,
            "trace": [
                "brain.handoff:"
                + " -> ".join(
                    state["path"]
                    + ["supervisor_receive"]
                ),
                detail,
            ],
            "path": state["path"] + ["supervisor_receive"],
        }

    graph = StateGraph(ReasoningState)

    graph.add_node(
        "supervisor_dispatch",
        supervisor_dispatch,
    )
    graph.add_node(
        "reasoning_worker",
        reasoning_worker,
    )
    graph.add_node(
        "supervisor_receive",
        supervisor_receive,
    )

    graph.add_edge(START, "supervisor_dispatch")
    graph.add_edge("supervisor_dispatch", "reasoning_worker")
    graph.add_edge("reasoning_worker", "supervisor_receive")
    graph.add_edge("supervisor_receive", END)

    return graph.compile()


def run_reasoning_handoff(
    graph,
    *,
    answer: str,
    sources: list[dict],
    session_id: str | None = None,
):
    state = graph.invoke({
        "session_id": (
            session_id or "runtime_" + uuid4().hex
        ),
        "request_id": uuid4().hex,
        "answer": answer,
        "sources": sources,
    })

    return {
        "message": state["message"],
        "verdict": state["verdict"],
        "trace": state["trace"],
        "request_id": state["request_id"],
    }
