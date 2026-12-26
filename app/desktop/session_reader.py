"""Desktop session reader. Stores that initialize schemas only see temporary copies."""
import json
from pathlib import Path
import sys

from app.core.paths import get_data_dir
from app.core.sqlite_utils import readonly_sqlite, temporary_snapshot
from app.core.value_codec import as_json
from app.desktop.data import SESSION_ID


def _unpack(raw):
    """Support both historical tuple orders and the state/revision mapping."""
    if isinstance(raw, tuple) and len(raw) == 2:
        left, right = raw
        if isinstance(left, int) and not isinstance(right, int):
            return right, left
        return left, right
    if isinstance(raw, dict) and "state" in raw:
        return raw["state"], raw.get("revision")
    return raw, None


def _cognition(snapshot: Path, sid: str) -> dict:
    from app.memory.store import MemoryStore

    session = MemoryStore(snapshot).load_session(sid)
    report = session.cross_report
    return {
        "experiences": len(session.experiences),
        "assessments": len(session.assessments),
        "report": report.model_dump(mode="json") if report else None,
    }


def _growth(snapshot: Path, sid: str) -> dict:
    from app.memory.growth_store import GrowthMemoryStore
    from app.memory.practice_store import PracticeStore

    result = {
        "session_id": sid,
        "adaptive": {"status": "not_found", "revision": None, "state": None, "notes": []},
        "practice": {"status": "ok", "plans": []},
    }

    # A saved row must exist. Avoid synthesizing an empty session on reads.
    with readonly_sqlite(snapshot) as db:
        present = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            ("adaptive_mentor_sessions_v1",),
        ).fetchone()
        saved = bool(present) and bool(db.execute(
            'SELECT 1 FROM "adaptive_mentor_sessions_v1" WHERE session_id=? LIMIT 1',
            (sid,),
        ).fetchone())

    growth = GrowthMemoryStore(snapshot)
    if saved:
        try:
            state, revision = _unpack(growth.load_session(sid))
            result["adaptive"].update({
                "status": "found" if state is not None else "not_found",
                "revision": as_json(revision),
                "state": as_json(state),
            })
        except Exception as exc:
            result["adaptive"]["status"] = "error"
            result["adaptive"]["error"] = f"{type(exc).__name__}: {exc}"

    try:
        result["adaptive"]["notes"] = as_json(growth.list_notes(sid))[:50]
    except Exception as exc:
        result["adaptive"]["notes_error"] = f"{type(exc).__name__}: {exc}"

    try:
        result["practice"]["plans"] = as_json(PracticeStore(snapshot).list_plans(sid))[:30]
    except Exception as exc:
        result["practice"]["status"] = "error"
        result["practice"]["error"] = f"{type(exc).__name__}: {exc}"

    return result


def read_session(view: str, sid: str) -> dict:
    if not SESSION_ID.fullmatch(sid):
        raise ValueError("Invalid session ID")
    source = get_data_dir() / "user_memory.db"
    if view == "growth":
        with temporary_snapshot(source.resolve(), prefix="growthmentor_view_") as copy:
            return _growth(copy, sid)
    if view == "cognition":
        with temporary_snapshot(source, filename="session_snapshot.db") as copy:
            return _cognition(copy, sid)
    raise ValueError("Unknown session view")


if __name__ == "__main__":
    print(json.dumps(read_session(*sys.argv[1:]), ensure_ascii=False))
