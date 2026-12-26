"""Bounded JSON transformations. No expression language, imports or external calls."""

from __future__ import annotations

import json
from app.core.value_codec import strict_canonical_json

VERSION = "json-recipe.1"


def bounded(value):
    try:
        raw = json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
    except (TypeError, RecursionError, ValueError) as exc:
        raise ValueError("请使用有限数值和有效的 JSON。") from exc
    if len(raw) > 65536:
        raise ValueError("单份数据不能超过 64 KiB。")

    def visit(v, depth=0):
        if depth > 12:
            raise ValueError("数据嵌套过深。")
        if isinstance(v, (list, dict)):
            for child in v.values() if isinstance(v, dict) else v:
                visit(child, depth + 1)

    visit(value)


def contract(value, schema):
    """Reject unrecognised keywords rather than silently bypass constraints."""
    types = {
        "object": (dict,),
        "array": (list,),
        "string": (str,),
        "number": (int, float),
        "integer": (int,),
        "boolean": (bool,),
        "null": (type(None),),
    }
    if not isinstance(schema, dict) or str(schema.get("type")) not in types:
        raise ValueError("契约需要明确 JSON 类型。")
    kind = str(schema["type"])
    if type(value) not in types[kind]:
        raise ValueError("字段类型与契约不符。")
    allowed = {"type", "description", "title"}
    if kind == "object":
        allowed.update(("properties", "required", "additionalProperties"))
        props, required = schema.get("properties", {}), schema.get("required", [])
        if (
            not isinstance(props, dict)
            or not isinstance(required, list)
            or not all(isinstance(k, str) and k in value for k in required)
        ):
            raise ValueError("请核对必填字段。")
        extra = schema.get("additionalProperties", True)
        if not isinstance(extra, bool) or (not extra and value.keys() - props.keys()):
            raise ValueError("契约不允许额外字段。")
        for k in props.keys() & value.keys():
            contract(value[k], props[k])
    if kind == "array" and "items" in schema:
        allowed.add("items")
        for child in value:
            contract(child, schema["items"])
    if schema.keys() - allowed:
        raise ValueError("本机流程暂不支持该契约约束。")


def transform(spec, steps, payload):
    bounded(payload)
    bounded(steps)
    if spec["permissions"]:
        raise PermissionError("本机流程仅接受无需额外权限的草稿。")
    if not isinstance(payload, dict) or not isinstance(steps, list) or not 1 <= len(steps) <= 16:
        raise ValueError("需要一个输入对象和 1 至 16 个步骤。")
    contract(payload, spec["input_schema"])
    result = payload.copy()
    for step in steps:
        if (
            not isinstance(step, list)
            or len(step) != 3
            or not all(isinstance(v, str) and 0 < len(v) <= 80 for v in step)
        ):
            raise ValueError("每步需要操作名、来源字段和目标字段。")
        op, source, target = step
        if source not in result:
            raise ValueError("来源字段不存在。")
        x = result[source]
        if op == "trim" and isinstance(x, str):
            x = x.strip()
        elif op == "lines" and isinstance(x, str):
            x = [s.strip() for s in x.splitlines() if s.strip()]
        elif op == "unique" and isinstance(x, list):
            x = list({strict_canonical_json(v): v for v in x}.values())
        elif op == "count" and isinstance(x, (str, list, dict)):
            x = len(x)
        elif op == "join" and isinstance(x, list) and all(isinstance(v, str) for v in x):
            x = "\n".join(x)
        elif op == "rename":
            del result[source]
        elif op == "select":
            result = {}
        else:
            raise ValueError("操作未开放或字段类型不匹配。")
        result[target] = x
        bounded(result)
    contract(result, spec["output_schema"])
    return result


def evaluate(spec, steps, cases):
    bounded(cases)
    if not isinstance(cases, list) or not 1 <= len(cases) <= 20:
        raise ValueError("请输入 1 至 20 组验收样例。")
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict) or set(case) != {"input", "expected"}:
            raise ValueError("每个样例需要 input 和 expected。")
        result = transform(spec, steps, case["input"])
        if strict_canonical_json(result) != strict_canonical_json(case["expected"]):
            raise ValueError(f"第 {index} 组结果未达到预期。")
    return len(cases)
