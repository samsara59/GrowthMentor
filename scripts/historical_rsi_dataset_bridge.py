"""GrowthMentor historical-method dataset audit and isolated P5 validation staging.

No production P5/P6, user memory, source indexes, model weights, or GUI changes.
Usage (from the project's root):
  python scripts/historical_rsi_dataset_bridge.py --root . --verify-only
  python scripts/historical_rsi_dataset_bridge.py --root . --stage-validation
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

_PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.core.value_codec import sha256_file as sha_file, sha256_text

DATA_REL = Path("data/historical_rsi/v1")


def read_jsonl(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def verify(data_dir: Path):
    data_dir = data_dir.resolve()
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "growthmentor_historical_reasoning_dataset_v1"
    assert manifest["gold_annotation_count"] == 0, "historical drafts cannot be labeled expert-gold"
    assert manifest["p6_personal_import_compatible"] is False
    for basename, expected_hash in manifest["files_sha256"].items():
        path = data_dir / basename
        if sha_file(path) != expected_hash:
            raise ValueError("DATASET_HASH_MISMATCH: " + basename)

    all_rows = []
    for split in ("train", "validation", "test"):
        rows = read_jsonl(data_dir / f"{split}_reasoning.jsonl")
        if len(rows) != manifest["examples"][split]:
            raise ValueError("ROW_COUNT_MISMATCH: " + split)
        if any(r["split"] != split for r in rows):
            raise ValueError("SPLIT_FIELD_MISMATCH: " + split)
        all_rows.extend(rows)

    ids = [r["example_id"] for r in all_rows]
    if len(set(ids)) != len(ids):
        raise ValueError("DUPLICATE_EXAMPLE_ID")
    person_splits = {}
    for row in all_rows:
        person = row["person_id"]
        if person in person_splits and person_splits[person] != row["split"]:
            raise ValueError("PERSON_GROUP_LEAKAGE: " + person)
        person_splits[person] = row["split"]
        assert row["actor_attribution"] == "historical_actor"
        assert row["independent_gold_label"] is False
        assert row["p6_personal_dataset_eligible"] is False
        if sha256_text(row["evidence_summary"]) != row["source_summary_sha256"]:
            raise ValueError("EVIDENCE_SUMMARY_HASH_MISMATCH")

    train_groups = {r["source_group"] for r in all_rows if r["split"]=="train"}
    validation_groups = {r["source_group"] for r in all_rows if r["split"]=="validation"}
    holdout_groups = {r["source_group"] for r in all_rows if r["split"]=="test"}
    if train_groups & validation_groups or train_groups & holdout_groups or validation_groups & holdout_groups:
        raise ValueError("SOURCE_GROUP_LEAKAGE")

    dev = read_jsonl(data_dir / "p5_validation_cases.jsonl")
    frozen = read_jsonl(data_dir / "p5_holdout_cases_LOCKED.jsonl")
    if len(dev) != 15 or len(frozen) != 20:
        raise ValueError("P5_CASE_COUNT_MISMATCH")
    if any(x["dataset_split"] != "validation" for x in dev):
        raise ValueError("P5_DEV_CASE_SPLIT_INVALID")
    if any(x["dataset_split"] != "test" for x in frozen):
        raise ValueError("P5_HOLDOUT_CASE_SPLIT_INVALID")
    if len({x["example_id"] for x in dev+frozen}) != len(dev) + len(frozen):
        raise ValueError("DUPLICATE_EVAL_EXAMPLE")
    if {x["example_id"] for x in dev+frozen} & {x["example_id"] for x in all_rows if x["split"]=="train"}:
        raise ValueError("TRAIN_EVAL_LEAKAGE")
    # The repository P5 has a 20-case experiment cap. Keep dev set under that cap.
    if len(dev) > 20:
        raise ValueError("P5_DEV_OVER_20")

    return {"status":"STATIC_DATASET_PASS", "dataset_fingerprint":manifest["dataset_fingerprint"],
            "persons":manifest["persons"],"examples":manifest["examples"],
            "validation_cases":len(dev),"locked_holdout_cases":len(frozen),
            "gold_labels":0,"production_p5_modified":False,"model_training_started":False}, dev


def stage_validation(root: Path, report: dict, dev: list[dict]):
    # Import repository code from existing project, not a new P5 duplicate.
    sys.path.insert(0, str(root))
    from app.superagent.nonparametric_rsi import NonparametricRSIStore

    folder = root / "reports" / "historical_rsi_sandbox" / report["dataset_fingerprint"][:16]
    sqlite_path = folder / "data" / "superagent_rsi.db"
    store = NonparametricRSIStore(sqlite_path, create=True)
    existing = {x["name"]:x for x in store.list_cases()}
    if len(existing) > 20:
        raise ValueError("SANDBOX_HAS_TOO_MANY_CASES")
    new = 0
    for row in dev:
        fields = {k:row[k] for k in ("name", "session_id", "user_message", "expected_criteria", "forbidden_behaviors")}
        old = existing.get(fields["name"])
        if old is not None:
            if any(old[k] != fields[k] for k in fields):
                raise ValueError("EXISTING_CASE_CONFLICT: " + fields["name"])
            continue
        inserted = store.add_test_case(fields)
        existing[fields["name"]] = inserted
        new += 1
    if len(store.list_cases()) != 15:
        raise ValueError("ISOLATED_P5_STAGING_NOT_15_CASES")
    manifest_path = folder / "staging_manifest.json"
    temp = manifest_path.with_name("staging_manifest.json.tmp")
    audit = dict(report)
    audit.update({"status":"ISOLATED_P5_VALIDATION_STAGED", "p5_sandbox_database":str(sqlite_path),
                  "new_cases":new,"total_cases":len(store.list_cases()),
                  "production_p5_database": "NOT_TOUCHED", "holdout_imported":False,
                  "stage_type":"validation_only; no benchmark score measured"})
    temp.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp,manifest_path)
    return audit


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--data-dir", type=Path, default=None)
    actions=p.add_mutually_exclusive_group(required=True)
    actions.add_argument("--verify-only", action="store_true")
    actions.add_argument("--stage-validation", action="store_true")
    args=p.parse_args()
    root=args.root.resolve()
    data_dir=args.data_dir if args.data_dir else root / DATA_REL
    report,dev=verify(data_dir)
    if args.stage_validation:
        report=stage_validation(root, report, dev)
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
