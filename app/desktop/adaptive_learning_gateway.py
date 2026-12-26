# ADAPTIVE_LEARNING_ROUTER_PHASE_1
"""Fixed-vocabulary gateway for adaptive learning routing and P6 sample curation."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint

from typing import Any

from app.desktop.data import ROOT
from app.superagent.adaptive_learning_router import AdaptiveLearningRouter

MARKER = "GM_ADAPTIVE_LEARNING_JSON:"
OPERATIONS = {
    "status", "list_recent", "route_feedback", "record_outcome",
    "add_p6_sample", "export_p6_dataset",
}


def dispatch(payload: dict, service: AdaptiveLearningRouter | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的自适应学习路由操作")
    service = service or AdaptiveLearningRouter(ROOT)

    if operation == "status":
        return service.status()
    if operation == "list_recent":
        return {"items": service.list_recent(payload.get("limit", 20))}
    if operation == "route_feedback":
        return service.route_feedback(
            session_id=payload.get("session_id", "my_growth"),
            question=payload.get("question", ""),
            answer=payload.get("answer", ""),
            feedback=payload.get("feedback", {}),
            source_ref=payload.get("source_ref", ""),
            project_id=payload.get("project_id", "growthmentor"),
        )
    if operation == "record_outcome":
        return service.record_outcome(
            payload.get("decision_id", ""),
            payload.get("outcome", ""),
            metric_before=payload.get("metric_before"),
            metric_after=payload.get("metric_after"),
            note=payload.get("note", ""),
        )
    if operation == "add_p6_sample":
        fields = payload.get("sample", {})
        if not isinstance(fields, dict):
            raise ValueError("sample 必须是 JSON 对象")
        return service.add_p6_sample(**fields)
    return service.export_p6_dataset()


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=65536, oversize_message='请求超过 64 KB',
)


if __name__ == "__main__":
    main()