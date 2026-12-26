"""Constrained subprocess IPC for read-only specialist evidence reports."""
from app.desktop.gateway_protocol import json_entrypoint
from app.superagent.professional_tasks import ProfessionalTaskEngine

MARKER = "GM_PROFESSIONAL_REPORT_JSON:"


def dispatch(request, engine=None):
    if not isinstance(request, dict):
        raise ValueError("invalid request")
    action = request.get("operation")
    if action not in ("status", "sweep"):
        raise PermissionError("only read-only report operations are permitted")
    engine = engine if engine is not None else ProfessionalTaskEngine()
    return engine.dashboard() if action == "status" else engine.sweep(5)


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=8192, oversize_message='request too large', error_limit=260, json_default=None,
)


if __name__ == "__main__":
    main()