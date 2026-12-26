"""V3.4 autonomous bridge for legacy user-confirmed experience records.

The legacy review database is read-only input. Existing explicit user assertions
are imported as user_asserted (never verified). New interactions continue to be
captured by the V3.3 live-interaction path.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from app.core.sqlite_utils import open_query_only as _read_only_connection


_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_PROJECT_ID = re.compile(r"^[a-zA-Z0-9_.-]{1,80}$")


def _experience_text(candidate: dict[str, Any]) -> str:
    experience = candidate.get("experience")
    if not isinstance(experience, dict):
        return ""
    parts = []
    for key in ("situation", "action", "outcome", "reflection", "skills"):
        value = experience.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(f"{key}: {value.strip()}")
    return "\n".join(parts)[:30000]


def _project_id(candidate: dict[str, Any]) -> str:
    for key in ("project_id", "project", "project_key"):
        value = candidate.get(key)
        if isinstance(value, str) and _PROJECT_ID.fullmatch(value.strip()):
            return value.strip().lower()
    experience = candidate.get("experience")
    if isinstance(experience, dict):
        value = experience.get("project_id")
        if isinstance(value, str) and _PROJECT_ID.fullmatch(value.strip()):
            return value.strip().lower()
    # Do not infer a project from a session name or file path.
    return ""


def ingest_legacy_confirmed(engine: Any) -> dict[str, Any]:
    """Read prior explicit confirmations and append them as user_asserted sources.

    This is a compatibility bridge only. It does not require new human review,
    does not alter the review database, and never upgrades records to verified.
    """
    root = Path(engine.root).resolve()
    review_db = root / "data" / "superagent_experience_review.db"
    result = {
        "status": "not_available" if not review_db.is_file() else "completed",
        "database_path": str(review_db),
        "reviewed_rows": 0,
        "inserted": 0,
        "duplicates": 0,
        "skipped": 0,
        "source_database_modified": False,
        "trust_assigned": "user_asserted",
        "verified_facts_created": False,
    }
    if not review_db.is_file():
        return result

    conn = None
    try:
        conn = _read_only_connection(review_db)
        object_row = conn.execute(
            "SELECT type FROM sqlite_master WHERE name='latest_experience_review' "
            "AND type IN ('view','table')"
        ).fetchone()
        if object_row is None:
            result["status"] = "schema_unavailable"
            result["reason"] = "latest_experience_review is absent"
            return result

        rows = conn.execute("""
            SELECT record_id, decision, reviewer, confirmation_basis,
                   evidence_ref, review_note, candidate_sha256,
                   candidate_json, reviewed_at
            FROM latest_experience_review
            WHERE decision='confirm_personal'
            ORDER BY record_id
        """).fetchall()
        result["reviewed_rows"] = len(rows)

        for row in rows:
            try:
                record_id = str(row["record_id"] or "").strip()
                reviewer = str(row["reviewer"] or "").strip()
                basis = str(row["confirmation_basis"] or "").strip()
                candidate_hash = str(row["candidate_sha256"] or "").strip()
                if (
                    not record_id
                    or not reviewer
                    or len(basis) < 8
                    or not _HEX64.fullmatch(candidate_hash)
                ):
                    result["skipped"] += 1
                    continue

                candidate = json.loads(row["candidate_json"])
                if not isinstance(candidate, dict):
                    result["skipped"] += 1
                    continue

                source_text = _experience_text(candidate)
                if not source_text:
                    result["skipped"] += 1
                    continue

                experience = candidate.get("experience") or {}
                session_id = str(candidate.get("session_id") or "")[:64]
                project_id = _project_id(candidate)
                original_provenance = str(
                    candidate.get("provenance_class") or "unknown"
                )
                source_refs = candidate.get("source_refs")
                if not isinstance(source_refs, list):
                    source_refs = []

                metadata = {
                    "v34_bridge": "legacy_explicit_user_confirmation",
                    "legacy_record_id": record_id,
                    "legacy_candidate_sha256": candidate_hash,
                    "legacy_provenance_class": original_provenance,
                    "legacy_source_refs": source_refs,
                    "legacy_review": {
                        "decision": "confirm_personal",
                        "reviewer": reviewer,
                        "confirmation_basis": basis,
                        "evidence_ref": str(row["evidence_ref"] or ""),
                        "review_note": str(row["review_note"] or ""),
                        "reviewed_at": str(row["reviewed_at"] or ""),
                    },
                    "trust_policy": "prior_explicit_user_assertion_only",
                    "objective_truth_established": False,
                    "verified": False,
                }

                _, inserted = engine.store.add_source(
                    source_kind="legacy_confirmed_historical",
                    source_text=source_text,
                    trust_class="user_asserted",
                    session_id=session_id,
                    project_id=project_id,
                    source_ref=(
                        f"{review_db}#record_id={record_id}"
                        f"&candidate_sha256={candidate_hash}"
                    ),
                    metadata=metadata,
                )
                if inserted:
                    result["inserted"] += 1
                else:
                    result["duplicates"] += 1
            except Exception:
                result["skipped"] += 1

        return result
    except sqlite3.Error as exc:
        result["status"] = "read_error"
        result["reason"] = f"{type(exc).__name__}: {exc}"
        return result
    finally:
        if conn is not None:
            conn.close()



def build_source_hook(original: str) -> str:
    """Insert the runtime bridge before the CLI main guard."""
    begin = "# BEGIN PERSONAL_SUPERAGENT_V3_4_AUTONOMOUS_BRIDGE"
    end = "# END PERSONAL_SUPERAGENT_V3_4_AUTONOMOUS_BRIDGE"
    if begin in original or end in original:
        raise RuntimeError("V3.4 marker already exists.")
    block = (
        begin + "\\n"
        "from .autonomous_experience_v34 import install as _install_v34_autonomous_bridge\\n"
        "_install_v34_autonomous_bridge(globals())\\n"
        + end + "\\n\\n"
    )
    lines = original.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.strip() in (
            'if __name__ == "__main__":',
            "if __name__ == '__main__':",
        ):
            return "".join(lines[:index]) + block + "".join(lines[index:])
    return original.rstrip() + "\\n\\n" + block


def install(namespace: dict[str, Any]) -> None:
    """Install the V3.4 cycle bridge without replacing the V3.3 engine."""
    engine_class = namespace.get("AutonomousExperienceEngine")
    if engine_class is None:
        raise RuntimeError(
            "V3.4 install failed: AutonomousExperienceEngine was not found"
        )
    if getattr(engine_class, "_v34_legacy_bridge_installed", False):
        return

    original_cycle = engine_class.cycle

    def cycle_with_v34_bridge(self, *args, **kwargs):
        bridge_result = ingest_legacy_confirmed(self)
        result = original_cycle(self, *args, **kwargs)
        if isinstance(result, dict):
            result["legacy_review_bridge"] = bridge_result
        return result

    cycle_with_v34_bridge.__name__ = original_cycle.__name__
    cycle_with_v34_bridge.__doc__ = original_cycle.__doc__
    engine_class.cycle = cycle_with_v34_bridge
    engine_class._v34_legacy_bridge_installed = True
    engine_class._v34_original_cycle = original_cycle
