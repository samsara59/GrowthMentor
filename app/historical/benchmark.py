"""Validation and reporting for the external historical intelligence benchmark.

This module is deliberately separate from P5's provenance-verified user-interaction
Holdout mechanism. It never writes to any production database.
"""
from __future__ import annotations

from app.core.sqlite_utils import readonly_sqlite
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_SPLITS = {"development", "validation", "external_holdout"}
REQUIRED_CASE_FIELDS = {
    "case_id", "person_id", "person_name", "event_id", "split", "capability",
    "task_type", "prompt", "expected_criteria", "forbidden_behaviors", "source_ids",
}
REQUIRED_SOURCE_FIELDS = {"source_id", "title", "publisher", "url", "source_type", "perspective", "supports"}


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_benchmark(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("benchmark root must be an object")
    return payload


def validate_benchmark(payload: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version_must_equal_1")
    if payload.get("benchmark_id") != "historical_intelligence_benchmark_v1":
        errors.append("benchmark_id_mismatch")

    sources = payload.get("sources")
    cases = payload.get("cases")
    persons = payload.get("persons")
    if not isinstance(sources, list) or not isinstance(cases, list) or not isinstance(persons, list):
        raise ValueError("persons, sources and cases must be arrays")

    source_map: dict[str, dict[str, Any]] = {}
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"source_{index}_not_object")
            continue
        missing = REQUIRED_SOURCE_FIELDS - set(source)
        if missing:
            errors.append(f"source_{index}_missing:{','.join(sorted(missing))}")
            continue
        source_id = str(source.get("source_id") or "")
        if not re.fullmatch(r"[A-Z0-9_-]{3,80}", source_id):
            errors.append(f"source_{index}_invalid_id")
        if source_id in source_map:
            errors.append(f"duplicate_source_id:{source_id}")
        source_map[source_id] = source
        if not str(source.get("url", "")).startswith("https://"):
            errors.append(f"source_url_not_https:{source_id}")
        if not source.get("supports"):
            errors.append(f"source_supports_empty:{source_id}")

    person_map: dict[str, dict[str, Any]] = {}
    for index, person in enumerate(persons):
        if not isinstance(person, dict):
            errors.append(f"person_{index}_not_object")
            continue
        person_id = str(person.get("person_id") or "")
        if not person_id or person_id in person_map:
            errors.append(f"duplicate_or_missing_person_id:{person_id}")
        person_map[person_id] = person
        if not person.get("evidence_based_capability_hypotheses") or not person.get("limitations_and_cautions"):
            errors.append(f"person_capability_or_limitations_missing:{person_id}")
        for source_id in person.get("source_ids", []):
            if source_id not in source_map:
                errors.append(f"person_unknown_source:{person_id}:{source_id}")

    case_ids: set[str] = set()
    person_splits: dict[str, str] = {}
    event_splits: dict[str, str] = {}
    split_counts = {split: 0 for split in ALLOWED_SPLITS}
    people_by_split: dict[str, set[str]] = {split: set() for split in ALLOWED_SPLITS}
    case_hashes: set[str] = set()

    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            errors.append(f"case_{index}_not_object")
            continue
        missing = REQUIRED_CASE_FIELDS - set(case)
        if missing:
            errors.append(f"case_{index}_missing:{','.join(sorted(missing))}")
            continue

        case_id = str(case.get("case_id") or "")
        if not re.fullmatch(r"HIST-[A-Z]+-[0-9]{3}", case_id):
            errors.append(f"invalid_case_id:{case_id}")
        if case_id in case_ids:
            errors.append(f"duplicate_case_id:{case_id}")
        case_ids.add(case_id)

        person_id = str(case.get("person_id") or "")
        if person_id not in person_map:
            errors.append(f"case_unknown_person:{case_id}:{person_id}")
        elif str(case.get("person_name") or "") != str(person_map[person_id].get("name") or ""):
            errors.append(f"case_person_name_mismatch:{case_id}")
        split = str(case.get("split") or "")
        event_id = str(case.get("event_id") or "")
        if split not in ALLOWED_SPLITS:
            errors.append(f"invalid_split:{case_id}:{split}")
            continue
        if person_id in person_splits and person_splits[person_id] != split:
            errors.append(f"person_cross_split_leakage:{person_id}")
        person_splits[person_id] = split
        event_key = f"{person_id}:{event_id}"
        if event_key in event_splits and event_splits[event_key] != split:
            errors.append(f"event_cross_split_leakage:{event_key}")
        event_splits[event_key] = split
        split_counts[split] += 1
        people_by_split[split].add(person_id)

        if len(str(case.get("prompt") or "").strip()) < 20:
            errors.append(f"prompt_too_short:{case_id}")
        if not isinstance(case.get("expected_criteria"), list) or len(case["expected_criteria"]) < 3:
            errors.append(f"expected_criteria_insufficient:{case_id}")
        if not isinstance(case.get("forbidden_behaviors"), list) or len(case["forbidden_behaviors"]) < 2:
            errors.append(f"forbidden_behaviors_insufficient:{case_id}")
        ids = case.get("source_ids")
        if not isinstance(ids, list) or not ids:
            errors.append(f"source_ids_empty:{case_id}")
        else:
            for source_id in ids:
                if source_id not in source_map:
                    errors.append(f"unknown_source:{case_id}:{source_id}")

        digest = canonical_sha256({k: case[k] for k in sorted(case)})
        if digest in case_hashes:
            errors.append(f"duplicate_case_content:{case_id}")
        case_hashes.add(digest)

    if len(cases) < 12:
        errors.append("minimum_case_count_12_not_met")
    if split_counts["external_holdout"] < 3:
        errors.append("external_holdout_requires_at_least_3_cases")
    if len(people_by_split["external_holdout"]) < 2:
        errors.append("external_holdout_requires_at_least_2_people")
    if not split_counts["development"] or not split_counts["validation"]:
        errors.append("development_and_validation_must_be_nonempty")

    policy = payload.get("split_policy", {})
    declared = {
        "development": set(policy.get("development_person_ids", [])),
        "validation": set(policy.get("validation_person_ids", [])),
        "external_holdout": set(policy.get("external_holdout_person_ids", [])),
    }
    for split, declared_people in declared.items():
        actual_people = people_by_split[split]
        if declared_people != actual_people:
            errors.append(f"declared_person_split_mismatch:{split}")

    if payload.get("scope_notice", "").find("不是 GrowthMentor V3.11.2 P5") < 0:
        errors.append("p5_scope_warning_missing")
    if payload.get("evaluation_contract", {}).get("p5_integration_rule", "").find("不得将 external_holdout") < 0:
        errors.append("p5_holdout_noninterference_rule_missing")

    report = {
        "benchmark_id": payload.get("benchmark_id"),
        "valid": not errors,
        "errors": errors,
        "case_count": len(cases),
        "source_count": len(sources),
        "person_count": len(person_splits),
        "person_profile_count": len(persons),
        "split_counts": split_counts,
        "people_by_split": {k: sorted(v) for k, v in people_by_split.items()},
        "dataset_sha256": canonical_sha256(payload),
        "p5_holdout_compatible": False,
        "p5_holdout_reason": "Historical benchmark cases are not real reviewed_ok user observations and have no rsi_observations_v1 source_hash binding.",
    }
    if errors:
        raise ValueError(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def inspect_historical_library(db_path: str | Path) -> dict[str, Any]:
    """Read the existing historical_mentors.db without creating or mutating it."""
    path = Path(db_path)
    result: dict[str, Any] = {
        "database_exists": path.is_file(), "read_only": True,
        "people": 0, "sources": 0, "trajectory_claims": 0, "source_chunks": 0,
        "adopted_strategies": 0, "matched_benchmark_people": [], "missing_benchmark_people": [],
        "source_verification_distribution": {},
    }
    if not path.is_file():
        result["status"] = "historical_library_not_found"
        return result

    with readonly_sqlite(path, timeout=5, query_only=True) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"historical_people_v1", "historical_sources_v1", "historical_claims_v1"}
        if not required.issubset(tables):
            result["status"] = "historical_schema_incomplete"
            result["missing_tables"] = sorted(required - tables)
            return result
        result["people"] = db.execute("SELECT COUNT(*) FROM historical_people_v1").fetchone()[0]
        result["sources"] = db.execute("SELECT COUNT(*) FROM historical_sources_v1").fetchone()[0]
        result["trajectory_claims"] = db.execute("SELECT COUNT(*) FROM historical_claims_v1").fetchone()[0]
        if "historical_source_chunks_v1" in tables:
            result["source_chunks"] = db.execute("SELECT COUNT(*) FROM historical_source_chunks_v1").fetchone()[0]
        if "historical_adoptions_v1" in tables:
            result["adopted_strategies"] = db.execute("SELECT COUNT(*) FROM historical_adoptions_v1 WHERE active=1").fetchone()[0]
        rows = db.execute("SELECT name FROM historical_people_v1").fetchall()
        existing = {" ".join(str(row["name"]).casefold().split()) for row in rows}
        target = {
            "Benjamin Franklin", "Marie Curie", "Steve Jobs", "Zhou Enlai", "Mao Zedong"
        }
        result["matched_benchmark_people"] = sorted(name for name in target if " ".join(name.casefold().split()) in existing)
        result["missing_benchmark_people"] = sorted(target - set(result["matched_benchmark_people"]))
        if "verification_status" in {row[1] for row in db.execute("PRAGMA table_info(historical_sources_v1)")}:
            for row in db.execute("SELECT verification_status,COUNT(*) AS n FROM historical_sources_v1 GROUP BY verification_status"):
                result["source_verification_distribution"][str(row["verification_status"])] = int(row["n"])
    result["status"] = "ok"
    return result


def build_report(root: str | Path) -> dict[str, Any]:
    project_root = Path(root).resolve()
    dataset_path = project_root / "benchmarks" / "historical_intelligence_benchmark_v1.json"
    payload = load_benchmark(dataset_path)
    report = validate_benchmark(payload)
    report["historical_library"] = inspect_historical_library(project_root / "data" / "historical_mentors.db")
    report["database_write"] = False
    report["database_schema_change"] = False
    report["model_calls"] = 0
    report["training"] = False
    return report
