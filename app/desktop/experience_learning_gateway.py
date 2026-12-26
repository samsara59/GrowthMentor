"""Fixed-vocabulary process boundary for P4 cross-project learning."""
from __future__ import annotations

from app.desktop.gateway_protocol import json_entrypoint

from app.desktop.data import ROOT
from app.superagent.cross_project_learning import CrossProjectLearningService

MARKER = "GM_CROSS_PROJECT_JSON:"
OPERATIONS = {"status", "snapshot", "scan", "create_pattern", "review_pattern"}


def dispatch(payload: dict, service: CrossProjectLearningService | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    operation = payload.get("operation")
    if operation not in OPERATIONS:
        raise ValueError("不支持的跨项目学习操作")
    service = service or CrossProjectLearningService(ROOT)
    if operation == "status":
        return service.status()
    if operation == "snapshot":
        return service.snapshot()
    if operation == "scan":
        result = service.scan()
        return {"scan": result, "snapshot": service.snapshot()}
    if operation == "create_pattern":
        suggestion_id = payload.get("suggestion_id")
        fields = payload.get("fields")
        if not isinstance(suggestion_id, str) or not suggestion_id.startswith("sug_"):
            raise ValueError("必须选择有效的跨项目候选组")
        if not isinstance(fields, dict):
            raise ValueError("模式内容必须是 JSON 对象")
        result = service.create_pattern(suggestion_id, fields)
        return {"pattern": result, "snapshot": service.snapshot()}
    pattern_id = payload.get("pattern_id")
    action = payload.get("action")
    note = payload.get("note", "")
    if not isinstance(pattern_id, str) or not pattern_id.startswith("pat_"):
        raise ValueError("必须选择有效的跨项目模式")
    if action not in {"accept", "reject", "reopen"}:
        raise ValueError("审核动作仅允许 accept/reject/reopen")
    if not isinstance(note, str) or len(note) > 1000:
        raise ValueError("审核备注最多 1000 字符")
    result = service.review_pattern(pattern_id, action, note)
    return {"pattern": result, "snapshot": service.snapshot()}


main = json_entrypoint(
    lambda payload: dispatch(payload), MARKER,
    max_bytes=16384, oversize_message='请求超过 16 KB', error_limit=500,
)


if __name__ == "__main__":
    main()