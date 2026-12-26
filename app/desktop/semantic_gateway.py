"""Narrow JSON bridge for read-only semantic status reports."""
from app.desktop.gateway_protocol import json_entrypoint
from app.superagent.project_semantics import ProjectSemanticEngine

MARKER = "GM_SEMANTICS_JSON:"


def dispatch(request, engine=None):
    if not isinstance(request, dict):
        raise ValueError("请求必须是对象")
    operation = request.get("operation")
    if operation not in {"scan", "status"}:
        raise ValueError("只允许读取结构化项目证据")
    engine = engine if engine is not None else ProjectSemanticEngine()
    return engine.scan_all_semantic() if operation == "scan" else engine.semantic_dashboard()


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=8192, oversize_message='请求超过限制', error_limit=350, json_default=None,
)


if __name__ == "__main__":
    main()