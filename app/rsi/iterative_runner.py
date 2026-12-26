"""Bounded recurring RSI worker using real GrowthMentor evidence."""
from __future__ import annotations
from app.core.sqlite_utils import connect_sqlite_readonly
from app.core.value_codec import utc_iso_seconds as now
from app.core.paths import get_data_dir

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports" / "rsi_auto_watch"
LOG = REPORT / "monitor.jsonl"
STATE = REPORT / "multi_round_state.json"
LOCK = REPORT / "multi_round.lock"

MAX_ROUNDS = 3
MARKER = "GM_AUTONOMOUS_RSI_JSON:"


def event(name, **fields):
    REPORT.mkdir(parents=True, exist_ok=True)
    item = {"timestamp": now(), "event": name, **fields}
    text = json.dumps(item, ensure_ascii=False, default=str)
    with LOG.open("a", encoding="utf-8", newline="\n") as file:
        file.write(text + "\n")
    print(text, flush=True)


def load_state():
    if not STATE.is_file():
        return {}
    value = json.loads(STATE.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Invalid iterative state")
    return value


def save_state(value):
    REPORT.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_name(
        STATE.name + "." + str(os.getpid()) + ".tmp"
    )
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, STATE)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def single_instance():
    if os.name != "nt":
        raise RuntimeError("Windows scheduled task required")

    import msvcrt

    REPORT.mkdir(parents=True, exist_ok=True)

    with LOCK.open("a+b") as file:
        file.seek(0, os.SEEK_END)

        if file.tell() == 0:
            file.write(b"\x00")
            file.flush()

        file.seek(0)

        try:
            msvcrt.locking(
                file.fileno(),
                msvcrt.LK_NBLCK,
                1,
            )
        except OSError:
            yield False
        else:
            try:
                yield True
            finally:
                file.seek(0)
                msvcrt.locking(
                    file.fileno(),
                    msvcrt.LK_UNLCK,
                    1,
                )


def read_database(path):
    if not path.is_file():
        return None

    return connect_sqlite_readonly(path, timeout=10, query_only=True)


def tables_exist(db, names):
    available = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    return set(names).issubset(available)


def probe():
    """Read existing real tasks; do not create experiments."""
    from app.rsi.autonomous_engine import (
        AutonomousRSIService,
        ISSUE_TO_CATEGORY,
        CATEGORY_TEMPLATES,
        _sha,
    )

    service = AutonomousRSIService(ROOT)
    policy = service.policy()

    if not policy.get("enabled", False):
        return {
            "enabled": False,
            "work": 0,
            "signature": "disabled",
        }

    session_id = str(policy.get("session_id") or "my_growth")
    pairs = service._read_recent_interactions(session_id, 300)

    observed = set()
    ledger = read_database(
        get_data_dir(root=ROOT) / "superagent_autonomous_rsi.db"
    )

    if ledger is not None:
        with closing(ledger) as db:
            if tables_exist(db, ["rsi_observations_v1"]):
                observed = {
                    str(row["source_hash"])
                    for row in db.execute(
                        "SELECT source_hash FROM rsi_observations_v1 "
                        "WHERE status NOT IN ('observed','judge_failed')"
                    )
                }

    pending_pairs = [
        _sha(pair)
        for pair in pairs
        if _sha(pair) not in observed
    ]

    drafts = []
    blind = []
    unused_feedback = []

    p5_running = False
    p5 = read_database(get_data_dir(root=ROOT) / "superagent_rsi.db")

    if p5 is not None:
        with closing(p5) as db:
            if tables_exist(db,["rsi_experiments_v1"]):
                p5_running = bool(db.execute(
                    "SELECT 1 FROM rsi_experiments_v1 WHERE status='running' LIMIT 1"
                ).fetchone())
            if tables_exist(
                db,
                ["rsi_candidates_v1", "rsi_feedback_v1"],
            ):
                used_feedback = set()

                candidates = db.execute(
                    "SELECT candidate_id,category,status,"
                    "source_feedback_ids_json FROM rsi_candidates_v1"
                )

                for item in candidates:
                    try:
                        sources = json.loads(
                            item["source_feedback_ids_json"] or "[]"
                        )
                        if isinstance(sources, list):
                            used_feedback.update(sources)
                    except (ValueError, TypeError):
                        pass

                    if item["category"] not in policy.get(
                        "allowed_auto_categories", []
                    ):
                        continue

                    if item["status"] in ("draft","evaluation_failed"):
                        drafts.append(item["candidate_id"])
                    elif item["status"] == "awaiting_blind_review":
                        blind.append(item["candidate_id"])

                feedback = db.execute(
                    "SELECT feedback_id,issue_category "
                    "FROM rsi_feedback_v1 WHERE status='open'"
                )

                for item in feedback:
                    category = ISSUE_TO_CATEGORY.get(
                        item["issue_category"]
                    )

                    if (
                        item["feedback_id"] not in used_feedback
                        and category in policy.get(
                            "allowed_auto_categories", []
                        )
                        and category in CATEGORY_TEMPLATES
                    ):
                        unused_feedback.append(
                            item["feedback_id"]
                        )

    work = (
        len(pending_pairs)
        + len(drafts)
        + len(blind)
        + len(unused_feedback)
    )
    if p5_running: work = 0


    # RSI_STAGE8_PROGRESS_SIGNATURE_V1
    blind_progress = []

    progress_db = read_database(
        get_data_dir(root=ROOT) / "superagent_rsi.db"
    )

    if progress_db is not None:
        with closing(progress_db) as db:
            if tables_exist(
                db,
                (
                    "rsi_experiments_v1",
                    "rsi_blind_outputs_v1",
                ),
            ):
                progress_rows = db.execute(
                    "SELECT e.experiment_id,e.candidate_id,"
                    "e.case_count,"
                    "COALESCE(SUM(CASE "
                    "WHEN o.reviewed_at IS NOT NULL "
                    "AND TRIM(o.reviewed_at)<>'' "
                    "THEN 1 ELSE 0 END),0) AS scored "
                    "FROM rsi_experiments_v1 AS e "
                    "LEFT JOIN rsi_blind_outputs_v1 AS o "
                    "ON o.experiment_id=e.experiment_id "
                    "WHERE e.status='awaiting_blind_review' "
                    "GROUP BY e.experiment_id,e.candidate_id,"
                    "e.case_count "
                    "ORDER BY e.created_at,e.experiment_id"
                ).fetchall()

                blind_progress = [
                    [
                        str(row[0]),
                        str(row[1]),
                        int(row[2]),
                        int(row[3]),
                    ]
                    for row in progress_rows
                ]

    digest = hashlib.sha256(
        json.dumps(
            {
                "pairs": pending_pairs,
                "drafts": sorted(drafts),
                "blind": sorted(blind),
                "blind_progress": blind_progress,
                "feedback": sorted(unused_feedback),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:20]

    return {
        "enabled": True,
        "work": work,
        "new_interactions": len(pending_pairs),
        "drafts": len(drafts),
        "blind_reviews": len(blind),
        "blind_progress": blind_progress,
        "unused_feedback": len(unused_feedback),
        "signature": digest,
    }



# RSI_STAGE7_HEARTBEAT_V1
import threading


def _rsi_stage7_blind_progress():
    db = read_database(
        get_data_dir(root=ROOT) / "superagent_rsi.db"
    )

    if db is None:
        return {"state": "database_missing"}

    with closing(db):
        row = db.execute(
            "SELECT experiment_id,candidate_id,status,case_count "
            "FROM rsi_experiments_v1 "
            "WHERE status='awaiting_blind_review' "
            "ORDER BY created_at DESC,rowid DESC LIMIT 1"
        ).fetchone()

        if row is None:
            return {"state": "no_pending_blind_review"}

        counts = db.execute(
            "SELECT COUNT(*), "
            "COALESCE(SUM(CASE WHEN reviewed_at IS NOT NULL "
            "AND TRIM(reviewed_at)<>'' THEN 1 ELSE 0 END),0) "
            "FROM rsi_blind_outputs_v1 "
            "WHERE experiment_id=?",
            (row["experiment_id"],),
        ).fetchone()

        return {
            "experiment_id": row["experiment_id"],
            "candidate_id": row["candidate_id"],
            "status": row["status"],
            "generated_cases": int(counts[0]),
            "scored_cases": int(counts[1]),
            "expected_cases": int(row["case_count"]),
        }


def _rsi_stage7_run_gateway(*args, **kwargs):
    stop = threading.Event()

    def heartbeat():
        while not stop.wait(20):
            try:
                info = _rsi_stage7_blind_progress()
            except Exception as exc:
                info = {
                    "monitor_error":
                    type(exc).__name__ + ": " + str(exc)[:120]
                }

            event("blind_review_heartbeat", **info)

    thread = threading.Thread(
        target=heartbeat,
        daemon=True,
        name="rsi-blind-heartbeat",
    )

    event(
        "gateway_started",
        timeout_seconds=kwargs.get("timeout"),
    )

    thread.start()

    try:
        return subprocess.run(*args, **kwargs)
    finally:
        stop.set()
        thread.join(timeout=2)


# GM_WATCH_RECOVER_V1
# Called only while the scheduled watch single-instance lock is held.
def _gm_recover_ab_orphans():
    if os.name == "nt":
        ps = (
            "Get-CimInstance Win32_Process | Where-Object { "
            "$_.Name -in @('python.exe','pythonw.exe') -and "
            "$_.CommandLine -match 'app[.]desktop[.]autonomous_rsi_gateway' "
            "} | Select-Object -ExpandProperty ProcessId"
        )
        check = subprocess.run(
            [
                "powershell.exe", "-NoProfile",
                "-NonInteractive", "-Command", ps
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if check.returncode:
            raise RuntimeError("GATEWAY_PROCESS_CHECK_FAILED")
        if check.stdout.strip():
            return []

    file = get_data_dir(root=ROOT) / "superagent_rsi.db"
    if not file.is_file():
        return []

    done = []

    with closing(sqlite3.connect(str(file), timeout=15)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")

        records = db.execute(
            "SELECT e.experiment_id,e.candidate_id,"
            "e.created_at,c.status AS candidate_status "
            "FROM rsi_experiments_v1 e "
            "JOIN rsi_candidates_v1 c "
            "ON c.candidate_id=e.candidate_id "
            "WHERE e.status='running'"
        ).fetchall()

        for rec in records:
            created = datetime.fromisoformat(
                str(rec["created_at"]).replace("Z", "+00:00")
            )
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)

            if (
                datetime.now(timezone.utc) - created
                < timedelta(seconds=2100)
            ):
                continue

            if rec["candidate_status"] not in (
                "draft", "evaluation_failed"
            ):
                continue

            other = db.execute(
                "SELECT 1 FROM rsi_experiments_v1 "
                "WHERE candidate_id=? AND experiment_id<>? "
                "AND status IN ('running','awaiting_blind_review') "
                "LIMIT 1",
                (rec["candidate_id"], rec["experiment_id"])
            ).fetchone()

            if other:
                continue

            count = db.execute(
                "SELECT COUNT(*) FROM rsi_blind_outputs_v1 "
                "WHERE experiment_id=?",
                (rec["experiment_id"],)
            ).fetchone()[0]

            reason = (
                "WATCH_AB_TIMEOUT_ORPHAN; preserved_outputs="
                + str(count)
            )

            result = db.execute(
                "UPDATE rsi_experiments_v1 "
                "SET status='failed',error_text=?,"
                "completed_at=CURRENT_TIMESTAMP "
                "WHERE experiment_id=? AND status='running'",
                (reason, rec["experiment_id"])
            )

            if result.rowcount != 1:
                raise RuntimeError("ORPHAN_UPDATE_RACE")

            db.execute(
                "UPDATE rsi_candidates_v1 "
                "SET status='evaluation_failed',"
                "updated_at=CURRENT_TIMESTAMP "
                "WHERE candidate_id=? AND status='draft'",
                (rec["candidate_id"],)
            )

            db.execute(
                "INSERT INTO rsi_events_v1 "
                "(candidate_id,action,previous_status,"
                "new_status,details_json) "
                "VALUES(?,?,?,?,?)",
                (
                    rec["candidate_id"],
                    "watch_orphan_recovered",
                    "running",
                    "failed",
                    json.dumps({
                        "experiment_id": rec["experiment_id"],
                        "reason": reason
                    })
                )
            )

            done.append(rec["experiment_id"])

        db.commit()

    return done

def execute_cycle():
    """Call the existing authorized RSI gateway."""
    result = _rsi_stage7_run_gateway(
        [
            sys.executable,
            "-m",
            "app.desktop.autonomous_rsi_gateway",
        ],
        input=json.dumps({"operation": "cycle"}),
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
        check=False,
        creationflags=getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        ),
    )

    marked = [
        line[len(MARKER):]
        for line in result.stdout.splitlines()
        if line.startswith(MARKER)
    ]

    if not marked:
        raise RuntimeError(
            "No structured result: " + result.stderr[-600:]
        )

    envelope = json.loads(marked[-1])

    if result.returncode != 0 or not envelope.get("ok"):
        raise RuntimeError(
            str(envelope.get("error", "RSI gateway failed"))[:700]
        )

    data = envelope.get("data")

    if not isinstance(data, dict):
        raise RuntimeError("Invalid cycle response")

    return data


def run_bounded(check, advance, maximum=MAX_ROUNDS, notify=None):
    count = 0

    for index in range(maximum):
        before = check()

        if not before["enabled"]:
            return count, "policy_disabled"

        if before["work"] == 0:
            return count, "idle_no_new_evidence"

        result = advance()
        count += 1

        after = check()

        if notify:
            notify(index + 1, before, result, after)

        if result.get("status") not in ("completed", "waiting"):
            return count, "cycle_not_completed"

        if after["signature"] == before["signature"]:
            return count, "no_evidence_progress"

    return count, "bounded_round_limit"


def self_test():
    """Test control flow only; never write production data."""
    state = {"remaining": 4, "calls": 0}

    def check():
        return {
            "enabled": True,
            "work": state["remaining"],
            "signature": str(state["remaining"]),
        }

    def advance():
        state["remaining"] -= 1
        state["calls"] += 1
        return {"status": "completed", "cycle_id": "sandbox"}

    count, reason = run_bounded(check, advance, maximum=3)

    assert count == 3
    assert reason == "bounded_round_limit"
    assert state["remaining"] == 1

    state["remaining"] = 0

    count, reason = run_bounded(check, advance)

    assert count == 0
    assert reason == "idle_no_new_evidence"
    assert state["calls"] == 3

    print("MULTIROUND_SELFTEST: 3/3 PASS")
    print("SYNTHETIC_TEST_ONLY: YES")
    print("PRODUCTION_MODEL_CALLS: 0")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.dry_run or args.status:
        print(
            json.dumps(
                {
                    "pending": probe(),
                    "last_state": load_state(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print("READ_ONLY: YES")
        return 0

    event(
        "watch_started",
        mode="iterative",
        maximum_rounds=MAX_ROUNDS,
    )

    with single_instance() as locked:
        if not locked:
            event("already_running")
            return 0

        try:
            recovered = _gm_recover_ab_orphans()
            if recovered: event("watch_orphan_recovered",experiment_ids=recovered)
            pending = probe()

            if not pending["enabled"] or pending["work"] == 0:
                event(
                    "idle_no_new_evidence",
                    pending=pending,
                )
                return 0

            previous = load_state()

            retry_after = previous.get(
                "retry_after", "1970-01-01T00:00:00+00:00"
            )

            if (
                previous.get("failed_signature")
                == pending["signature"]
                and datetime.fromisoformat(retry_after)
                > datetime.now(timezone.utc)
            ):
                event(
                    "deferred_after_failure",
                    retry_after=retry_after,
                    pending=pending,
                )
                return 0

            def on_round(index, before, result, after):
                event(
                    "cycle_completed",
                    round=index,
                    cycle_id=result.get("cycle_id", ""),
                    status=result.get("status"),
                    summary=result.get("summary", {}),
                    remaining=after["work"],
                )

                save_state({
                    "updated_at": now(),
                    "last_cycle_id": result.get(
                        "cycle_id", ""
                    ),
                    "last_run_rounds": index,
                    "last_status": result.get(
                        "status", ""
                    ),
                })

            count, reason = run_bounded(
                probe,
                execute_cycle,
                maximum=MAX_ROUNDS,
                notify=on_round,
            )

            event(
                "iteration_finished",
                rounds=count,
                stop_reason=reason,
            )
            return 0

        except Exception as exc:
            try:
                failed_signature = probe().get("signature")
            except Exception:
                failed_signature = "unknown"

            save_state({
                "updated_at": now(),
                "failed_signature": failed_signature,
                "retry_after": (
                    datetime.now(timezone.utc)
                    + timedelta(minutes=(5 if "BLIND_SCHEMA_INVALID_TWICE" in str(exc) else 60))
                ).isoformat(),
                "error": (
                    type(exc).__name__
                    + ": " + str(exc)[:500]
                ),
            })

            event(
                "iteration_failed",
                error=type(exc).__name__ + ": " + str(exc)[:500],
            )
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
