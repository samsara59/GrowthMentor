"""Project registry for GrowthMentor 2.0.

This module is deliberately read-only: it resolves registered project roots,
validates registry metadata and reports project/runtime availability. It never
runs project scripts or modifies external project directories.
"""
from __future__ import annotations

from app.modeling.transport import request_json
from app.core.paths import get_config_dir, get_project_root

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path, PureWindowsPath
from typing import Any, Mapping

ROOT = get_project_root()
CONFIG = get_config_dir(root=ROOT) / "superagent_projects.json"

_ALLOWED_ROLES = {"cognition", "practice"}
_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_ENV_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_PROJECT_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_REGISTRY_LOCK = threading.RLock()

DEFAULT_MODULES = (
    "app/agent/adaptive_mentor.py",
    "app/agent/graph_workflow.py",
    "app/brain/runtime_graph.py",
    "app/brain/execution_adapter.py",
    "app/memory/growth_store.py",
    "app/memory/store.py",
    "app/memory/practice_store.py",
    "app/knowledge/store.py",
    "app/rag/pipeline.py",
    "app/ui/adaptive_mentor_app.py",
    "app/developer/studio_app.py",
    "app/desktop/main_window.py",
    "app/superagent/governance.py",
    "app/superagent/autonomy.py",
    "app/rsi/autonomous_engine.py",
    "app/historical/service.py",
    "app/historical/matcher.py",
    "app/historical/source_ingestion.py",
    "app/desktop/autonomous_rsi_panel.py",
    "app/desktop/historical_mentor_panel.py",
)


def command(args: list[str], cwd: str | Path | None = None, timeout: int = 8) -> str | None:
    """Run one fixed, read-only inspection command; never use a shell."""
    try:
        result = subprocess.run(
            [str(part) for part in args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def _read_registry(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    try:
        raw = path.read_text(encoding="utf-8-sig")
        data = json.loads(raw)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"项目注册表不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"项目注册表 JSON 格式错误：{path}，"
            f"第 {exc.lineno} 行第 {exc.colno} 列"
        ) from exc
    if not isinstance(data, dict):
        raise ValueError("项目注册表根节点必须是 JSON 对象")
    return data


def validate_registry(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Validate and return detached project records."""
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("项目注册表 schema_version 必须为 1")

    projects = data.get("projects")
    if not isinstance(projects, list) or not projects:
        raise ValueError("projects 必须是非空列表")
    if len(projects) > 50:
        raise ValueError("项目注册表最多允许 50 个项目")

    ids: set[str] = set()
    result: list[dict[str, Any]] = []
    for index, raw in enumerate(projects):
        label = f"projects[{index}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{label} 必须是对象")

        project_id = raw.get("id")
        if not isinstance(project_id, str) or not _ID_PATTERN.fullmatch(project_id):
            raise ValueError(f"{label}.id 格式无效：只允许小写字母、数字、_、-")
        if project_id in ids:
            raise ValueError(f"项目 ID 重复：{project_id}")
        ids.add(project_id)

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise ValueError(f"{label}.name 必须为 1–120 个字符")

        role = raw.get("role")
        if role not in _ALLOWED_ROLES:
            raise ValueError(f"{label}.role 只允许 cognition 或 practice")

        configured_path = raw.get("path")
        if not isinstance(configured_path, str) or not configured_path.strip():
            raise ValueError(f"{label}.path 不能为空")
        if len(configured_path) > 2048 or "\x00" in configured_path:
            raise ValueError(f"{label}.path 长度或字符无效")

        path_env = raw.get("path_env")
        if path_env is not None:
            if not isinstance(path_env, str) or not _ENV_PATTERN.fullmatch(path_env):
                raise ValueError(f"{label}.path_env 必须是合法的大写环境变量名")

        project_type = raw.get("project_type", "general")
        if not isinstance(project_type, str) or not _PROJECT_TYPE_PATTERN.fullmatch(project_type):
            raise ValueError(f"{label}.project_type 格式无效")
        description = raw.get("description", "")
        if not isinstance(description, str) or len(description) > 500 or "\\x00" in description:
            raise ValueError(f"{label}.description 必须为不超过 500 字符的文本")
        integration = raw.get("integration")
        if integration not in (None, "scholar_rsi_readonly"):
            raise ValueError(f"{label}.integration 不在允许的只读集成列表中")

        clean = dict(raw)
        clean["id"] = project_id
        clean["name"] = name.strip()
        clean["role"] = role
        clean["path"] = configured_path.strip()
        result.append(clean)

    cognition = [p for p in result if p["role"] == "cognition"]
    if len(cognition) != 1:
        raise ValueError("注册表必须且只能有一个 cognition 核心项目")
    return result


def load_projects(config_path: str | Path = CONFIG) -> list[dict[str, Any]]:
    """Load and validate the registry while preserving its public dictionary API."""
    return validate_registry(_read_registry(config_path))


def resolve_project_path(
    item: Mapping[str, Any],
    *,
    root: str | Path = ROOT,
    environ: Mapping[str, str] | None = None,
) -> tuple[Path | None, str, str | None]:
    """Resolve a registered path.

    Returns (native_path_or_none, display_path, resolution_issue).
    Windows absolute paths are preserved, not incorrectly rebased, when this
    module is inspected from a non-Windows host.
    """
    env = os.environ if environ is None else environ
    configured = str(item["path"]).strip()
    env_key = item.get("path_env")
    selected = configured
    if env_key:
        override = env.get(str(env_key), "").strip()
        if override:
            selected = override

    selected = os.path.expandvars(os.path.expanduser(selected))
    windows_path = PureWindowsPath(selected)
    if windows_path.is_absolute() and os.name != "nt":
        return None, selected, "windows_path_on_non_windows_host"

    candidate = Path(selected).expanduser()
    root_path = Path(root).resolve()
    if not candidate.is_absolute():
        candidate = (root_path / candidate).resolve()
        try:
            candidate.relative_to(root_path)
        except ValueError as exc:
            raise ValueError(
                f"项目 {item.get('id')} 的相对路径越过 GrowthMentor 根目录"
            ) from exc
    else:
        candidate = candidate.resolve()

    return candidate, str(candidate), None


def project_status(item: Mapping[str, Any]) -> dict[str, Any]:
    """Return a bounded read-only status record for one registered project."""
    path, display_path, issue = resolve_project_path(item)
    exists = bool(path is not None and path.is_dir())
    revision = None
    git_available = False
    if exists and path is not None:
        revision = command(["git", "rev-parse", "--short", "HEAD"], path)
        git_available = revision is not None

    reason = issue
    if reason is None and not exists:
        reason = "project_directory_not_found"
    elif reason is None and not git_available:
        reason = "directory_available_git_revision_unavailable"

    return {
        "id": item["id"],
        "name": item["name"],
        "role": item["role"],
        "path": display_path,
        "configured_path": item["path"],
        "path_env": item.get("path_env"),
        "project_type": item.get("project_type", "general"),
        "description": item.get("description", ""),
        "integration": item.get("integration"),
        "exists": exists,
        "status": "available" if exists else "unavailable",
        "reason": reason,
        "revision": revision,
        "is_git_repository": git_available,
    }


def _registry_path(config_path: str | Path = CONFIG) -> Path:
    path = Path(config_path).expanduser()
    return path if path.is_absolute() else (ROOT / path)


def _write_registry(projects: list[dict[str, Any]], config_path: str | Path = CONFIG) -> None:
    """Atomically replace registry metadata; never touches registered project folders."""
    validated = validate_registry({"schema_version": 1, "projects": projects})
    path = _registry_path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"schema_version": 1, "projects": validated},
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    temporary: Path | None = None
    with _REGISTRY_LOCK:
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=path.name + ".",
                suffix=".tmp",
                dir=path.parent,
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()


def register_project(
    project: Mapping[str, Any],
    *,
    config_path: str | Path = CONFIG,
) -> dict[str, Any]:
    """Register a new practice project. The cognition core cannot be duplicated."""
    if not isinstance(project, Mapping):
        raise ValueError("project 必须是对象")
    candidate = dict(project)
    if candidate.get("role", "practice") != "practice":
        raise ValueError("只能动态注册 practice 项目；认知核心由 GrowthMentor 保留")
    candidate["role"] = "practice"
    candidate.setdefault("project_type", "general")
    candidate.setdefault("description", "")
    with _REGISTRY_LOCK:
        projects = load_projects(config_path)
        if any(item["id"] == candidate.get("id") for item in projects):
            raise ValueError(f"项目 ID 已存在：{candidate.get('id')}")
        updated = validate_registry({
            "schema_version": 1,
            "projects": projects + [candidate],
        })
        resolve_project_path(candidate)
        _write_registry(updated, config_path)
    return project_status(candidate)


def update_project(
    project_id: str,
    updates: Mapping[str, Any],
    *,
    config_path: str | Path = CONFIG,
) -> dict[str, Any]:
    """Update registered project metadata without changing its identity or role."""
    if not isinstance(updates, Mapping) or not updates:
        raise ValueError("updates 必须是非空对象")
    allowed = {"name", "path", "path_env", "project_type", "description", "integration"}
    unknown = set(updates) - allowed
    if unknown:
        raise ValueError("不允许修改字段：" + ", ".join(sorted(unknown)))
    with _REGISTRY_LOCK:
        projects = load_projects(config_path)
        updated = []
        found = None
        for item in projects:
            if item["id"] == project_id:
                found = {**item, **dict(updates)}
                updated.append(found)
            else:
                updated.append(item)
        if found is None:
            raise ValueError(f"未注册项目：{project_id}")
        validated = validate_registry({"schema_version": 1, "projects": updated})
        resolve_project_path(found)
        _write_registry(validated, config_path)
    return project_status(found)


def remove_project(
    project_id: str,
    *,
    config_path: str | Path = CONFIG,
) -> dict[str, Any]:
    """Unregister a practice project; never deletes or modifies its directory."""
    with _REGISTRY_LOCK:
        projects = load_projects(config_path)
        target = next((item for item in projects if item["id"] == project_id), None)
        if target is None:
            raise ValueError(f"未注册项目：{project_id}")
        if target["role"] == "cognition":
            raise PermissionError("不能移除唯一的 GrowthMentor 认知核心")
        remaining = [item for item in projects if item["id"] != project_id]
        _write_registry(remaining, config_path)
    return {"removed": True, "project_id": project_id, "path": target["path"],
            "directory_modified": False}


class ProjectRegistry:
    """Small mutation facade for GUI/CLI callers; project folders remain read-only."""

    def __init__(self, config_path: str | Path = CONFIG):
        self.config_path = Path(config_path)

    def list(self) -> list[dict[str, Any]]:
        return load_projects(self.config_path)

    def register(self, project: Mapping[str, Any]) -> dict[str, Any]:
        return register_project(project, config_path=self.config_path)

    def update(self, project_id: str, updates: Mapping[str, Any]) -> dict[str, Any]:
        return update_project(project_id, updates, config_path=self.config_path)

    def remove(self, project_id: str) -> dict[str, Any]:
        return remove_project(project_id, config_path=self.config_path)


def hardware_status(*, include_gpu: bool = True, include_ollama: bool = True) -> dict[str, Any]:
    """Collect optional local runtime signals; failures are represented, not raised."""
    gpu = None
    if include_gpu:
        gpu = command([
            "nvidia-smi",
            "--query-gpu=name,memory.total,memory.free,driver_version",
            "--format=csv,noheader,nounits",
        ], timeout=5)

    models = None
    ollama_status = "not_checked"
    if include_ollama:
        try:
            payload = request_json(
                "http://127.0.0.1:11434/api/ps",
                timeout=2, bypass_proxy=True, max_response_bytes=2_000_000,
            )
            models = [
                {
                    "name": model.get("name"),
                    "size_vram": model.get("size_vram"),
                }
                for model in payload.get("models", [])
                if isinstance(model, dict)
            ]
            ollama_status = "available"
        except (OSError, ValueError, urllib.error.URLError):
            ollama_status = "unavailable"

    return {
        "gpu": gpu,
        "gpu_memory_unit": "MiB",
        "ollama_status": ollama_status,
        "ollama_loaded_models": models,
        "python": sys.executable,
    }


def snapshot(
    *,
    config_path: str | Path = CONFIG,
    include_hardware: bool = True,
) -> dict[str, Any]:
    """Build the existing desktop-compatible snapshot.

    The public keys `host`, `projects`, `existing_modules`, and `hardware`
    are retained for existing desktop callers.
    """
    projects = load_projects(config_path)
    hardware = hardware_status() if include_hardware else {
        "gpu": None,
        "gpu_memory_unit": "MiB",
        "ollama_status": "not_checked",
        "ollama_loaded_models": None,
        "python": sys.executable,
    }
    return {
        "schema_version": 1,
        "host": "GrowthMentor-Agent",
        "root": str(ROOT),
        "projects": [project_status(item) for item in projects],
        "existing_modules": {
            name: (ROOT / name).is_file()
            for name in DEFAULT_MODULES
        },
        "hardware": hardware,
    }


if __name__ == "__main__":
    print(json.dumps(snapshot(), ensure_ascii=False, indent=2))
