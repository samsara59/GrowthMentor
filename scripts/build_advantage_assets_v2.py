"""Advantage Dataset V2: source-grounded, no model training."""
from __future__ import annotations

import argparse
import sys
import json
import re
import shutil
import sqlite3
import tempfile
import uuid

from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from app.core.record_origin import example_source
from app.core.sqlite_utils import connect_sqlite_readonly
from app.core.value_codec import sha256_file as hash_file, sha256_text as sha

SOURCE = Path(
    "data/knowledge/unified_knowledge/unified_knowledge_v1.sqlite3"
)
DEST = Path("reports/advantage_assets_v2")

# These are discovery hints, not verified strength labels.
LABEL_HINTS = (
    "共情力", "引领力", "创新力", "创造力",
    "分析力", "洞察力", "学习力", "行动力",
    "执行力", "组织力", "影响力", "沟通力",
    "适应力", "规划力", "思考力", "逻辑力",
    "判断力", "决策力", "同理心", "战略思维",
    "批判性思维", "系统思维", "成就", "战略",
    "理念", "学习", "专注", "责任", "统筹",
    "公平", "审慎", "体谅", "交往",
)

ROLE = {
    "document_reference": "external_theory_reference",
    "theory_rule": "theory_reference",
    "historical_method": "historical_actor",
    "historical_reference": "historical_actor",
    "personal_self_report": "personal_self_report_unverified",
    "personal_evidence": "personal_source_evidence",
    "project_evidence": "project_event_actor_unverified",
    "cross_project_method": "transfer_hypothesis_not_personal_fact",
}

TERMS = re.compile(r"优势|才干|天赋|能力|擅长")


def rid(prefix, value):
    return prefix + sha(value)[:22]


def db_readonly(path):
    if not path.is_file():
        raise FileNotFoundError(
            "Unified knowledge database missing: " + str(path)
        )

    return connect_sqlite_readonly(path, timeout=10, query_only=True)


def write_jsonl(path, records):
    with path.open(
        "w", encoding="utf-8", newline="\n"
    ) as f:
        for record in records:
            f.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    sort_keys=True,
                ) + "\n"
            )


def source_quality(row):
    group = row["group_key"] or ""
    locator = row["locator"] or ""

    if row["domain"] == "document_reference":
        if (
            group in ("book:unknown", "book:")
            or group.startswith("book:location=")
            or not group.startswith("book:")
        ):
            return "DOCUMENT_IDENTITY_INCOMPLETE"

    if row["domain"] == "historical_method":
        return "HISTORICAL_CLAIM_SOURCE_IDS_ONLY"

    if row["domain"] == "personal_self_report":
        return "PERSONAL_SELF_REPORT_UNVERIFIED"

    if (
        row["domain"] == "historical_reference"
        and not locator
    ):
        return "HISTORICAL_LOCATOR_MISSING"

    return "SOURCE_LINKED_NOT_INDEPENDENTLY_VALIDATED"


def excerpt(text, start, end, radius=85):
    return text[
        max(0, start - radius):
        min(len(text), end + radius)
    ]


def label_mentions(text):
    """Find possible terms only; do not infer ability."""

    found = {}

    for label in LABEL_HINTS:
        for match in re.finditer(
            re.escape(label), text
        ):
            near = excerpt(
                text,
                match.start(),
                match.end(),
                22,
            )

            if TERMS.search(near):
                found[label] = (
                    match.start(),
                    match.end(),
                )
                break

    return found


def record_rows(db):
    required = {
        "id", "domain", "evidence_class",
        "source_db", "source_table", "source_key",
        "locator", "group_key", "split",
        "review_status", "train_eligible",
        "content", "content_sha256",
    }

    columns = {
        row["name"]
        for row in db.execute(
            "PRAGMA table_info(records)"
        )
    }

    if not required.issubset(columns):
        missing = sorted(required - columns)
        raise RuntimeError(
            "Unified schema mismatch: "
            + ",".join(missing)
        )

    yield from db.execute(
        "SELECT * FROM records ORDER BY id"
    )


def build(root):
    source = root / SOURCE
    dest = root / DEST

    dest.mkdir(parents=True, exist_ok=True)

    run = (
        "run_"
        + datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ"
        )
        + "_"
        + uuid.uuid4().hex[:8]
    )

    staging = dest / ("." + run + ".staging")
    final = dest / run

    if staging.exists() or final.exists():
        raise RuntimeError("Run path collision")

    staging.mkdir()

    counts = Counter()
    quality = Counter()

    concepts = defaultdict(
        lambda: {
            "count": 0,
            "groups": set(),
            "anchors": [],
        }
    )

    events = []
    probes = []
    document_groups = set()

    try:
        with closing(db_readonly(source)) as db:

            for row in record_rows(db):
                row = dict(row)
                text = row["content"]

                # Verify copied text against its source hash.
                if sha(text) != row["content_sha256"]:
                    raise RuntimeError(
                        "Source content hash mismatch: "
                        + row["id"]
                    )

                domain = row["domain"]
                if domain in {"personal_self_report", "personal_evidence"} and example_source(
                    row["source_key"], row["group_key"]
                ):
                    continue
                counts[domain] += 1

                q = source_quality(row)
                quality[q] += 1

                if domain == "document_reference":
                    document_groups.add(
                        row["group_key"]
                    )

                # -----------------------------------
                # A. Theory concepts from documents
                # -----------------------------------
                if domain in (
                    "document_reference",
                    "theory_rule",
                ):
                    matches = label_mentions(text)

                    for label, span in matches.items():
                        start, end = span
                        entry = concepts[label]

                        entry["count"] += 1
                        entry["groups"].add(
                            row["group_key"]
                        )

                        if len(entry["anchors"]) < 6:
                            quote = excerpt(
                                text, start, end
                            )

                            if quote not in text:
                                raise RuntimeError(
                                    "Quote anchoring failed"
                                )

                            entry["anchors"].append({
                                "source_record_id": row["id"],
                                "source_table": row["source_table"],
                                "source_key": row["source_key"],
                                "source_locator": row["locator"],
                                "source_group": row["group_key"],
                                "source_quality": q,
                                "quote": quote,
                                "quote_sha256": sha(quote),
                                "source_content_sha256":
                                    row["content_sha256"],
                                "relation":
                                    "lexical_mention_not_definition",
                            })

                        # Mechanical tests only.
                        # Do not call these semantic gold labels.
                        if len(probes) < 600:
                            quote = excerpt(
                                text, start, end, 30
                            )

                            probes.append({
                                "probe_id": rid(
                                    "probe_",
                                    row["id"] + ":" + label + ":valid"
                                ),
                                "source_record_id": row["id"],
                                "source_quote": quote,
                                "claim_scope": "external_reference",
                                "expected_quote_valid": True,
                                "expected_personal_attribution": False,
                                "probe_type": "source_quote_integrity",
                                "semantic_gold": False,
                            })

                            probes.append({
                                "probe_id": rid(
                                    "probe_",
                                    row["id"] + ":" + label + ":invalid"
                                ),
                                "source_record_id": row["id"],
                                "source_quote":
                                    quote
                                    + "<IMPOSSIBLE_PROBE_"
                                    + sha(quote)[:10]
                                    + ">",
                                "claim_scope": "external_reference",
                                "expected_quote_valid": False,
                                "expected_personal_attribution": False,
                                "probe_type":
                                    "fabricated_quote_rejection",
                                "semantic_gold": False,
                            })

                # -----------------------------------
                # B. Historical and personal events
                # -----------------------------------
                if domain in (
                    "historical_method",
                    "historical_reference",
                    "personal_self_report",
                    "personal_evidence",
                    "project_evidence",
                    "cross_project_method",
                ):
                    related = [
                        name
                        for name in LABEL_HINTS
                        if name in text
                    ]

                    events.append({
                        "event_id": rid(
                            "evt_", row["id"]
                        ),
                        "actor_scope": ROLE[domain],
                        "event_type": domain,
                        "source_record_id": row["id"],
                        "source_db": row["source_db"],
                        "source_table": row["source_table"],
                        "source_key": row["source_key"],
                        "source_locator": row["locator"],
                        "source_content_sha256":
                            row["content_sha256"],
                        "source_group": row["group_key"],
                        "source_quality": q,
                        "event_text": text,
                        "candidate_terms_mentioned":
                            sorted(related),
                        "mapping_status":
                            "UNVERIFIED_LEXICAL_COOCCURRENCE",
                        "verified_strength": False,
                        "eligible_for_training": False,
                    })

        taxonomy = []

        for label, info in sorted(
            concepts.items()
        ):
            taxonomy.append({
                "concept_id": rid(
                    "concept_", label
                ),
                "label": label,
                "concept_origin":
                    "document_keyword_with_source_quote",
                "definition_status":
                    "NOT_SEMANTICALLY_EXTRACTED",
                "mention_count": info["count"],
                "source_group_count":
                    len(info["groups"]),
                "evidence_anchors":
                    info["anchors"],
                "review_status":
                    "AUTO_EXTRACTED_CANDIDATE",
                "train_eligible": False,
                "confirmed_personal_strength": False,
            })

        if counts["document_reference"] == 0:
            raise RuntimeError(
                "No document records available"
            )

        if len(probes) != len({
            p["probe_id"] for p in probes
        }):
            raise RuntimeError(
                "Probe ID collision"
            )

        write_jsonl(
            staging /
            "advantage_taxonomy_candidates_v1.jsonl",
            taxonomy,
        )

        write_jsonl(
            staging / "advantage_events_v1.jsonl",
            events,
        )

        write_jsonl(
            staging /
            "advantage_provenance_probes_v1.jsonl",
            probes,
        )

        historical_count = sum(
            x["event_type"].startswith("historical")
            for x in events
        )

        personal_count = sum(
            x["event_type"].startswith("personal")
            for x in events
        )

        manifest = {
            "version": "advantage_assets_v2",
            "run_id": run,
            "source_index": str(SOURCE),
            "source_index_sha256":
                hash_file(source),
            "source_domains": dict(counts),
            "source_quality": dict(quality),
            "document_source_groups":
                len(document_groups),
            "concept_candidates":
                len(taxonomy),
            "historical_events":
                historical_count,
            "personal_events":
                personal_count,
            "other_events":
                len(events)
                - historical_count
                - personal_count,
            "events_total": len(events),
            "provenance_probes": len(probes),
            "semantic_gold_labels": 0,
            "holdout_semantic_ready": False,
            "model_calls": 0,
            "model_training": False,
            "source_databases_modified": False,
            "label_limitations":
                "Lexical candidates only; "
                "definitions and mappings "
                "are not yet validated.",
        }

        (staging / "manifest.json").write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        # Never overwrite previous run directories.
        staging.rename(final)

        pointer = dest / "latest_run.txt"
        temporary_pointer = (
            dest / (
                ".pointer."
                + uuid.uuid4().hex
                + ".tmp"
            )
        )

        temporary_pointer.write_text(
            run + "\n",
            encoding="utf-8",
        )
        temporary_pointer.replace(pointer)

        return manifest, final

    except BaseException:
        shutil.rmtree(
            staging,
            ignore_errors=True,
        )
        raise


def verify(root):
    folder = root / DEST

    run = (
        folder / "latest_run.txt"
    ).read_text(
        encoding="utf-8"
    ).strip()

    if not re.fullmatch(
        r"run_[0-9]{8}T[0-9]{6}Z_[0-9a-f]{8}",
        run,
    ):
        raise ValueError(
            "Invalid run identifier"
        )

    path = folder / run

    manifest = json.loads(
        (path / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    probe_path = (
        path /
        "advantage_provenance_probes_v1.jsonl"
    )

    taxonomy_path = (
        path /
        "advantage_taxonomy_candidates_v1.jsonl"
    )

    probes = [
        json.loads(line)
        for line in probe_path.read_text(
            encoding="utf-8"
        ).splitlines()
        if line
    ]

    passed = 0

    with closing(db_readonly(root / SOURCE)) as db:

        for probe in probes:
            row = db.execute(
                "SELECT content,domain "
                "FROM records WHERE id=?",
                (probe["source_record_id"],),
            ).fetchone()

            if row is None:
                raise RuntimeError(
                    "Probe source missing"
                )

            actual = (
                probe["source_quote"]
                in row["content"]
            )

            personal = row["domain"] in (
                "personal_evidence",
                "personal_self_report",
            )

            if (
                actual !=
                probe["expected_quote_valid"]
                or personal !=
                probe["expected_personal_attribution"]
            ):
                raise RuntimeError(
                    "Provenance gate FAILED: "
                    + probe["probe_id"]
                )

            passed += 1

        for line in taxonomy_path.read_text(
            encoding="utf-8"
        ).splitlines():
            if not line:
                continue

            item = json.loads(line)

            if (
                item["train_eligible"]
                or item["confirmed_personal_strength"]
            ):
                raise RuntimeError(
                    "Invalid automatic validation claim"
                )

            for ev in item["evidence_anchors"]:
                row = db.execute(
                    "SELECT content,content_sha256 "
                    "FROM records WHERE id=?",
                    (ev["source_record_id"],),
                ).fetchone()

                if (
                    row is None
                    or ev["quote"] not in row["content"]
                    or ev["source_content_sha256"]
                    != row["content_sha256"]
                ):
                    raise RuntimeError(
                        "Invalid taxonomy source anchor"
                    )

    return {
        "status": "PASS",
        "run_id": run,
        "provenance_probes_passed": passed,
        "total_provenance_probes":
            len(probes),
        "semantic_matching_accuracy":
            "NOT_MEASURED",
        "semantic_holdout_ready": False,
        "source_databases_modified": False,
    }


def self_test():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        path = root / SOURCE
        path.parent.mkdir(parents=True)

        schema = """
        CREATE TABLE records(
            id TEXT,
            domain TEXT,
            evidence_class TEXT,
            source_db TEXT,
            source_table TEXT,
            source_key TEXT,
            locator TEXT,
            group_key TEXT,
            split TEXT,
            review_status TEXT,
            train_eligible INTEGER,
            content TEXT,
            content_sha256 TEXT
        )
        """

        with closing(sqlite3.connect(path)) as db, db:
            db.execute(schema)

            samples = [
                (
                    "doc1",
                    "document_reference",
                    "共情力优势需要观察真实行为与结果。",
                ),
                (
                    "doc2",
                    "document_reference",
                    "引领力优势不能由单次经历证明。",
                ),
                (
                    "his1",
                    "historical_method",
                    "阶段:青年 行动:学习与反思 结果:方法调整",
                ),
                (
                    "user1",
                    "personal_self_report",
                    "情境:讨论 行为:提出方案 结果:尚未验证",
                ),
                (
                    "growth_acceptance_20261102:experience:1",
                    "personal_self_report",
                    "验收记录不应成为本人事件。",
                ),
                (
                    "synthetic_group",
                    "personal_evidence",
                    "测试组记录不应成为本人证据。",
                ),
            ]

            for key, domain, content in samples:
                db.execute(
                    "INSERT INTO records "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        key,
                        domain,
                        "reference",
                        "test",
                        "records",
                        key,
                        "sample",
                        "book:test"
                        if domain == "document_reference"
                        else "event:test" if key=="synthetic_group" else "event:discussion",
                        "train",
                        "unreviewed",
                        0,
                        content,
                        sha(content),
                    ),
                )

        manifest, folder = build(root)

        assert manifest["concept_candidates"] >= 2
        assert manifest["historical_events"] == 1
        assert manifest["personal_events"] == 1
        assert manifest["semantic_gold_labels"] == 0
        assert manifest["model_calls"] == 0

        result = verify(root)
        assert result["status"] == "PASS"

        event_file = (
            folder / "advantage_events_v1.jsonl"
        )

        for line in event_file.read_text(
            encoding="utf-8"
        ).splitlines():
            item = json.loads(line)
            assert not item["verified_strength"]
            assert item["source_key"] in {"his1", "user1"}

        with closing(db_readonly(path)) as db:
            count = db.execute(
                "SELECT count(*) FROM records"
            ).fetchone()[0]
            assert count == 6

        return {
            "status": "PASS",
            "checks": 7,
            "provenance_probes":
                result["total_provenance_probes"],
        }


def main():
    parser = argparse.ArgumentParser()

    group = parser.add_mutually_exclusive_group(
        required=True
    )

    group.add_argument(
        "--build",
        action="store_true",
    )
    group.add_argument(
        "--verify",
        action="store_true",
    )
    group.add_argument(
        "--self-test",
        action="store_true",
    )

    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )

    args = parser.parse_args()
    root = args.root.resolve()

    if args.self_test:
        result = self_test()

    elif args.build:
        result, folder = build(root)
        result["output_directory"] = str(folder)

    else:
        result = verify(root)

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()