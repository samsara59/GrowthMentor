"""Fixed-vocabulary backend bridge for read-only project event scanning."""
from app.desktop.gateway_protocol import json_entrypoint
from app.superagent.project_events import ProjectEventEngine

MARKER = "GM_PROJECT_EVENTS_JSON:"


def dispatch(payload, engine=None):
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in ("status", "scan", "cycle"):
        raise ValueError("仅允许读取项目状态或运行受控扫描")
    engine = engine if engine is not None else ProjectEventEngine()
    if operation == "status":
        return engine.events_dashboard()
    if operation == "scan":
        return engine.scan_all(enqueue=False)
    return engine.cycle(limit=10)


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=8192, oversize_message='请求过大', error_limit=400,
)


if __name__ == "__main__":
    main()