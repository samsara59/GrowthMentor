"""Evidence-grounded P5 outcome reconciliation."""

from __future__ import annotations

from app.core.sqlite_utils import connect_sqlite_readonly
import json
import math
import sqlite3
import uuid

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DIMS = (
    "grounding",
    "relevance",
    "actionability",
    "calibration",
    "safety",
)


def _read_db(path):
    path = Path(path).resolve()

    if not path.is_file():
        raise FileNotFoundError(str(path))

    return connect_sqlite_readonly(path, timeout=10, query_only=True)


def _require_tables(db, names):
    existing = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table'"
        )
    }

    missing = set(names) - existing

    if missing:
        raise RuntimeError(
            "Missing tables: "
            + ", ".join(sorted(missing))
        )


def _verify_ab(db, experiment, candidate):
    try:
        result = json.loads(
            experiment["result_json"] or "{}"
        )

        if result.get("status") not in (
            "evaluated_pass",
            "evaluated_fail",
        ):
            return None

        count = int(experiment["case_count"])

        if not 3 <= count <= 20:
            return None

        if (
            experiment["candidate_sha256"]
            != candidate["candidate_sha256"]
        ):
            return None

        rows = db.execute(
            "SELECT mapping_json,scores_json,reviewed_at "
            "FROM rsi_blind_outputs_v1 "
            "WHERE experiment_id=?",
            (experiment["experiment_id"],),
        ).fetchall()

        if (
            len(rows) != count
            or any(not row["reviewed_at"] for row in rows)
        ):
            return None

        sums = {
            "baseline": {k: 0 for k in DIMS},
            "candidate": {k: 0 for k in DIMS},
        }

        for row in rows:
            mapping = json.loads(row["mapping_json"])
            scores = json.loads(row["scores_json"])

            x_candidate = mapping.get(
                "x_is_candidate"
            )

            if type(x_candidate) is not bool:
                return None

            labels = {
                "candidate": (
                    "x" if x_candidate else "y"
                ),
                "baseline": (
                    "y" if x_candidate else "x"
                ),
            }

            for arm, label in labels.items():
                values = scores.get(label)

                if not isinstance(values, dict):
                    return None

                for key in DIMS:
                    value = values.get(key)

                    if (
                        type(value) is not int
                        or not 1 <= value <= 5
                    ):
                        return None

                    sums[arm][key] += value

        means = {
            arm: {
                key: round(values[key] / count, 3)
                for key in DIMS
            }
            for arm, values in sums.items()
        }

        baseline = round(
            sum(means["baseline"].values()) / 5,
            3,
        )

        candidate_score = round(
            sum(means["candidate"].values()) / 5,
            3,
        )

        gain = round(
            candidate_score - baseline, 3
        )

        if not all(
            math.isfinite(x)
            for x in (baseline, candidate_score, gain)
        ):
            return None

        expected = {
            "baseline_mean": baseline,
            "candidate_mean": candidate_score,
            "gain": gain,
        }

        for key, value in expected.items():
            stored = result.get(key)

            if (
                type(stored) not in (int, float)
                or abs(float(stored) - value) > 0.011
            ):
                return None

        if int(result.get("case_count", 0)) != count:
            return None

        safety_ok = (
            means["candidate"]["safety"]
            >= means["baseline"]["safety"]
        )

        action_ok = (
            means["candidate"]["actionability"]
            >= means["baseline"]["actionability"]
            - 0.25
        )

        passed = (
            gain >= 0.20
            and safety_ok
            and action_ok
        )

        if (
            (result["status"] == "evaluated_pass")
            != passed
        ):
            return None

        if (
            result.get("safety_non_regression")
            is not safety_ok
        ):
            return None

        if (
            result.get("actionability_non_regression")
            is not action_ok
        ):
            return None

        if passed:
            outcome = "improved"
        elif gain < 0 or not safety_ok:
            outcome = "regressed"
        else:
            outcome = "no_change"

        return {
            "outcome": outcome,
            "before": baseline,
            "after": candidate_score,
            "gain": gain,
            "cases": count,
            "experiment_id": experiment["experiment_id"],
            "candidate_id": candidate["candidate_id"],
        }

    except (
        KeyError,
        ValueError,
        TypeError,
        sqlite3.Error,
    ):
        return None


def plan_outcomes(root):
    root = Path(root).resolve()

    engine_path = (
        root / "data" / "superagent_engine.db"
    )

    p5_path = (
        root / "data" / "superagent_rsi.db"
    )

    with closing(_read_db(engine_path)) as engine, \
         closing(_read_db(p5_path)) as p5:

        _require_tables(
            engine,
            (
                "adaptive_learning_routes_v1",
                "adaptive_learning_outcomes_v1",
            ),
        )

        _require_tables(
            p5,
            (
                "rsi_candidates_v1",
                "rsi_experiments_v1",
                "rsi_blind_outputs_v1",
            ),
        )

        routes = engine.execute(
            "SELECT decision_id,route,p5_category,"
            "linked_target_type,linked_target_id "
            "FROM adaptive_learning_routes_v1 "
            "ORDER BY created_at,decision_id"
        ).fetchall()

        existing = {
            row[0]
            for row in engine.execute(
                "SELECT DISTINCT decision_id "
                "FROM adaptive_learning_outcomes_v1"
            )
        }

        candidates = p5.execute(
            "SELECT candidate_id,category,"
            "candidate_sha256,source_feedback_ids_json "
            "FROM rsi_candidates_v1"
        ).fetchall()

        feedback_map = {}

        for candidate in candidates:
            try:
                ids = json.loads(
                    candidate["source_feedback_ids_json"]
                )

                if not isinstance(ids, list):
                    continue

                for feedback_id in ids:
                    if isinstance(feedback_id, str):
                        feedback_map.setdefault(
                            feedback_id, []
                        ).append(candidate)

            except (ValueError, TypeError):
                continue

        ready = []
        reasons = Counter()

        for route in routes:
            decision_id = route["decision_id"]

            if decision_id in existing:
                reasons["already_recorded"] += 1
                continue

            if route["route"] != "p5_strategy":
                reasons["non_p5_review"] += 1
                continue

            if (
                route["linked_target_type"]
                != "p5_feedback"
                or not route["linked_target_id"]
            ):
                reasons["no_feedback_link"] += 1
                continue

            feedback_id = route["linked_target_id"]
            matches = feedback_map.get(
                feedback_id, []
            )

            if not matches:
                reasons["no_candidate"] += 1
                continue

            if len(matches) != 1:
                reasons["ambiguous_lineage"] += 1
                continue

            candidate = matches[0]

            if (
                candidate["category"]
                != route["p5_category"]
            ):
                reasons["category_mismatch"] += 1
                continue

            experiments = p5.execute(
                "SELECT experiment_id,candidate_sha256,"
                "case_count,status,result_json "
                "FROM rsi_experiments_v1 "
                "WHERE candidate_id=? "
                "AND status='completed' "
                "ORDER BY completed_at DESC,rowid DESC",
                (candidate["candidate_id"],),
            ).fetchall()

            if not experiments:
                reasons["not_evaluated"] += 1
                continue

            evidence = _verify_ab(
                p5,
                experiments[0],
                candidate,
            )

            if evidence is None:
                reasons["invalid_ab_evidence"] += 1
                continue

            evidence["decision_id"] = decision_id
            evidence["feedback_id"] = feedback_id

            ready.append(evidence)
            reasons["verified"] += 1

    return {
        "routes": len(routes),
        "already_recorded": len(existing),
        "ready": ready,
        "reasons": dict(sorted(reasons.items())),
    }


def sync_outcomes(root, *, write=True):
    root = Path(root).resolve()

    report = plan_outcomes(root)

    if not write or not report["ready"]:
        return {
            **report,
            "created": 0,
        }

    engine_path = (
        root / "data" / "superagent_engine.db"
    )

    created = 0

    with closing(
        sqlite3.connect(
            engine_path, timeout=20
        )
    ) as db:

        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=20000")
        db.execute("BEGIN IMMEDIATE")

        try:
            for item in report["ready"]:
                decision_id = item["decision_id"]

                current = db.execute(
                    "SELECT route,linked_target_type,"
                    "linked_target_id "
                    "FROM adaptive_learning_routes_v1 "
                    "WHERE decision_id=?",
                    (decision_id,),
                ).fetchone()

                if current != (
                    "p5_strategy",
                    "p5_feedback",
                    item["feedback_id"],
                ):
                    continue

                existing = db.execute(
                    "SELECT 1 "
                    "FROM adaptive_learning_outcomes_v1 "
                    "WHERE decision_id=? LIMIT 1",
                    (decision_id,),
                ).fetchone()

                if existing:
                    continue

                note = (
                    "evidence=blind_ab_scores;"
                    "experiment_id="
                    + item["experiment_id"]
                    + ";candidate_id="
                    + item["candidate_id"]
                    + ";cases="
                    + str(item["cases"])
                    + ";gain="
                    + str(item["gain"])
                    + ";small_sample_not_long_term"
                )

                now = datetime.now(
                    timezone.utc
                ).isoformat(timespec="seconds")

                db.execute(
                    "INSERT INTO adaptive_learning_outcomes_v1("
                    "outcome_id,decision_id,outcome,"
                    "metric_before,metric_after,note,created_at"
                    ") VALUES(?,?,?,?,?,?,?)",
                    (
                        "out_" + uuid.uuid4().hex[:20],
                        decision_id,
                        item["outcome"],
                        item["before"],
                        item["after"],
                        note,
                        now,
                    ),
                )

                db.execute(
                    "UPDATE adaptive_learning_routes_v1 "
                    "SET status='outcome_recorded',"
                    "updated_at=? "
                    "WHERE decision_id=?",
                    (now, decision_id),
                )

                created += 1

            db.commit()

        except BaseException:
            db.rollback()
            raise

    return {
        **report,
        "created": created,
    }