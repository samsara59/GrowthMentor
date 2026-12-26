"""Persistent per-project approvals and an atomic queue for short, pure JSON jobs."""

import time
from uuid import uuid4
from app.signoff_mode import require_write_allowed
from app.core.value_codec import sha256_json, utc_iso_z
from app.memory import skill_recipe as recipe
from app.memory.workspace_records import (
    add_revision,
    current_entries,
    current_entry,
    require_entry,
    revise,
    transaction,
)

FLOW, JOB = "recipe_version", "recipe_job"


def _scope(project, role, skill):
    return sha256_json([project, role, skill])


def _spec(conn, f):
    spec = require_entry(conn, "skill", f["skill"])["fields"]
    if f["digest"] != sha256_json(spec) or f["runtime"] != recipe.VERSION:
        raise ValueError("草稿或运行环境已变化，请重新评测。")
    return spec


def _check(conn, f):
    spec = _spec(conn, f)
    recipe.evaluate(spec, f["steps"], f["cases"])
    recipe.evaluate(spec, f["steps"], f["holdout"])
    if sha256_json(f["holdout"]) != f["test_hash"]:
        raise ValueError("独立样例已变化。")
    return spec


def prepare(path, projects, project, role, draft, steps, cases, holdout):
    role = role.strip()
    if project not in projects or not role or len(role) > 60 or not draft:
        raise ValueError("请选择已注册项目、角色和草稿。")
    skill = draft["entry_id"]
    scope = _scope(project, role, skill)
    config = dict(
        project_id=project,
        role=role,
        skill=skill,
        scope=scope,
        runtime=recipe.VERSION,
        digest=sha256_json(draft["fields"]),
        steps=steps,
        cases=cases,
        holdout=holdout,
        test_hash=sha256_json(holdout),
    )
    key = "recipe:" + sha256_json(config)
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        spec = _spec(conn, config)
        n = recipe.evaluate(spec, steps, cases)
        extra = recipe.evaluate(spec, steps, holdout)
        test_inputs = {sha256_json(c["input"]) for c in holdout}
        if len(test_inputs) != extra or any(sha256_json(c["input"]) in test_inputs for c in cases):
            raise ValueError("独立验收输入不能重复或与开发样例重合。")
        if not current_entry(conn, FLOW, key):
            add_revision(
                conn,
                "evaluation",
                dict(
                    title=f"{role} · 独立样例验收",
                    status="通过",
                    project_id=project,
                    candidate=key,
                    sample_count=extra,
                    test_hash=config["test_hash"],
                    evaluator=recipe.VERSION,
                ),
                entry_id="eval:" + key,
            )
            add_revision(
                conn,
                FLOW,
                dict(config, title=f"{role} · {spec['title']}", status="待审批", passed=n),
                entry_id=key,
            )
    return key


def _valid(conn, row):
    f = row["fields"]
    if f["status"] != "已启用":
        raise PermissionError("流程未启用或已撤权。")
    return _spec(conn, f)


def authorize(path, row, *, confirmed=False):
    if confirmed is not True:
        raise PermissionError("请逐版确认项目、角色和步骤。")
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        current = require_entry(conn, FLOW, row["entry_id"])
        if current != row:
            raise ValueError("版本已变化，请刷新。")
        f = row["fields"]
        _check(conn, f)
        previous = None
        for other in current_entries(conn, [FLOW]):
            g = other["fields"]
            if g["scope"] == f["scope"] and g["status"] == "已启用":
                if current == other:
                    return
                previous = other["entry_id"]
                revise(conn, other, status="已替换")
        revise(conn, current, status="已启用", approved_at=utc_iso_z(), previous=previous)


def revoke(path, row):
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        if require_entry(conn, FLOW, row["entry_id"]) != row:
            raise ValueError("版本已变化，请刷新。")
        revise(conn, row, status="已撤销")


def enqueue(path, row, payload, *, due=0, request_id=None):
    if type(due) is not int or not 0 <= due <= 253402300799:
        raise ValueError("计划时间无效。")
    key = "job:" + sha256_json([row["entry_id"], row["revision"], request_id or uuid4().hex])
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        if require_entry(conn, FLOW, row["entry_id"]) != row:
            raise ValueError("版本已变化。")
        spec = _valid(conn, row)
        recipe.bounded(payload)
        recipe.contract(payload, spec["input_schema"])
        f = row["fields"]
        job = dict(
            title=f["title"],
            project_id=f["project_id"],
            flow=row["entry_id"],
            version=row["revision"],
            payload=payload,
            due=due,
        )
        existing = current_entry(conn, JOB, key)
        if existing:
            if sha256_json(job) != sha256_json({k: existing["fields"][k] for k in job}):
                raise ValueError("请求编号与已保存的任务冲突。")
            return key
        add_revision(conn, JOB, dict(job, status="排队中"), entry_id=key)
    return key


def cancel(path, row):
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        if require_entry(conn, JOB, row["entry_id"]) != row or row["fields"]["status"] != "排队中":
            raise ValueError("只能取消仍在排队的任务。")
        revise(conn, row, status="已取消")


def _rollback(conn, row, reason):
    f = row["fields"]
    restored = None
    if f.get("previous"):
        old = require_entry(conn, FLOW, f["previous"])
        prior = old["fields"]
        if prior["scope"] == f["scope"] and prior["status"] == "已替换":
            try:
                _check(conn, prior)
            except (ValueError, PermissionError):
                pass
            else:
                revise(conn, old, status="已启用", restored_at=utc_iso_z())
                restored = old["entry_id"]
    revise(conn, row, status="已回滚" if restored else "已暂停", reason=reason, restored=restored)
    return restored


def monitor(path, row, *, rollback=False):
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        if require_entry(conn, FLOW, row["entry_id"]) != row or row["fields"]["status"] != "已启用":
            raise ValueError("请选择当前已启用的版本。")
        if rollback:
            return _rollback(conn, row, "人工回滚")
        try:
            _check(conn, row["fields"])
        except (ValueError, PermissionError) as exc:
            return _rollback(conn, row, str(exc))
        return row["entry_id"]


def run_due(path, project):
    # One transaction per job. A crash rolls back to queued, including any partial output.
    if not project:
        raise ValueError("请先选择已注册项目。")
    require_write_allowed("本机工作流")
    with transaction(path) as conn:
        waiting = current_entries(
            conn, [JOB], project_id=project, status="排队中", due_before=int(time.time()), limit=1
        )
        if not waiting:
            return None
        row = waiting[0]
        job = row["fields"]
        try:
            flow = require_entry(conn, FLOW, job["flow"])
            if (
                flow["fields"]["status"] != "已启用"
                or flow["revision"] != job["version"]
                or flow["fields"]["project_id"] != project
            ):
                raise PermissionError("审批已变化，需重新提交。")
            try:
                spec = _check(conn, flow["fields"])
            except (ValueError, PermissionError) as exc:
                _rollback(conn, flow, str(exc))
                raise
            result = recipe.transform(spec, flow["fields"]["steps"], job["payload"])
        except (ValueError, PermissionError) as exc:
            revise(conn, row, status="已阻止", reason=str(exc))
        else:
            revise(conn, row, status="已完成", result=result, finished_at=utc_iso_z())
        return row["entry_id"]
