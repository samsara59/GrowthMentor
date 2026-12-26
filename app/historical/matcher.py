"""Transparent multi-dimensional historical trajectory matching."""
from __future__ import annotations

import re
from typing import Any

WEIGHTS = {
    "problem": 0.25,
    "stage": 0.15,
    "strengths": 0.25,
    "strategy": 0.20,
    "context": 0.15,
}

STOP_WORDS = {
    "以及", "这个", "那个", "一个", "我们", "你们", "他们", "自己", "现在", "目前",
    "因为", "所以", "但是", "如果", "如何", "怎么", "什么", "哪些", "进行", "通过",
    "the", "and", "for", "with", "from", "that", "this", "into", "their", "they",
}


def tokens(text: str) -> set[str]:
    text = str(text or "").casefold()
    english = re.findall(r"[a-z][a-z0-9_-]{1,}", text)
    chinese = re.findall(r"[\u4e00-\u9fff]+", text)
    result = set(english)
    for chunk in chinese:
        if len(chunk) == 1:
            result.add(chunk)
        else:
            result.update(chunk[i:i + 2] for i in range(len(chunk) - 1))
            result.add(chunk)
    return {item for item in result if item not in STOP_WORDS and len(item) > 1}


def similarity(left: str, right: str) -> float:
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _join(values: Any) -> str:
    if isinstance(values, (list, tuple, set)):
        return " ".join(str(item) for item in values)
    return str(values or "")


def evidence_confidence(claim: dict, sources: list[dict]) -> float:
    source_map = {item["source_id"]: item for item in sources}
    statuses = [source_map[source_id]["verification_status"] for source_id in claim["source_ids"]]
    verification = {"institutional": 1.0, "user_verified": 0.9,
                    "reference_only": 0.65, "unverified": 0.35}
    source_score = sum(verification[item] for item in statuses) / max(len(statuses), 1)
    level = {"documented": 1.0, "secondary": 0.75, "hypothesis": 0.35}[claim["evidence_level"]]
    return round(0.55 * source_score + 0.45 * level, 3)


def match_person(profile: dict, person: dict) -> dict:
    claims = person["trajectory"]
    sources = person["sources"]
    best = None
    for claim in claims:
        dimensions = {
            "problem": similarity(profile.get("problem", ""), claim["context"] + " " + _join(claim["strategies"])),
            "stage": similarity(profile.get("current_stage", ""), claim["stage"] + " " + claim["period"]),
            "strengths": similarity(_join(profile.get("strengths", [])), _join(claim["actions"]) + " " + _join(claim["strategies"])),
            "strategy": similarity(_join(profile.get("interests", [])) + " " + _join(profile.get("values", [])) + " " + _join(profile.get("goals", [])), _join(claim["strategies"])),
            "context": similarity(_join(profile.get("constraints", [])), claim["context"] + " " + _join(claim["constraints"])),
        }
        raw_score = sum(dimensions[key] * WEIGHTS[key] for key in WEIGHTS) * 100
        confidence = evidence_confidence(claim, sources)
        adjusted = raw_score * (0.65 + 0.35 * confidence)
        result = {
            "person_id": person["person_id"],
            "name": person["name"],
            "era": person["era"],
            "domains": person["domains"],
            "overview": person["overview"],
            "limitations": person["limitations"],
            "trajectory": claim,
            "dimensions": {key: round(value * 100, 2) for key, value in dimensions.items()},
            "raw_match_score": round(raw_score, 2),
            "evidence_confidence": confidence,
            "match_score": round(adjusted, 2),
            "score_interpretation": "启发式匹配分数，不是人格相似度、成功概率或统计置信区间",
            "sources": [source for source in sources if source["source_id"] in claim["source_ids"]],
        }
        if best is None or result["match_score"] > best["match_score"]:
            best = result
    return best


def rank_people(profile: dict, people: list[dict], limit: int = 10) -> list[dict]:
    if not isinstance(profile, dict) or not str(profile.get("problem", "")).strip():
        raise ValueError("个人画像必须包含当前问题 problem")
    if not 1 <= limit <= 30:
        raise ValueError("limit 必须为 1-30")
    ranked = [match_person(profile, person) for person in people]
    return sorted(ranked, key=lambda item: (item["match_score"], item["evidence_confidence"]), reverse=True)[:limit]
