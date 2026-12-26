"""Local draft metadata only. No package installation, runtime permission or release."""

from dataclasses import asdict
import json
from uuid import uuid4

from growthmentor.application.services.skill_registry import SkillRegistryValidator
from growthmentor.domain.entities import SkillManifest
from app.memory.workspace_records import append_entry


def save_draft(path, values, previous=None):
    def schema(key):
        try:
            data = json.loads(values[key])
        except ValueError as exc:
            raise ValueError("请填写 JSON 格式的输入和输出契约。") from exc
        if not isinstance(data, dict) or not data:
            raise ValueError("契约必须是非空 JSON 对象。")
        return data

    def terms(key):
        return tuple(
            dict.fromkeys(x.strip() for x in values[key].replace("，", ",").split(",") if x.strip())
        )

    if previous and previous["kind"] != "skill":
        raise ValueError("请选择 Skill 草稿。")
    sid = previous["fields"]["skill_id"] if previous else "skill_" + uuid4().hex
    version = (previous or {}).get("revision", 0)
    draft = SkillManifest(
        skill_id=sid,
        version=f"0.1.0-draft.{version + 1}",
        name_zh=values["name"].strip(),
        description=values["summary"].strip(),
        input_schema=schema("input_schema"),
        output_schema=schema("output_schema"),
        permissions=terms("permissions"),
        quality_gates=terms("quality_gates"),
        evaluation_cases=terms("evaluation_cases"),
    )
    SkillRegistryValidator().validate(draft)
    payload = json.loads(json.dumps(asdict(draft)))
    if previous and all(
        previous["fields"].get(k) == v for k, v in payload.items() if k != "version"
    ):
        return previous["entry_id"]
    return append_entry(
        path,
        "skill",
        dict(payload, title=draft.name_zh, status="draft"),
        entry_id=sid,
        revision=version,
    )
