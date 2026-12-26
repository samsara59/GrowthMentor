"""Fixed-vocabulary subprocess gateway for P7 Architecture RSI."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint
from app.signoff_mode import require_write_allowed

from app.desktop.data import ROOT
from app.superagent.architecture_rsi import (
    ArchitectureRSIService,
    REVIEW_CONFIRMATION,
    WITHDRAW_CONFIRMATION,
)

MARKER = "GM_ARCHITECTURE_RSI_JSON:"
OPERATIONS = {
    "status", "snapshot", "inspect_runtime", "create_candidate", "evaluate",
    "review_candidate", "withdraw_candidate",
}


def dispatch(payload: dict, service: ArchitectureRSIService | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的 P7 操作")
    if operation not in {'inspect_runtime', 'snapshot', 'status'}:
        require_write_allowed("p7." + operation)
    service = service or ArchitectureRSIService(ROOT)
    if operation == "status":
        return service.status()
    if operation == "snapshot":
        return service.snapshot()
    if operation == "inspect_runtime":
        return service.inspect_runtime()
    if operation == "create_candidate":
        return {"candidate": service.create_candidate(payload.get("profile", ""), payload.get("name", "")),
                "snapshot": service.snapshot()}
    if operation == "evaluate":
        return {"evaluation": service.evaluate(payload.get("candidate_id", "")),
                "snapshot": service.snapshot()}
    if operation == "review_candidate":
        if payload.get("confirmation") != REVIEW_CONFIRMATION:
            raise PermissionError("P7 候选审核缺少显式确认")
        return {"candidate": service.review_candidate(
            payload.get("candidate_id", ""), payload.get("action", ""),
            payload.get("note", ""), payload.get("confirmation", "")),
            "snapshot": service.snapshot()}
    if payload.get("confirmation") != WITHDRAW_CONFIRMATION:
        raise PermissionError("P7 候选撤销缺少显式确认")
    return {"candidate": service.withdraw_candidate(
        payload.get("candidate_id", ""), payload.get("note", ""),
        payload.get("confirmation", "")), "snapshot": service.snapshot()}


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=65536, oversize_message='请求超过 64 KB', error_limit=900,
)


if __name__ == "__main__":
    main()