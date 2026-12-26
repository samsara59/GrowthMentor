"""Action specialist: experiment generation and result handoff."""

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END

from app.brain.messages import AgentMessage
from app.agent.experiment_protocol import (
    ComparisonProtocol,
    render_protocol,
)


class ActionState(TypedDict, total=False):
    session_id: str
    request_id: str
    goal: str
    history: list[dict]
    draft: str
    options: list[str]
    mode: str

    task: AgentMessage
    result: AgentMessage
    output: dict
    path: list[str]


def build_action_handoff_graph(designer=None):

    def dispatch(state: ActionState):
        task = AgentMessage(
            session_id=state["session_id"],
            request_id=state["request_id"],
            sender="supervisor",
            recipient="action",
            message_type="task_request",
            payload={
                "goal": state["goal"],
                "history": state["history"],
                "draft": state["draft"],
                "options": state["options"],
                "mode": state["mode"],
            },
        )
        return {
            "task": task,
            "path": ["supervisor_dispatch"],
        }

    def worker(state: ActionState):
        task = state["task"]
        args = task.payload

        try:
            if args["mode"] == "single":
                message = args["draft"]
                protocol_data = None

            elif args["mode"] == "comparison":
                if designer is None:
                    raise RuntimeError("DesignerUnavailable")

                protocol = ComparisonProtocol.model_validate(
                    designer.build(
                        goal=args["goal"],
                        history=args["history"],
                        draft=args["draft"],
                        options=args["options"],
                    )
                )

                message = render_protocol(protocol)
                protocol_data = protocol.model_dump()

            else:
                raise ValueError("UnsupportedExperimentMode")

            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="action",
                recipient="supervisor",
                message_type="action_result",
                parent_id=task.message_id,
                payload={
                    "status": "ok",
                    "message": message,
                    "experiment_protocol": protocol_data,
                },
            )

        except (ValueError, TypeError, RuntimeError) as exc:
            reason = (
                "DesignerUnavailable"
                if str(exc) == "DesignerUnavailable"
                else type(exc).__name__
            )

            result = AgentMessage(
                session_id=task.session_id,
                request_id=task.request_id,
                sender="action",
                recipient="supervisor",
                message_type="error",
                parent_id=task.message_id,
                payload={
                    "status": "error",
                    "reason": reason,
                },
            )

        return {
            "result": result,
            "path": state["path"] + ["action_worker"],
        }

    def receive(state: ActionState):
        task = state["task"]
        result = state["result"]

        if (
            result.parent_id != task.message_id
            or result.session_id != task.session_id
            or result.request_id != task.request_id
            or result.sender != "action"
            or result.recipient != "supervisor"
            or result.message_type not in ("action_result", "error")
        ):
            raise ValueError("Invalid Action Handoff correlation")

        payload = result.payload

        if result.message_type == "error":
            unavailable = (
                payload["reason"] == "DesignerUnavailable"
            )
            output = {
                "action": "system_error",
                "message": (
                    "?????????????????????"
                    if unavailable
                    else
                    '\u5bf9\u7167\u5b9e\u8df5\u8ba1\u5212\u672a\u901a\u8fc7\u7ed3\u6784\u68c0\u67e5\uff0c\u672c\u8f6e\u4e0d\u8f93\u51fa\u672a\u7ecf\u6838\u9a8c\u7684\u65b9\u6848\u3002'
                ),
                "experiment_protocol": None,
                "detail": (
                    "???????????????"
                    if unavailable
                    else "???????????"
                    + payload["reason"]
                ),
            }

        elif payload.get("status") == "ok":
            output = {
                "action": "propose_experiment",
                "message": payload["message"],
                "experiment_protocol": payload["experiment_protocol"],
                "detail": (
                    "?????? A/B ???????????"
                    if payload["experiment_protocol"] is not None
                    else "????????????????"
                ),
            }

        else:
            raise ValueError("Invalid Action result status")

        return {
            "output": output,
            "path": state["path"] + ["supervisor_receive"],
        }

    builder = StateGraph(ActionState)
    builder.add_node("supervisor_dispatch", dispatch)
    builder.add_node("action_worker", worker)
    builder.add_node("supervisor_receive", receive)

    builder.add_edge(START, "supervisor_dispatch")
    builder.add_edge("supervisor_dispatch", "action_worker")
    builder.add_edge("action_worker", "supervisor_receive")
    builder.add_edge("supervisor_receive", END)

    return builder.compile()


def run_action_handoff(
    graph,
    *,
    goal: str,
    history: list[dict],
    draft: str,
    options: list[str],
    mode: str,
    session_id: str | None = None,
):
    state = graph.invoke({
        "session_id": session_id or "runtime_" + uuid4().hex,
        "request_id": uuid4().hex,
        "goal": goal,
        "history": history,
        "draft": draft,
        "options": options,
        "mode": mode,
    })

    result = dict(state["output"])

    result["trace"] = [
        "brain.handoff:" + " -> ".join(state["path"]),
        result.pop("detail"),
    ]
    result["request_id"] = state["request_id"]

    return result
