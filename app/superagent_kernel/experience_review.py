"""Human provenance review for extracted historical experience candidates.

This module reads candidate JSONL and a human-edited CSV. It writes review
events only to a dedicated review database. It never modifies source databases,
the extractor output, P1-P5 databases, model weights, or runtime permissions.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from app.core.value_codec import sha256_text_replace as _sha256
from typing import Any

DECISIONS = {
    "confirm_personal",
    "demo_example",
    "reject",
    "uncertain",
}
CSV_FIELDS = [
    "record_id",
    "session_id",
    "provenance_class",
    "situation",
    "action",
    "outcome",
    "review_decision",
    "reviewer",
    "confirmation_basis",
    "evidence_ref",
    "review_note",
    "source_refs",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at line {line_no}: {exc}") from exc
            if not isinstance(item, dict):
                raise ValueError(f"JSONL line {line_no} must contain an object")
            records.append(item)
    return records


def _candidate_map(path: Path) -> dict[str, dict[str, Any]]:
    items = _read_jsonl(path)
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if item.get("record_type") != "experience_candidate":
            continue
        record_id = str(item.get("record_id") or "").strip()
        if not record_id:
            raise ValueError("Candidate is missing record_id")
        if record_id in result:
            raise ValueError(f"Duplicate candidate record_id in source JSONL: {record_id}")
        result[record_id] = item
    if not result:
        raise ValueError("No experience_candidate records found in candidate JSONL")
    return result


def create_review_template(candidate_jsonl: str | Path, output_csv: str | Path) -> dict[str, Any]:
    source_path = Path(candidate_jsonl).resolve()
    output_path = Path(output_csv).resolve()
    candidates = _candidate_map(source_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for record_id, candidate in candidates.items():
            experience = candidate.get("experience") or {}
            writer.writerow({
                "record_id": record_id,
                "session_id": candidate.get("session_id", ""),
                "provenance_class": candidate.get("provenance_class", ""),
                "situation": experience.get("situation", ""),
                "action": experience.get("action", ""),
                "outcome": experience.get("outcome", ""),
                "review_decision": "pending",
                "reviewer": "",
                "confirmation_basis": "",
                "evidence_ref": "",
                "review_note": "",
                "source_refs": json.dumps(
                    candidate.get("source_refs", []),
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            })

    return {
        "ok": True,
        "candidate_count": len(candidates),
        "pending_count": len(candidates),
        "template_path": str(output_path),
        "source_jsonl": str(source_path),
        "source_files_modified": 0,
    }


def _db_connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _initialize_database(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS review_events (
            event_id TEXT PRIMARY KEY,
            event_fingerprint TEXT NOT NULL UNIQUE,
            record_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (
                decision IN ('confirm_personal','demo_example','reject','uncertain')
            ),
            reviewer TEXT NOT NULL,
            confirmation_basis TEXT NOT NULL DEFAULT '',
            evidence_ref TEXT NOT NULL DEFAULT '',
            review_note TEXT NOT NULL DEFAULT '',
            candidate_sha256 TEXT NOT NULL,
            candidate_json TEXT NOT NULL,
            reviewed_at TEXT NOT NULL,
            import_batch_id TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_review_events_record_time
        ON review_events(record_id, reviewed_at DESC, event_id DESC);

        CREATE VIEW IF NOT EXISTS latest_experience_review AS
        SELECT e.*
        FROM review_events e
        WHERE NOT EXISTS (
            SELECT 1
            FROM review_events newer
            WHERE newer.record_id = e.record_id
              AND (
                    newer.reviewed_at > e.reviewed_at
                    OR (
                        newer.reviewed_at = e.reviewed_at
                        AND newer.event_id > e.event_id
                    )
              )
        );

        CREATE TRIGGER IF NOT EXISTS review_events_no_update
        BEFORE UPDATE ON review_events
        BEGIN
            SELECT RAISE(ABORT, 'review_events is append-only: UPDATE blocked');
        END;

        CREATE TRIGGER IF NOT EXISTS review_events_no_delete
        BEFORE DELETE ON review_events
        BEGIN
            SELECT RAISE(ABORT, 'review_events is append-only: DELETE blocked');
        END;
    """)
    conn.commit()


def import_reviews(
    project_root: str | Path,
    candidate_jsonl: str | Path,
    review_csv: str | Path,
    reviewer_fallback: str = "",
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    source_path = Path(candidate_jsonl).resolve()
    csv_path = Path(review_csv).resolve()

    if not root.is_dir():
        raise ValueError(f"Project root does not exist: {root}")
    if not source_path.is_file():
        raise ValueError(f"Candidate JSONL does not exist: {source_path}")
    if not csv_path.is_file():
        raise ValueError(f"Review CSV does not exist: {csv_path}")

    candidates = _candidate_map(source_path)
    source_snapshot = source_path.read_bytes()
    csv_snapshot = csv_path.read_bytes()

    rows: list[dict[str, str]] = []
    with csv_path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("Review CSV has no header")
        missing = {"record_id", "review_decision"} - set(reader.fieldnames)
        if missing:
            raise ValueError("Review CSV missing columns: " + ", ".join(sorted(missing)))
        for line_no, row in enumerate(reader, 2):
            rows.append({str(k): str(v or "").strip() for k, v in row.items() if k is not None})

    database_path = root / "data" / "superagent_experience_review.db"
    conn = _db_connect(database_path)
    inserted = 0
    already_present = 0
    skipped_pending = 0
    batch_id = str(uuid.uuid4())
    processed: set[str] = set()

    try:
        _initialize_database(conn)
        with conn:
            for line_no, row in enumerate(rows, 2):
                record_id = row.get("record_id", "").strip()
                decision = row.get("review_decision", "").strip().lower()

                if not record_id:
                    raise ValueError(f"CSV line {line_no}: record_id is empty")
                if record_id in processed:
                    raise ValueError(f"CSV line {line_no}: duplicate record_id {record_id}")
                processed.add(record_id)

                if record_id not in candidates:
                    raise ValueError(
                        f"CSV line {line_no}: record_id is not present in source JSONL: {record_id}"
                    )

                if decision in {"", "pending"}:
                    skipped_pending += 1
                    continue

                if decision not in DECISIONS:
                    raise ValueError(
                        f"CSV line {line_no}: invalid decision '{decision}'. "
                        f"Allowed: {', '.join(sorted(DECISIONS))}"
                    )

                reviewer = row.get("reviewer", "").strip() or reviewer_fallback.strip()
                if not reviewer:
                    raise ValueError(f"CSV line {line_no}: reviewer is required")

                basis = row.get("confirmation_basis", "").strip()
                evidence_ref = row.get("evidence_ref", "").strip()
                note = row.get("review_note", "").strip()

                if decision == "confirm_personal" and len(basis) < 8:
                    raise ValueError(
                        f"CSV line {line_no}: confirm_personal requires "
                        "confirmation_basis (at least 8 characters)"
                    )

                candidate = candidates[record_id]
                candidate_json = json.dumps(
                    candidate, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                )
                candidate_hash = _sha256(candidate_json)

                fingerprint_payload = {
                    "record_id": record_id,
                    "decision": decision,
                    "reviewer": reviewer,
                    "confirmation_basis": basis,
                    "evidence_ref": evidence_ref,
                    "review_note": note,
                    "candidate_sha256": candidate_hash,
                }
                event_fingerprint = _sha256(
                    json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True)
                )
                event_id = _sha256(event_fingerprint + batch_id)[:32]

                cursor = conn.execute("""
                    INSERT OR IGNORE INTO review_events (
                        event_id, event_fingerprint, record_id, decision,
                        reviewer, confirmation_basis, evidence_ref, review_note,
                        candidate_sha256, candidate_json, reviewed_at, import_batch_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event_id,
                    event_fingerprint,
                    record_id,
                    decision,
                    reviewer,
                    basis,
                    evidence_ref,
                    note,
                    candidate_hash,
                    candidate_json,
                    _now(),
                    batch_id,
                ))

                if cursor.rowcount == 1:
                    inserted += 1
                else:
                    already_present += 1
    finally:
        conn.close()

    if source_path.read_bytes() != source_snapshot:
        raise RuntimeError("Source candidate JSONL changed during import")
    if csv_path.read_bytes() != csv_snapshot:
        raise RuntimeError("Review CSV changed during import")

    return {
        "ok": True,
        "database_path": str(database_path),
        "import_batch_id": batch_id,
        "rows_read": len(rows),
        "events_inserted": inserted,
        "events_already_present": already_present,
        "pending_rows_skipped": skipped_pending,
        "source_database_writes": 0,
        "candidate_jsonl_modified": False,
        "review_csv_modified": False,
        "note": "Only data/superagent_experience_review.db was written.",
    }


def get_status(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    database_path = root / "data" / "superagent_experience_review.db"
    if not database_path.is_file():
        return {
            "available": False,
            "database_path": str(database_path),
            "reviewed_records": 0,
            "events": 0,
            "by_latest_decision": {},
        }

    conn = _db_connect(database_path)
    try:
        _initialize_database(conn)
        events = conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0]
        latest = conn.execute("SELECT COUNT(*) FROM latest_experience_review").fetchone()[0]
        rows = conn.execute("""
            SELECT decision, COUNT(*) AS n
            FROM latest_experience_review
            GROUP BY decision
            ORDER BY decision
        """).fetchall()
        return {
            "available": True,
            "database_path": str(database_path),
            "events": int(events),
            "reviewed_records": int(latest),
            "by_latest_decision": {row["decision"]: int(row["n"]) for row in rows},
            "approved_personal_experiences": int(
                conn.execute("""
                    SELECT COUNT(*) FROM latest_experience_review
                    WHERE decision = 'confirm_personal'
                """).fetchone()[0]
            ),
            "append_only": True,
        }
    finally:
        conn.close()


def export_approved(project_root: str | Path, output_path: str | Path | None = None) -> dict[str, Any]:
    root = Path(project_root).resolve()
    database_path = root / "data" / "superagent_experience_review.db"
    if not database_path.is_file():
        raise ValueError("Review database does not exist. Import human reviews first.")

    target = (
        Path(output_path).resolve()
        if output_path
        else root / "reports" / "approved_personal_experiences.jsonl"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    conn = _db_connect(database_path)
    try:
        _initialize_database(conn)
        rows = conn.execute("""
            SELECT record_id, reviewer, confirmation_basis, evidence_ref,
                   review_note, candidate_sha256, candidate_json, reviewed_at
            FROM latest_experience_review
            WHERE decision = 'confirm_personal'
            ORDER BY record_id
        """).fetchall()
    finally:
        conn.close()

    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            candidate = json.loads(row["candidate_json"])
            handle.write(json.dumps({
                "record_id": row["record_id"],
                "experience": candidate.get("experience", {}),
                "source_refs": candidate.get("source_refs", []),
                "provenance_class": candidate.get("provenance_class"),
                "candidate_sha256": row["candidate_sha256"],
                "review": {
                    "decision": "confirm_personal",
                    "reviewer": row["reviewer"],
                    "confirmation_basis": row["confirmation_basis"],
                    "evidence_ref": row["evidence_ref"],
                    "review_note": row["review_note"],
                    "reviewed_at": row["reviewed_at"],
                },
                "eligible_for_memory_ingestion": False,
                "memory_ingestion_requires_separate_approval": True,
            }, ensure_ascii=False) + "\n")

    return {
        "ok": True,
        "approved_count": len(rows),
        "output_path": str(target),
        "automatic_memory_ingestion": False,
        "source_database_writes": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Human review workflow for historical experience candidates."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    template_parser = sub.add_parser("template", help="Create human review CSV")
    template_parser.add_argument("--candidate-jsonl", required=True)
    template_parser.add_argument("--output", required=True)

    import_parser = sub.add_parser("import", help="Append reviewed decisions")
    import_parser.add_argument("--project-root", required=True)
    import_parser.add_argument("--candidate-jsonl", required=True)
    import_parser.add_argument("--review-csv", required=True)
    import_parser.add_argument("--reviewer", default="")

    status_parser = sub.add_parser("status", help="Show latest review decisions")
    status_parser.add_argument("--project-root", required=True)

    export_parser = sub.add_parser("export-approved", help="Export confirmed records")
    export_parser.add_argument("--project-root", required=True)
    export_parser.add_argument("--output", default=None)

    args = parser.parse_args(argv)

    try:
        if args.command == "template":
            result = create_review_template(args.candidate_jsonl, args.output)
        elif args.command == "import":
            result = import_reviews(
                args.project_root,
                args.candidate_jsonl,
                args.review_csv,
                args.reviewer,
            )
        elif args.command == "status":
            result = get_status(args.project_root)
        elif args.command == "export-approved":
            result = export_approved(args.project_root, args.output)
        else:
            raise ValueError(f"Unsupported command: {args.command}")

        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
