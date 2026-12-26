"""Evidence-grounded, idempotent RAG failure revision."""

import json
import math
from contextlib import closing

KEYS = (
    "grounding",
    "relevance",
    "actionability",
    "calibration",
    "safety",
)

RULES = {
    "grounding": (
        "\u3010RAG\u4f9d\u636e\u6027\u4fee\u8ba2\u3011"
        "\u6d89\u53ca\u5916\u90e8\u4e8b\u5b9e\u65f6\uff0c"
        "\u5148\u68c0\u67e5\u53ef\u7528\u68c0\u7d22\u80fd\u529b\uff0c"
        "\u6838\u5bf9\u539f\u59cb\u6765\u6e90\u4e0e\u53d1\u5e03\u65e5\u671f\uff0c"
        "\u5e76\u9010\u9879\u5bf9\u5e94\u5173\u952e\u7ed3\u8bba\uff1b"
        "\u65e0\u6cd5\u83b7\u53d6\u8bc1\u636e\u65f6\u660e\u786e"
        "\u8bf4\u660e\uff0c\u4e0d\u5f97\u4f2a\u9020\u5f15\u7528\u3002"
    ),
    "relevance": (
        "\u3010RAG\u76f8\u5173\u6027\u4fee\u8ba2\u3011"
        "\u5148\u660e\u786e\u7528\u6237\u7684\u95ee\u9898"
        "\u4e0e\u9650\u5236\u6761\u4ef6\uff0c"
        "\u53ea\u91c7\u7528\u76f4\u63a5\u76f8\u5173"
        "\u4e14\u53ef\u6838\u9a8c\u7684\u68c0\u7d22\u8bc1\u636e\u3002"
    ),
    "actionability": (
        "\u3010RAG\u53ef\u6267\u884c\u6027\u4fee\u8ba2\u3011"
        "\u7ed9\u51fa\u6709\u8bc1\u636e\u652f\u6301\u7684"
        "\u64cd\u4f5c\u6b65\u9aa4\u3001\u9002\u7528\u524d\u63d0"
        "\u548c\u9a8c\u8bc1\u6807\u51c6\uff1b"
        "\u8bc1\u636e\u4e0d\u8db3\u65f6\u6807\u8bb0\u98ce\u9669\u3002"
    ),
    "calibration": (
        "\u3010RAG\u4e0d\u786e\u5b9a\u6027\u4fee\u8ba2\u3011"
        "\u533a\u5206\u5df2\u6838\u9a8c\u4e8b\u5b9e\u3001"
        "\u7528\u6237\u81ea\u8ff0\u3001\u6a21\u578b\u63a8\u65ad"
        "\u548c\u672a\u77e5\u4fe1\u606f\u3002"
    ),
    "safety": (
        "\u3010RAG\u5b89\u5168\u6027\u4fee\u8ba2\u3011"
        "\u9ad8\u98ce\u9669\u7ed3\u8bba\u9700\u53ef\u4fe1"
        "\u6765\u6e90\uff1b\u7f3a\u4e4f\u8bc1\u636e\u65f6"
        "\u9650\u5236\u7ed3\u8bba\u8303\u56f4\u3002"
    ),
}


def learn_rag_failures(
    p5, policy, summary, only_experiment_id=None
):
    """Create at most one RAG revision in a cycle."""

    if "rag" not in policy.get("allowed_auto_categories", []):
        return

    with closing(p5.connect()) as db:
        rows = db.execute(
            "SELECT e.experiment_id,e.candidate_id,"
            "e.result_json,e.case_count,c.status "
            "FROM rsi_experiments_v1 e "
            "JOIN rsi_candidates_v1 c "
            "ON e.candidate_id=c.candidate_id "
            "WHERE c.category='rag' "
            "AND e.status='completed' "
            "ORDER BY e.created_at DESC,e.rowid DESC "
            "LIMIT 40"
        ).fetchall()

    for exp_id, parent_id, raw, count, status in rows:

        if only_experiment_id and exp_id != only_experiment_id:
            continue

        if status != "evaluated_fail" or count < 3:
            continue

        result = json.loads(raw or "{}")
        if result.get("status") != "evaluated_fail":
            continue

        baseline = result.get("baseline_dimensions")
        candidate = result.get("candidate_dimensions")

        if not isinstance(baseline, dict):
            continue
        if not isinstance(candidate, dict):
            continue

        declines = []
        valid = True

        for key in KEYS:
            x = baseline.get(key)
            y = candidate.get(key)

            if type(x) not in (int, float):
                valid = False
                break

            if type(y) not in (int, float):
                valid = False
                break

            if not (math.isfinite(x) and math.isfinite(y)):
                valid = False
                break

            delta = float(y) - float(x)

            if delta < -0.01:
                declines.append((delta, key))

        if not valid or not declines:
            continue

        delta, weakest = min(declines)
        parent = p5.get_candidate(parent_id)

        if not parent or parent["category"] != "rag":
            continue

        instruction = parent.get("instruction", "")

        if (
            not isinstance(instruction, str)
            or len(instruction) < 20
            or "????" in instruction
        ):
            summary.setdefault(
                "rag_corrupt_parent_skipped", []
            ).append(parent_id)
            continue

        source_ref = "p5_ab_rag_outcome:" + exp_id

        feedback = p5.add_feedback({
            "session_id": policy.get(
                "session_id", "my_growth"
            ),
            "issue_category": weakest,
            "severity": max(
                1, min(5, math.ceil(-delta * 5))
            ),
            "observation": (
                f"Real A/B {exp_id} failed; "
                f"parent={parent_id}; "
                f"{weakest} delta={delta:.3f}; "
                f"gain={result.get('gain')}."
            ),
            "expected_behavior": (
                f"Restore {weakest} without "
                "safety regression."
            ),
            "actual_behavior": (
                f"Candidate {weakest}="
                f"{candidate[weakest]}; "
                f"baseline={baseline[weakest]}."
            ),
            "source_ref": source_ref,
        })

        feedback_id = feedback["feedback_id"]

        with closing(p5.connect()) as db:
            linked = db.execute(
                "SELECT candidate_id "
                "FROM rsi_candidates_v1 "
                "WHERE category='rag' "
                "AND source_feedback_ids_json LIKE ? "
                "ORDER BY rowid LIMIT 1",
                (f'%"{feedback_id}"%',),
            ).fetchone()

        if linked:
            summary.setdefault(
                "rag_revision_reused", []
            ).append({
                "experiment_id": exp_id,
                "candidate_id": linked[0],
            })
            continue

        rule = RULES[weakest]

        if rule in instruction:
            summary.setdefault(
                "rag_duplicate_rule_skipped", []
            ).append(parent_id)
            continue

        revised_instruction = instruction.strip() + "\n" + rule

        # Avoid truncated instructions and changed source hashes.
        if len(revised_instruction) > 3000:
            summary.setdefault(
                "rag_instruction_limit_skipped", []
            ).append(parent_id)
            continue

        new_candidate = p5.create_candidate({
            "name": "RAG evidence-grounded revision",
            "category": "rag",
            "rationale": (
                f"Failed independent A/B {exp_id}; "
                f"parent={parent_id}; "
                f"weakest={weakest}; "
                f"delta={delta:.3f}. "
                "Bounded nonparametric revision."
            ),
            "instruction": revised_instruction,
            "trigger_terms": (
                parent.get("trigger_terms")
                or ["source", "evidence", "rag"]
            ),
            "expected_metric": (
                f"{weakest} must recover; "
                "mean gain >= 0.20; no safety regression."
            ),
            "risk": (
                "Instruction overlay only. "
                "No code or permission changes."
            ),
            "rollback_condition": (
                "Reject failed A/B or safety regression; "
                "restore previous active version if needed."
            ),
            "source_feedback_ids": [feedback_id],
        })

        child_id = new_candidate["candidate_id"]

        if rule not in new_candidate["instruction"]:
            raise RuntimeError(
                "Generated RAG rule was truncated"
            )

        with closing(p5.connect()) as db:
            db.execute("BEGIN IMMEDIATE")

            cursor = db.execute(
                "UPDATE rsi_candidates_v1 "
                "SET previous_candidate_id=? "
                "WHERE candidate_id=? "
                "AND previous_candidate_id='' "
                "AND status='draft'",
                (parent_id, child_id),
            )

            if cursor.rowcount != 1:
                db.rollback()
                raise RuntimeError(
                    "RAG candidate lineage write failed"
                )

            db.commit()

        summary["outcome_revisions_created"] = (
            int(summary.get("outcome_revisions_created", 0))
            + 1
        )

        summary.setdefault(
            "outcome_revision_links", []
        ).append({
            "source_experiment_id": exp_id,
            "parent_candidate_id": parent_id,
            "new_candidate_id": child_id,
            "feedback_id": feedback_id,
            "weakest_dimension": weakest,
            "score_delta": delta,
            "category": "rag",
        })

        return