"""Fixed-vocabulary process boundary for the bounded autonomous RSI engine."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint
from app.signoff_mode import require_write_allowed

from app.desktop.data import ROOT
from app.rsi.autonomous_engine import AutonomousRSIService

MARKER = "GM_AUTONOMOUS_RSI_JSON:"
OPERATIONS = {"status", "cycle", "set_enabled"}


def dispatch(payload: dict, service: AutonomousRSIService | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的自主 RSI 操作")
    if operation not in {'status'}:
        require_write_allowed("autonomous_rsi." + operation)
    service = service or AutonomousRSIService(ROOT)
    if operation == "status":
        return service.status()
    if operation == "set_enabled":
        return {"policy": service.set_enabled(payload.get("enabled"))}
    return service.run_cycle()


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=16384, oversize_message='请求超过 16 KB',
)


if __name__ == "__main__":
    main()