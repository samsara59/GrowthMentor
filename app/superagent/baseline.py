"""Immutable, read-only P0 baseline capture for GrowthMentor 2.0."""
from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.superagent.registry import CONFIG, ROOT, snapshot
from app.core.value_codec import sha256_bytes as _sha256_bytes, sha256_file as _sha256_file

SCHEMA_VERSION = 1
INVENTORY_ROOTS = ("app", "config", "scripts", "tests", "docs")
ROOT_FILES = ("README.md", "requirements.txt", "pyproject.toml", "setup.cfg", "pytest.ini")
ALLOWED_SUFFIXES = {
    ".py", ".json", ".md", ".ps1", ".txt", ".toml", ".yaml",
    ".yml", ".ini", ".cfg", ".ui", ".qss",
}
EXCLUDED_PARTS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache",
    "backups", "artifacts", "data", "books", "models", "checkpoints",
    "outputs", "site-packages", "node_modules",
}
SENSITIVE_NAMES = {".env", ".env.local", ".env.production", "secrets.json"}
DB_CANDIDATES = (
    "data/user_memory.db",
    "data/knowledge.db",
    "data/superagent_engine.db",
    "data/mentor_memory.db",
)
DATA_DIR_CANDIDATES = ("data/chroma", "data/vector_store", "books")


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _safe_relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _source_inventory() -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_bytes = 0

    candidates: list[Path] = []
    for folder in INVENTORY_ROOTS:
        base = ROOT / folder
        if base.is_dir():
            candidates.extend(base.rglob("*"))
    for name in ROOT_FILES:
        path = ROOT / name
        if path.is_file():
            candidates.append(path)

    for path in sorted(candidates, key=lambda p: p.as_posix().casefold()):
        if not path.is_file():
            continue
        try:
            relative = _safe_relative(path)
        except ValueError:
            continue
        parts = set(path.relative_to(ROOT).parts)
        if parts & EXCLUDED_PARTS:
            continue
        if path.name.lower() in SENSITIVE_NAMES or path.name.lower().startswith(".env."):
            continue
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        if relative in seen:
            continue
        try:
            stat = path.stat()
            if stat.st_size > 5 * 1024 * 1024:
                continue
            file_hash = _sha256_file(path)
        except OSError:
            continue
        seen.add(relative)
        total_bytes += stat.st_size
        records.append({
            "path": relative,
            "size_bytes": stat.st_size,
            "sha256": file_hash,
        })

    return {
        "file_count": len(records),
        "total_bytes": total_bytes,
        "files": records,
        "fingerprint": _sha256_bytes(_canonical(records)),
    }


def _git_status() -> dict[str, Any]:
    def run(args: list[str]) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                check=False,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    top = run(["rev-parse", "--show-toplevel"])
    if not top:
        return {
            "available": False,
            "root": None,
            "commit": None,
            "branch": None,
            "dirty": None,
            "changed_count": None,
            "changed_files": [],
        }

    status = run(["status", "--porcelain=v1", "--untracked-files=all"]) or ""
    lines = [line for line in status.splitlines() if line.strip()]
    changed_files = []
    for line in lines[:300]:
        # Porcelain records start with two status characters and a path.
        path_text = line[3:] if len(line) > 3 else ""
        lowered = path_text.lower().replace("\\", "/")
        if any(token in lowered for token in (".env", "secret", "credential", "token")):
            path_text = "[redacted sensitive path]"
        changed_files.append({
            "status": line[:2],
            "path": path_text,
        })

    return {
        "available": True,
        "root": top,
        "commit": run(["rev-parse", "HEAD"]),
        "branch": run(["branch", "--show-current"]),
        "dirty": bool(lines),
        "changed_count": len(lines),
        "changed_files": changed_files,
        "truncated": len(lines) > len(changed_files),
    }


def _database_inventory() -> dict[str, Any]:
    databases = []
    for relative in DB_CANDIDATES:
        path = ROOT / relative
        if path.is_file():
            try:
                stat = path.stat()
                databases.append({
                    "path": relative,
                    "exists": True,
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(
                        stat.st_mtime, timezone.utc
                    ).isoformat(),
                    "inspection": "metadata_only; database contents not read",
                })
            except OSError:
                databases.append({
                    "path": relative,
                    "exists": True,
                    "inspection": "metadata_unavailable",
                })
        else:
            databases.append({
                "path": relative,
                "exists": False,
                "inspection": "not_found_in_current_source_root",
            })

    directories = []
    for relative in DATA_DIR_CANDIDATES:
        path = ROOT / relative
        directories.append({
            "path": relative,
            "exists": path.is_dir(),
            "inspection": "directory_metadata_only",
        })
    return {"databases": databases, "directories": directories}


def _dependency_inventory() -> list[dict[str, Any]]:
    requirements = ROOT / "requirements.txt"
    if not requirements.is_file():
        return []
    records = []
    for line in requirements.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or value.startswith(("-", "--")):
            continue
        name = re.split(r"[<>=!~;\[]", value, maxsplit=1)[0].strip()
        if not name:
            continue
        try:
            installed = importlib.metadata.version(name)
            status = "installed"
        except importlib.metadata.PackageNotFoundError:
            installed = None
            status = "missing"
        records.append({
            "requirement": value,
            "distribution": name,
            "installed_version": installed,
            "status": status,
        })
    return records


def build_baseline(*, include_hardware: bool = True) -> dict[str, Any]:
    """Collect a metadata-only baseline. No user database contents are opened."""
    current = snapshot(include_hardware=include_hardware)
    config_hash = None
    if CONFIG.is_file():
        config_hash = _sha256_file(CONFIG)

    dependencies = _dependency_inventory()
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "baseline_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "host": current["host"],
        "root": str(ROOT),
        "python": {
            "executable": sys.executable,
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
        },
        "projects": current["projects"],
        "existing_modules": current["existing_modules"],
        "hardware": current["hardware"],
        "registry": {
            "path": str(CONFIG),
            "schema_version": 1,
            "sha256": config_hash,
            "project_count": len(current["projects"]),
        },
        "git": _git_status(),
        "source_inventory": _source_inventory(),
        "data_inventory": _database_inventory(),
        "dependencies": dependencies,
        "dependency_summary": {
            "required_count": len(dependencies),
            "installed_count": sum(x["status"] == "installed" for x in dependencies),
            "missing_count": sum(x["status"] == "missing" for x in dependencies),
        },
        "safety": {
            "database_contents_read": False,
            "database_contents_modified": False,
            "external_project_files_modified": False,
            "model_calls": 0,
            "execution_authorization_granted": False,
        },
    }
    payload["integrity"] = _sha256_bytes(_canonical(payload))
    return payload


def verify_baseline(path: str | Path) -> dict[str, Any]:
    baseline_path = Path(path)
    try:
        data = json.loads(baseline_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"基线文件不可读取或 JSON 损坏：{baseline_path}") from exc

    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("不支持的基线版本")
    expected = data.get("integrity")
    if not isinstance(expected, str):
        raise ValueError("基线缺少 integrity 指纹")
    payload = dict(data)
    payload.pop("integrity", None)
    actual = _sha256_bytes(_canonical(payload))
    if actual != expected:
        raise ValueError("基线完整性校验失败：文件内容已变化或损坏")
    return {
        "valid": True,
        "baseline_id": data.get("baseline_id"),
        "created_at": data.get("created_at"),
        "integrity": actual,
        "file": str(baseline_path.resolve()),
    }


def create_baseline(
    output_dir: str | Path | None = None,
    *,
    include_hardware: bool = True,
) -> Path:
    destination = Path(output_dir) if output_dir is not None else ROOT / "artifacts"
    destination.mkdir(parents=True, exist_ok=True)
    payload = build_baseline(include_hardware=include_hardware)
    suffix = payload["integrity"][:10]
    filename = f"superagent_baseline_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{suffix}.json"
    target = destination / filename

    # Atomic replacement prevents a partially written baseline.
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=str(destination),
        prefix=".baseline_",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
    return target
