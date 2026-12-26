"""Contracts and validation for the historical mentor knowledge base."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

SCHEMA_VERSION = 1
PERSON_FIELDS = {"person_id", "name", "era", "domains", "overview", "limitations", "sources", "trajectory"}
SOURCE_FIELDS = {"source_id", "title", "publisher", "url", "source_type", "verification_status", "locator", "notes"}
CLAIM_FIELDS = {"claim_id", "stage", "period", "context", "actions", "outcomes", "strategies", "constraints", "source_ids", "evidence_level"}
VERIFICATION_STATES = {"unverified", "reference_only", "user_verified", "institutional"}
EVIDENCE_LEVELS = {"documented", "secondary", "hypothesis"}


def _text(value: Any, label: str, maximum: int, *, minimum: int = 0) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} 必须是字符串")
    value = value.strip()
    if not minimum <= len(value) <= maximum or "\x00" in value:
        raise ValueError(f"{label} 长度必须为 {minimum}-{maximum}")
    return value


def _string_list(value: Any, label: str, *, maximum_items: int = 30, maximum_length: int = 240,
                 minimum_items: int = 0) -> list[str]:
    if not isinstance(value, list) or not minimum_items <= len(value) <= maximum_items:
        raise ValueError(f"{label} 必须是 {minimum_items}-{maximum_items} 项列表")
    result = []
    for item in value:
        result.append(_text(item, label + " 项", maximum_length, minimum=1))
    return list(dict.fromkeys(result))


def validate_person(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("人物记录必须是 JSON 对象")
    missing = PERSON_FIELDS - set(raw)
    if missing:
        raise ValueError("人物记录缺少字段：" + ", ".join(sorted(missing)))
    person = {
        "person_id": _text(raw["person_id"], "person_id", 80, minimum=2),
        "name": _text(raw["name"], "人物姓名", 120, minimum=1),
        "era": _text(raw["era"], "时代", 120),
        "domains": _string_list(raw["domains"], "domains", maximum_items=20, minimum_items=1),
        "overview": _text(raw["overview"], "人物概述", 3000, minimum=10),
        "limitations": _string_list(raw["limitations"], "limitations", maximum_items=20),
    }
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,80}", person["person_id"]):
        raise ValueError("person_id 只允许字母、数字、下划线和连字符")

    sources = []
    source_ids = set()
    for source_raw in raw["sources"]:
        if not isinstance(source_raw, dict) or SOURCE_FIELDS - set(source_raw):
            raise ValueError("史料来源字段不完整")
        source = {
            "source_id": _text(source_raw["source_id"], "source_id", 80, minimum=2),
            "title": _text(source_raw["title"], "来源标题", 300, minimum=3),
            "publisher": _text(source_raw["publisher"], "出版方", 200, minimum=2),
            "url": _text(source_raw["url"], "来源 URL", 1200, minimum=8),
            "source_type": _text(source_raw["source_type"], "来源类型", 80, minimum=2),
            "verification_status": source_raw["verification_status"],
            "locator": _text(source_raw["locator"], "出处定位", 500),
            "notes": _text(source_raw["notes"], "来源说明", 1200),
        }
        parsed = urlparse(source["url"])
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("史料 URL 必须使用 HTTPS")
        if source["verification_status"] not in VERIFICATION_STATES:
            raise ValueError("verification_status 无效")
        if source["source_id"] in source_ids:
            raise ValueError("同一人物的 source_id 不能重复")
        source_ids.add(source["source_id"])
        sources.append(source)
    if not sources:
        raise ValueError("每个人物至少需要一个可追溯史料来源")

    trajectory = []
    claim_ids = set()
    for claim_raw in raw["trajectory"]:
        if not isinstance(claim_raw, dict) or CLAIM_FIELDS - set(claim_raw):
            raise ValueError("成长轨迹记录字段不完整")
        claim = {
            "claim_id": _text(claim_raw["claim_id"], "claim_id", 80, minimum=2),
            "stage": _text(claim_raw["stage"], "成长阶段", 160, minimum=2),
            "period": _text(claim_raw["period"], "时间范围", 120),
            "context": _text(claim_raw["context"], "历史条件", 1500, minimum=5),
            "actions": _string_list(claim_raw["actions"], "actions", maximum_items=20, minimum_items=1),
            "outcomes": _string_list(claim_raw["outcomes"], "outcomes", maximum_items=20),
            "strategies": _string_list(claim_raw["strategies"], "strategies", maximum_items=20, minimum_items=1),
            "constraints": _string_list(claim_raw["constraints"], "constraints", maximum_items=20),
            "source_ids": _string_list(claim_raw["source_ids"], "source_ids", maximum_items=20, minimum_items=1),
            "evidence_level": claim_raw["evidence_level"],
        }
        if claim["evidence_level"] not in EVIDENCE_LEVELS:
            raise ValueError("evidence_level 无效")
        if claim["claim_id"] in claim_ids:
            raise ValueError("同一人物的 claim_id 不能重复")
        if not set(claim["source_ids"]).issubset(source_ids):
            raise ValueError("成长轨迹引用了不存在的史料 source_id")
        claim_ids.add(claim["claim_id"])
        trajectory.append(claim)
    if not trajectory:
        raise ValueError("每个人物至少需要一条有史料来源的成长轨迹")
    person["sources"] = sources
    person["trajectory"] = trajectory
    return person


def validate_dataset(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("人物资料库必须包含 schema_version=1")
    people = payload.get("people")
    if not isinstance(people, list) or not 1 <= len(people) <= 500:
        raise ValueError("people 必须是 1-500 项列表")
    result = [validate_person(item) for item in people]
    ids = [item["person_id"] for item in result]
    if len(ids) != len(set(ids)):
        raise ValueError("人物 person_id 不能重复")
    source_ids = [source["source_id"] for person in result for source in person["sources"]]
    claim_ids = [claim["claim_id"] for person in result for claim in person["trajectory"]]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("整个资料库中的 source_id 必须全局唯一")
    if len(claim_ids) != len(set(claim_ids)):
        raise ValueError("整个资料库中的 claim_id 必须全局唯一")
    return result
