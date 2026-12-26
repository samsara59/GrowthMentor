"""LangGraph Knowledge branch for the real Mentor runtime."""

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END

from app.brain.messages import AgentMessage


class KnowledgeState(TypedDict, total=False):
    session_id: str
    request_id: str
    query: str
    task: AgentMessage
    result: AgentMessage
    sources: list[dict]
    observation: dict
    path: list[str]


def build_knowledge_handoff_graph(registry):
    """Build a real task/result workflow, without another LLM planner."""

    def supervisor_dispatch(state: KnowledgeState):
        task = AgentMessage(
            session_id=state["session_id"],
            request_id=state["request_id"],
            sender="supervisor",
            recipient="knowledge",
            message_type="task_request",
            payload={"query": state["query"]},
        )
        return {
            "task": task,
            "path": ["supervisor_dispatch"],
        }

    def knowledge_worker(state: KnowledgeState):
        task = state["task"]
        query = task.payload["query"]

        try:
            raw = registry.invoke(
                "knowledge.retrieve",
                query=query,
                limit=3,
            )

            if not isinstance(raw, list):
                raise TypeError("Retrieval must return list")

            sources = [
                {
                    "source": str(item["source"])[:200],
                    "location": str(
                        item.get("location", "not_recorded")
                    )[:100],
                    "quote": str(item["quote"])[:500],
                    "verification": item.get(
                        "verification",
                        "retrieved_not_checked",
                    ),
                    "original_text": str(
                        item.get("original_text", "")
                    )[:500],
                    "provenance_status": str(
                        item.get("provenance_status", "")
                    )[:80],
                }
                for item in raw[:3]
                if (
                    isinstance(item, dict)
                    and item.get("source")
                    and item.get("quote")
                )
            ]

            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="knowledge",
                recipient="supervisor",
                message_type="evidence_result",
                parent_id=task.message_id,
                payload={
                    "status": "ok" if sources else "empty",
                    "sources": sources,
                },
            )

        except Exception as exc:
            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="knowledge",
                recipient="supervisor",
                message_type="error",
                parent_id=task.message_id,
                payload={
                    "status": "error",
                    "reason": type(exc).__name__,
                },
            )

        return {
            "result": result,
            "path": state["path"] + ["knowledge_worker"],
        }

    def supervisor_receive(state: KnowledgeState):
        task = state["task"]
        result = state["result"]

        if (
            result.parent_id != task.message_id
            or result.session_id != task.session_id
            or result.request_id != task.request_id
            or result.sender != "knowledge"
            or result.recipient != "supervisor"
        ):
            raise ValueError("Invalid agent handoff correlation")

        payload = result.payload
        status = payload["status"]

        if status == "error":
            sources = []
            observation = {
                "status": "error",
                "reason": payload["reason"],
            }
        else:
            sources = payload["sources"]
            observation = {
                "status": status,
                "query": state["query"],
                "sources": sources,
                "note": (
                    "Retrieved candidates have not been "
                    "verified against original text"
                ),
            }

        return {
            "sources": sources,
            "observation": observation,
            "path": state["path"] + ["supervisor_receive"],
        }

    graph = StateGraph(KnowledgeState)

    graph.add_node("supervisor_dispatch", supervisor_dispatch)
    graph.add_node("knowledge_worker", knowledge_worker)
    graph.add_node("supervisor_receive", supervisor_receive)

    graph.add_edge(START, "supervisor_dispatch")
    graph.add_edge("supervisor_dispatch", "knowledge_worker")
    graph.add_edge("knowledge_worker", "supervisor_receive")
    graph.add_edge("supervisor_receive", END)

    return graph.compile()


def run_knowledge_handoff(graph, query, session_id=None):
    state = graph.invoke({
        "session_id": session_id or "runtime_" + uuid4().hex,
        "request_id": uuid4().hex,
        "query": query,
    })

    status = state["observation"]["status"]

    if status == "error":
        detail = (
            "Retrieval failed: "
            + state["observation"]["reason"]
        )
    else:
        detail = (
            "Retrieved "
            + str(len(state["sources"]))
            + " source candidates"
        )

    return {
        "sources": state["sources"],
        "observation": state["observation"],
        "trace": [
            "brain.handoff:" + " -> ".join(state["path"]),
            "brain.request_id:" + state["request_id"],
            detail,
        ],
        "request_id": state["request_id"],
    }
