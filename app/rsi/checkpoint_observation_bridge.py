from __future__ import annotations

from app.core.sqlite_utils import connect_sqlite_readonly
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any

from app.core.value_codec import canonical_json as _json, sha256_json as _pair_hash


CHECKPOINT_DATABASES = (
    "multiagent76_checkpoints.sqlite",
    "supervisor75_checkpoints.sqlite",
    "workflow74_checkpoints.sqlite",
)


def _load_serializer():
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    return JsonPlusSerializer()


def _decode(serializer, type_name: Any, payload: Any) -> Any:
    if payload is None or not type_name:
        return None
    try:
        return serializer.loads_typed((str(type_name), bytes(payload)))
    except Exception:
        return None


def _extract_text(value: Any) -> str:
    if isinstance(value, str):
        return value.replace("\x00", " ").strip()
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8", errors="replace").replace("\x00", " ").strip()
        except Exception:
            return ""
    if isinstance(value, dict):
        for key in ("content", "text", "answer", "output", "response", "value"):
            if key in value:
                text = _extract_text(value[key])
                if text:
                    return text
        return ""
    if isinstance(value, (list, tuple)):
        parts = [_extract_text(item) for item in value]
        return "\n".join(part for part in parts if part).strip()
    content = getattr(value, "content", None)
    if content is not None:
        return _extract_text(content)
    return ""


def _history_pairs(history: Any) -> list[tuple[str, str]]:
    if not isinstance(history, (list, tuple)):
        return []
    pairs: list[tuple[str, str]] = []
    pending_question = ""
    for item in history:
        if isinstance(item, dict):
            role = str(item.get("role") or item.get("type") or "").lower()
            content = _extract_text(item.get("content", item))
        else:
            role = str(
                getattr(item, "type", None)
                or getattr(item, "role", None)
                or ""
            ).lower()
            content = _extract_text(item)
        if role in {"user", "human", "humanmessage"}:
            pending_question = content
        elif role in {"assistant", "ai", "aimessage"} and pending_question and content:
            pairs.append((pending_question, content))
            pending_question = ""
    return pairs


def _source_class(thread_id: str) -> str:
    lowered = thread_id.lower()
    if "demo" in lowered or "test" in lowered:
        return "demo_or_test"
    return "historical_unverified"


def read_checkpoint_interactions(
    project_root: str | Path,
    session_id: str,
    *,
    serializer=None,
    max_rows_per_database: int = 5000,
) -> tuple[list[dict[str, str]], dict[str, list[dict[str, str]]], list[str]]:
    """Read historical Q/A pairs from LangGraph checkpoint stores without writing.

    The returned pair dictionaries deliberately contain only session_id/question/answer
    so their hash matches AutonomousRSIStore.add_observation().
    """
    root = Path(project_root).expanduser().resolve()
    data_dir = root if root.name.lower() == "data" else root / "data"
    existing_databases = [
        (database, data_dir / database)
        for database in CHECKPOINT_DATABASES
        if (data_dir / database).is_file()
    ]
    if not existing_databases:
        # No checkpoint data means no serializer dependency is needed.
        # This keeps ordinary user_memory.db observations independently readable.
        return [], {}, []

    if serializer is None:
        try:
            serializer = _load_serializer()
        except Exception as exc:
            return [], {}, [
                f"checkpoint serializer: {type(exc).__name__}: {str(exc)[:240]}"
            ]

    records: OrderedDict[str, dict[str, Any]] = OrderedDict()
    provenance: dict[str, list[dict[str, str]]] = defaultdict(list)
    errors: list[str] = []
    sequence = 0

    def add_pair(
        question: Any,
        answer: Any,
        *,
        database: str,
        thread_id: str,
        checkpoint_id: str,
        source_kind: str,
    ) -> None:
        nonlocal sequence
        q = _extract_text(question)
        a = _extract_text(answer)
        if len(q) < 8 or len(a) < 20:
            return
        pair = {
            "session_id": str(session_id),
            "question": q[:3000],
            "answer": a[:6000],
        }
        source_hash = _pair_hash(pair)
        source_ref = (
            f"data/{database}#thread_id={thread_id}"
            f"&checkpoint_id={checkpoint_id}"
        )
        ref = {
            "source_ref": source_ref,
            "source_class": source_kind,
            "database": database,
            "thread_id": thread_id,
            "checkpoint_id": checkpoint_id,
        }
        if source_hash not in records:
            sequence += 1
            records[source_hash] = {
                "pair": pair,
                "sequence": sequence,
            }
        if ref not in provenance[source_hash] and len(provenance[source_hash]) < 12:
            provenance[source_hash].append(ref)

    for database, db_path in existing_databases:
        connection = None
        try:
            connection = connect_sqlite_readonly(db_path, timeout=5, query_only=True)
            tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

            if "checkpoints" in tables:
                rows = connection.execute(
                    "SELECT rowid,thread_id,checkpoint_id,type,checkpoint "
                    "FROM checkpoints ORDER BY rowid LIMIT ?",
                    (int(max_rows_per_database),),
                ).fetchall()
                for row in rows:
                    decoded = _decode(serializer, row["type"], row["checkpoint"])
                    if not isinstance(decoded, dict):
                        continue
                    values = decoded.get("channel_values")
                    if not isinstance(values, dict):
                        continue
                    thread_id = str(row["thread_id"] or "")
                    checkpoint_id = str(row["checkpoint_id"] or "")
                    source_kind = _source_class(thread_id)

                    question = _extract_text(values.get("question"))
                    if not question and isinstance(values.get("__start__"), dict):
                        question = _extract_text(values["__start__"].get("question"))
                    answer = _extract_text(values.get("answer"))

                    if question and answer:
                        add_pair(
                            question, answer,
                            database=database,
                            thread_id=thread_id,
                            checkpoint_id=checkpoint_id,
                            source_kind=source_kind,
                        )

                    for history_question, history_answer in _history_pairs(
                        values.get("history")
                    ):
                        add_pair(
                            history_question, history_answer,
                            database=database,
                            thread_id=thread_id,
                            checkpoint_id=checkpoint_id,
                            source_kind=source_kind,
                        )

            if "writes" in tables:
                rows = connection.execute(
                    "SELECT rowid,thread_id,checkpoint_id,channel,type,value "
                    "FROM writes "
                    "WHERE channel IN ('question','answer','__start__.question','__start__.answer') "
                    "ORDER BY rowid LIMIT ?",
                    (int(max_rows_per_database),),
                ).fetchall()
                grouped: dict[tuple[str, str], dict[str, Any]] = defaultdict(dict)
                for row in rows:
                    channel = str(row["channel"] or "")
                    decoded = _decode(serializer, row["type"], row["value"])
                    if decoded is None:
                        continue
                    key = (str(row["thread_id"] or ""), str(row["checkpoint_id"] or ""))
                    if channel.endswith("question"):
                        grouped[key]["question"] = decoded
                    elif channel.endswith("answer"):
                        grouped[key]["answer"] = decoded

                for (thread_id, checkpoint_id), values in grouped.items():
                    if values.get("question") and values.get("answer"):
                        add_pair(
                            values["question"], values["answer"],
                            database=database,
                            thread_id=thread_id,
                            checkpoint_id=checkpoint_id,
                            source_kind=_source_class(thread_id),
                        )

        except Exception as exc:
            errors.append(
                f"{database}: {type(exc).__name__}: {str(exc)[:240]}"
            )
        finally:
            if connection is not None:
                connection.close()

    ordered = sorted(records.values(), key=lambda item: item["sequence"])
    pairs = [item["pair"] for item in ordered]
    return pairs, dict(provenance), errors


def install(namespace: dict[str, Any]) -> dict[str, Any]:
    """Install the bridge by wrapping only the existing P5 interaction reader."""
    service_class = namespace.get("AutonomousRSIService")
    if service_class is None:
        raise RuntimeError("AutonomousRSIService class not found in module namespace")
    if getattr(service_class, "_p5_checkpoint_bridge_installed", False):
        return {"installed": True, "already_installed": True}

    original_read = service_class._read_recent_interactions
    original_observe = service_class._observe_and_feedback

    def read_with_checkpoints(self, session_id: str, limit: int):
        safe_limit = max(1, int(limit))
        try:
            base_pairs = original_read(self, session_id, max(safe_limit, 5000))
        except Exception:
            base_pairs = []

        checkpoint_pairs, provenance, errors = read_checkpoint_interactions(
            self.root, session_id
        )
        merged: list[dict[str, str]] = []
        seen: set[str] = set()

        for raw in list(base_pairs) + list(checkpoint_pairs):
            if not isinstance(raw, dict):
                continue
            pair = {
                "session_id": str(session_id),
                "question": _extract_text(raw.get("question"))[:3000],
                "answer": _extract_text(raw.get("answer"))[:6000],
            }
            # The user-memory lane contains live conversations, where concise
            # assistant replies are valid observations (and may need to be
            # reserved from feedback if their question is a Holdout question).
            # Historical checkpoint pairs retain their stricter >=20-character
            # answer requirement in read_checkpoint_interactions.add_pair().
            if len(pair["question"]) < 8 or not pair["answer"]:
                continue
            key = _pair_hash(pair)
            if key in seen:
                continue
            seen.add(key)
            merged.append(pair)

        self._p5_checkpoint_bridge_available = len(checkpoint_pairs)
        self._p5_checkpoint_bridge_errors = errors
        self._p5_checkpoint_bridge_provenance = provenance

        if getattr(self, "_p5_checkpoint_bridge_observation_mode", False):
            pending: list[dict[str, str]] = []
            selected_sources: dict[str, list[dict[str, str]]] = {}
            for pair in merged:
                source_hash = _pair_hash(pair)
                if self.ledger.has_observation(source_hash):
                    continue
                pending.append(pair)
                if source_hash in provenance:
                    selected_sources[source_hash] = provenance[source_hash]
                if len(pending) >= safe_limit:
                    break
            self._p5_checkpoint_bridge_selected_sources = selected_sources
            return pending

        return merged[-safe_limit:]

    def observe_with_checkpoints(self, policy, p5, judge, summary):
        self._p5_checkpoint_bridge_observation_mode = True
        self._p5_checkpoint_bridge_selected_sources = {}
        try:
            return original_observe(self, policy, p5, judge, summary)
        finally:
            self._p5_checkpoint_bridge_observation_mode = False
            selected = getattr(
                self, "_p5_checkpoint_bridge_selected_sources", {}
            )
            summary["historical_checkpoint_pairs_available"] = int(
                getattr(self, "_p5_checkpoint_bridge_available", 0)
            )
            summary["historical_checkpoint_observation_sources"] = [
                {
                    "source_hash": source_hash,
                    "sources": sources,
                }
                for source_hash, sources in selected.items()
            ]
            errors = getattr(self, "_p5_checkpoint_bridge_errors", [])
            if errors:
                summary["historical_checkpoint_read_errors"] = errors

    service_class._read_recent_interactions = read_with_checkpoints
    service_class._observe_and_feedback = observe_with_checkpoints
    service_class._p5_checkpoint_bridge_installed = True
    return {"installed": True, "already_installed": False}
