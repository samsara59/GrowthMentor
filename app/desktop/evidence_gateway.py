"""P3 fixed-vocabulary bridge between Qt and the evidence ledger."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint

from app.superagent.evidence_bridge import EvidenceBridgeService
from app.superagent.registry import ROOT, load_projects

MARKER = "GM_EVIDENCE_BRIDGE_JSON:"
OPERATIONS = {"status", "projects", "sync", "list", "detail", "review"}


def _project_ids(service=None) -> set[str]:
    if service is not None and callable(getattr(service, "project_options", None)):
        return {str(item["id"]) for item in service.project_options()}
    return {str(item["id"]) for item in load_projects()}


def dispatch(payload: dict, service: EvidenceBridgeService | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的证据操作")
    service = service or EvidenceBridgeService(ROOT)
    if operation == "status":
        return service.status()
    if operation == "projects":
        return {"projects": service.project_options()}
    if operation == "sync":
        sid = payload.get("session_id")
        if not isinstance(sid, str) or not sid.strip():
            raise ValueError("同步前必须指定 GrowthMentor 会话 ID")
        return service.sync(sid)
    if operation == "list":
        sid = payload.get("session_id")
        if sid is not None and (not isinstance(sid, str) or not sid.strip()):
            raise ValueError("session_id 必须是非空字符串")
        limit = payload.get("limit", 200)
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit 必须为 1 到 500")
        return {"cards": service.list(sid, limit)}
    if operation == "detail":
        evidence_id = payload.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise ValueError("必须指定 evidence_id")
        result = service.detail(evidence_id)
        if result is None:
            raise ValueError("证据卡不存在")
        return result

    evidence_id = payload.get("evidence_id")
    action = payload.get("action")
    fingerprint = payload.get("expected_fingerprint")
    actor = payload.get("actor", "unknown")
    project_id = payload.get("related_project_id")
    if not isinstance(evidence_id, str) or not evidence_id:
        raise ValueError("必须指定 evidence_id")
    if action not in {"accept", "reject", "reopen"}:
        raise ValueError("审核动作仅允许 accept/reject/reopen")
    if not isinstance(fingerprint, str) or not fingerprint:
        raise ValueError("审核前必须携带来源指纹")
    if action == "accept" and project_id not in (None, "") and project_id not in _project_ids(service):
        raise ValueError("只能关联项目注册表中已登记的项目")
    return service.review(
        evidence_id,
        action=action,
        expected_fingerprint=fingerprint,
        actor=actor,
        related_project_id=project_id or None,
        note=payload.get("note", ""),
    )


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=16384, oversize_message='请求超过 16 KB', error_limit=500,
)


if __name__ == "__main__":
    main()