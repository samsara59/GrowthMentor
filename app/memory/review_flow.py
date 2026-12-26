"""Built-in read-only project review. The interpreter only selects allowed fields."""

from __future__ import annotations

from dataclasses import asdict

from app.core.value_codec import sha256_json
from app.memory.workspace_records import (
    transaction,
    add_revision,
    current_entries,
    require_entry as _get,
    revise as _revise,
)
from app.memory.project_items import item_fields, ITEMS
from growthmentor.domain.entities import EvaluationGate, SkillManifest
from growthmentor.application.services.skill_registry import SkillRegistryValidator
from growthmentor.application.services.rsi_state_machine import release_gate

VERSION = "project-review.1"
CHECKS = "review-cases.1"
SOURCES = ("work_item", "milestone", "risk", "decision")


def _select(rows, project, kinds):
    return [
        {
            "id": r["entry_id"],
            "revision": r["revision"],
            "kind": r["kind"],
            "title": r["fields"]["title"],
            "status": r["fields"]["status"],
        }
        for r in rows
        if r["state"] == "active" and r["kind"] in kinds and r["fields"]["project_id"] == project
    ]


def _evaluate(kinds):
    """Fixed examples with expected IDs, disjoint from live inputs."""
    cases = []
    for kind in SOURCES:
        samples = [
            dict(
                entry_id=str(i),
                revision=1,
                kind=kind,
                state=state,
                fields=dict(project_id=pid, title="case", status="open", description="private"),
            )
            for i, (state, pid) in enumerate((("active", "a"), ("active", "b"), ("withdrawn", "a")))
        ]
        result = _select(samples, "a", kinds)
        expected = (
            [dict(id="0", revision=1, kind=kind, title="case", status="open")]
            if kind in kinds
            else []
        )
        cases.append(result == expected)
    return EvaluationGate(
        passed=all(cases),
        regression_detected=not all(cases),
        lineage_complete=True,
        permissions_ok=True,
        sample_count=len(cases),
        evaluator_version=CHECKS,
        metrics={"passed": sum(cases)},
    )


def _manifest(kinds):
    """Restrict generated specs to this interpreter. Free-form drafts cannot become executable."""
    spec = SkillManifest(
        skill_id="builtin:" + sha256_json([VERSION, CHECKS, kinds]),
        version=VERSION,
        name_zh="项目复盘 · " + "、".join(ITEMS[k][0] for k in kinds),
        description="仅整理当前授权项目的本机事项。禁止访问原始文件和外部服务。",
        input_schema={"type": "object", "required": ["project_id"], "sources": kinds},
        output_schema={
            "type": "array",
            "items": {"type": "object", "required": ["id", "kind", "revision", "title", "status"]},
        },
        permissions=(),
        quality_gates=("按项目隔离", "撤回后排除", "字段白名单"),
        evaluation_cases=tuple(f"{CHECKS}:{kind}" for kind in SOURCES),
        release_state="tested",
    )
    SkillRegistryValidator().validate(spec)
    return spec


def evaluate(path, projects, project, operator, kinds):
    operator = operator.strip()
    if (
        not operator
        or len(operator) > 60
        or project not in projects
        or not kinds
        or set(kinds) - set(SOURCES)
    ):
        raise ValueError("请选择已注册项目、执行角色和允许读取的事项。")
    kinds = [k for k in SOURCES if k in kinds]
    spec = dict(
        project_id=project, operator=operator, kinds=kinds, implementation=VERSION, evaluator=CHECKS
    )
    fingerprint = sha256_json(spec)
    key = "flow:" + fingerprint
    gate = _evaluate(kinds)
    manifest = _manifest(kinds)
    with transaction(path) as conn:
        if release_gate(gate):
            add_revision(
                conn,
                "builtin_skill",
                dict(asdict(manifest), title=manifest.name_zh, status="tested"),
                entry_id=manifest.skill_id,
            )
        agent = "operator:" + sha256_json([project, operator])
        add_revision(
            conn,
            "agent",
            dict(title=operator, project_id=project, status="本机复盘角色"),
            entry_id=agent,
        )
        add_revision(
            conn,
            "workflow",
            dict(
                spec,
                title="项目复盘 · " + operator,
                agent_id=agent,
                skill_id=manifest.skill_id,
                status="内置只读流程",
                version=fingerprint,
            ),
            entry_id=key,
        )
        add_revision(
            conn,
            "evaluation",
            dict(
                title="项目复盘 · " + operator,
                project_id=project,
                flow=key,
                version=fingerprint,
                gate=asdict(gate),
                skill_id=manifest.skill_id,
                status="通过" if release_gate(gate) else "未通过",
            ),
            entry_id="evaluation:" + key,
        )
    return key


def _checked(conn, key):
    f = _get(conn, "workflow", key)["fields"]
    evaluation = _get(conn, "evaluation", "evaluation:" + key)["fields"]
    identity = {k: f[k] for k in ("project_id", "operator", "kinds", "implementation", "evaluator")}
    if (
        not f["kinds"]
        or set(f["kinds"]) - set(SOURCES)
        or f["implementation"] != VERSION
        or f["evaluator"] != CHECKS
        or key != "flow:" + sha256_json(identity)
        or f["version"] != evaluation["version"]
        or evaluation["flow"] != key
        or evaluation["gate"] != asdict(_evaluate(f["kinds"]))
        or not release_gate(EvaluationGate(**evaluation["gate"]))
    ):
        raise ValueError("评测不通过或版本已变化，请重新评测。")
    manifest = _manifest(f["kinds"])
    stored = _get(conn, "builtin_skill", manifest.skill_id)["fields"]
    if (
        stored.get("status") != "tested"
        or f["skill_id"] != manifest.skill_id
        or evaluation["skill_id"] != manifest.skill_id
        or f["agent_id"] != "operator:" + sha256_json([f["project_id"], f["operator"]])
        or sha256_json({k: stored.get(k) for k in asdict(manifest)})
        != sha256_json(asdict(manifest))
    ):
        raise ValueError("授权所需的能力规格或角色发生了变化。")
    return f


def authorize(path, key, enable, *, confirmed=False):
    """One approved revision per project/role. Selecting an earlier tested revision rolls back."""
    if not confirmed:
        raise PermissionError("请明确确认本机授权变更。")
    with transaction(path) as conn:
        f = _checked(conn, key) if enable else _get(conn, "workflow", key)["fields"]
        grant_id = "grant:" + f["agent_id"]
        old = next(
            (r for r in current_entries(conn, ["agent_skill_grant"]) if r["entry_id"] == grant_id),
            None,
        )
        if not enable and (not old or old["fields"]["flow"] != key):
            raise ValueError("该版本未获当前授权。")
        fields = dict(
            title=f["operator"] + " · 项目复盘",
            project_id=f["project_id"],
            agent_id=f["agent_id"],
            flow=key,
            skill_id=f["skill_id"],
            allowed=enable,
            status="已授权" if enable else "已撤权",
        )
        return add_revision(
            conn,
            "agent_skill_grant",
            fields,
            entry_id=grant_id,
            revision=(old or {}).get("revision", 0),
        )


def _permitted(conn, key):
    f = _checked(conn, key)
    grant = _get(conn, "agent_skill_grant", "grant:" + f["agent_id"])
    g = grant["fields"]
    if (
        not g["allowed"]
        or g["flow"] != key
        or g["project_id"] != f["project_id"]
        or g["skill_id"] != f["skill_id"]
        or g["agent_id"] != f["agent_id"]
    ):
        raise PermissionError("该角色未获当前版本的授权。")
    return f, grant["revision"]


def _snapshot(conn, spec):
    project = spec["project_id"]
    records = current_entries(conn, spec["kinds"], project_id=project)
    rows = _select(records, project, spec["kinds"])
    if not rows:
        raise ValueError("缺少可引用的项目事项。请先记录任务、里程碑、风险或决策。")
    return rows


def run(path, key):
    with transaction(path) as conn:
        spec, grant = _permitted(conn, key)
        rows = _snapshot(conn, spec)
        fingerprint = sha256_json([key, grant, rows])
        rid = "review:" + fingerprint
        text = "\n".join(
            f"{ITEMS[r['kind']][0]} · {r['title']} · {r['status']}  [{r['id']} v{r['revision']}]"
            for r in rows
        )
        fields = dict(
            title="项目复盘 · " + spec["operator"],
            description=text,
            status="待验收",
            flow=key,
            project_id=spec["project_id"],
            grant_revision=grant,
            inputs=rows,
            trace=["检查授权", "筛选本机事项", "生成只读摘要"],
            model_calls=0,
        )
        existing = next(
            (r for r in current_entries(conn, ["workflow_run"]) if r["entry_id"] == rid), None
        )
        if existing:
            return rid
        return add_revision(conn, "workflow_run", fields, entry_id=rid)


def review(path, rid, accept, reason):
    if not reason.strip():
        raise ValueError("请填写验收意见。")
    with transaction(path) as conn:
        row = _get(conn, "workflow_run", rid)
        f = row["fields"]
        if f["status"] != "待验收":
            raise ValueError("已处理，不能重复验收。")
        if accept:
            spec, grant = _permitted(conn, f["flow"])
            inputs = _snapshot(conn, spec)
            if (
                spec["project_id"] != f["project_id"]
                or grant != f["grant_revision"]
                or inputs != f["inputs"]
                or rid != "review:" + sha256_json([f["flow"], grant, inputs])
            ):
                raise ValueError("授权或来源已变化，须重新生成。")
            values = dict(
                title=f["title"],
                status="已验收",
                description=f["description"],
                reference=rid,
                project_id=f["project_id"],
                owner=spec["operator"],
            )
            fields = item_fields({f["project_id"]}, "deliverable", values)
            add_revision(conn, "deliverable", fields, entry_id="delivery:" + rid)
        _revise(conn, row, status="已验收" if accept else "已退回", feedback=reason.strip())
