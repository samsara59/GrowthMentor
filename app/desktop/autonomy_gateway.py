"""Trusted-local GUI bridge through the unified SuperagentRuntime.

The gateway accepts a fixed JSON command vocabulary. Confirmation strings are
UX safeguards, not OS-level authentication of the calling process.
"""
from app.desktop.gateway_protocol import json_entrypoint

from app.superagent.runtime import SuperagentRuntime

MARKER = "GM_AUTONOMY_JSON:"


def dispatch(request, engine=None, runtime=None):
    if not isinstance(request, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = request.get("operation")
    if operation not in {
        "status", "observe", "inspect", "process",
        "grant", "revoke", "ack",
    }:
        raise ValueError("不支持的操作")

    if runtime is not None and engine is not None:
        raise ValueError("runtime 与 engine 不能同时指定")
    runtime = runtime if runtime is not None else SuperagentRuntime(autonomy=engine)

    if operation == "status":
        return runtime.status()
    if operation == "process":
        return runtime.process_authorized(request.get("limit", 10))
    if operation == "ack":
        return runtime.resolve_attention(request.get("attention_id"))
    if operation == "revoke":
        mandate = request.get("mandate_id")
        if not isinstance(mandate, str) or not mandate:
            raise ValueError("请指定要撤销的授权")
        return runtime.revoke_mandate(
            mandate, confirmation=request.get("confirmation", "")
        )

    project = request.get("project_id")
    if not isinstance(project, str) or not project:
        raise ValueError("请选择项目")
    if operation == "grant":
        return runtime.grant_mandate(
            project,
            hours=request.get("hours"),
            max_uses=request.get("max_uses"),
            confirmation=request.get("confirmation", ""),
        )
    if operation == "observe":
        return runtime.observe_project(project)
    return runtime.inspect_project(project)


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=8192, oversize_message='请求过大', error_limit=400,
)


if __name__ == "__main__":
    main()