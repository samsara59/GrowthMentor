"""Byte-stable serialization, hashing, timestamp and file helpers."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from growthmentor.core.clock import utc_iso_seconds


def utc_iso_z() -> str:
    return utc_iso_seconds().replace("+00:00", "Z")


def normalized_question(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def parse_model_json(text: str) -> Any:
    """Accept optional Markdown fences and leave schema checks to the caller."""
    cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
    return json.loads(re.sub(r"\s*```$", "", cleaned))


def strict_canonical_json(value: Any) -> str:
    """Reject unsupported types when producing policy or architecture fingerprints."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_sorted_json(path: Path, value: Any) -> None:
    """Write the indented, newline-terminated format shared by dataset exports."""
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def as_json(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (list, tuple)):
        return [as_json(v) for v in value]
    if isinstance(value, dict):
        return {str(k): as_json(v) for k, v in value.items()}
    return str(value)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def sha256_file(path: str | Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Return a file SHA-256 digest using bounded-memory streaming."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def truncate_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _clipper(name: str, default: int):
    def clip(value: Any, limit: int = default) -> str:
        text = str(value or "").replace("\x00", " ").strip()
        return text if len(text) <= limit else text[: limit - 1] + "…"

    # Preserve each public function's import name for pickling and introspection.
    clip.__name__ = clip.__qualname__ = name
    return clip


clip_text = _clipper("clip_text", 6000)
clip_text_1800 = _clipper("clip_text_1800", 1800)
clip_text_3000 = _clipper("clip_text_3000", 3000)


def sha256_file_if_exists(path: Path) -> str | None:
    return sha256_file(path) if path.is_file() else None


def sha256_text_replace(value: str) -> str:
    return sha256_bytes(value.encode("utf-8", errors="replace"))
