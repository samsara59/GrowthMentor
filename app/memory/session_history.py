"""Read saved exchanges for RSI without initializing or updating a memory store."""
import json
from pathlib import Path

from app.core.sqlite_utils import readonly_sqlite


def session_exchanges(path: Path, session_id: str) -> tuple[list[dict[str, str]], str]:
    """Return completed turns and any unanswered last user message separately."""
    with readonly_sqlite(path, timeout=5, query_only=True, missing_ok=True, row_factory=None) as db:
        if db is None or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='adaptive_mentor_sessions_v1'"
        ).fetchone():
            return [], ""
        row = db.execute(
            "SELECT state_json FROM adaptive_mentor_sessions_v1 WHERE session_id=?", (session_id,)
        ).fetchone()
    if not row:
        return [], ""

    pairs = []
    pending = ""
    for item in json.loads(row[0]).get("history", []):
        if not isinstance(item, dict):
            continue
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        if item.get("role") == "user":
            pending = content
        elif item.get("role") == "assistant" and pending:
            pairs.append({"session_id": session_id, "question": pending, "answer": content})
            pending = ""
    return pairs, pending
