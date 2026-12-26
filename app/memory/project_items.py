"""Project planning metadata. A human task is never issued as an execution ticket."""

from datetime import date
from app.memory.workspace_records import append_entry

ITEMS = {
    "work_item": ("任务", "projects.project_tasks", ("待办", "进行中", "已完成")),
    "milestone": ("里程碑", "projects.project_tasks", ("计划中", "有延期风险", "已达成")),
    "risk": ("风险", "projects.project_risks", ("待评估", "缓解中", "已关闭")),
    "decision": ("决策", "projects.project_decisions", ("待决策", "已采纳", "已否决")),
    "deliverable": ("交付物", "projects.project_deliverables", ("准备中", "待验收", "已验收")),
}


def item_fields(projects, kind, values, previous=None):
    if kind not in ITEMS:
        raise ValueError("未知事项类型")
    fields = {
        k: str(values.get(k) or "").strip()
        for k in ("project_id", "title", "description", "owner", "due_date", "status", "reference")
    }
    if fields["project_id"] not in projects or not fields["title"]:
        raise ValueError("请先选择已注册项目并填写标题。")
    if previous and (
        previous["kind"] != kind or previous["fields"]["project_id"] != fields["project_id"]
    ):
        raise ValueError("不能更换原项目或事项类型。")
    if fields["status"] not in ITEMS[kind][2]:
        raise ValueError("无效状态")
    due = fields["due_date"]
    if due:
        try:
            if date.fromisoformat(due).isoformat() != due:
                raise ValueError()
        except ValueError as exc:
            raise ValueError("请用 YYYY-MM-DD 填写截止日期。") from exc
    if kind == "deliverable" and fields["status"] == "已验收" and not fields["reference"]:
        raise ValueError("请填写验收记录或交付物位置。")
    return fields


def save_item(path, projects, kind, values, previous=None):
    fields = item_fields(projects, kind, values, previous)
    return append_entry(
        path,
        kind,
        fields,
        entry_id=(previous or {}).get("entry_id"),
        revision=(previous or {}).get("revision", 0),
    )


def overdue(item):
    f = item["fields"]
    return bool(
        f["due_date"]
        and f["due_date"] < date.today().isoformat()
        and f["status"] not in {"已完成", "已达成", "已关闭", "已采纳", "已否决", "已验收"}
    )
