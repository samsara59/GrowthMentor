"""Central, side-effect-free path resolution for GrowthMentor-Agent.

Environment overrides:
- GM_PROJECT_ROOT: project checkout root.
- GM_DATA_DIR: runtime data and databases.
- GM_BOOKS_DIR: source-document library.
- GM_ARTIFACTS_DIR: model/evaluation artifacts.
- GM_REPORTS_DIR: generated reports.
- GM_CONFIG_DIR: runtime configuration.

Relative override values are resolved against the selected project root.
This module never creates directories or moves files.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Mapping


_PACKAGE_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _environment(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _expand_path(value: str, root: Path) -> Path:
    expanded = os.path.expandvars(os.path.expanduser(value.strip()))
    candidate = Path(expanded)
    if not candidate.is_absolute():
        candidate = root / candidate
    return candidate.resolve()


def get_project_root(environ: Mapping[str, str] | None = None) -> Path:
    """Return the active project root without creating or changing anything."""
    env = _environment(environ)
    configured = env.get("GM_PROJECT_ROOT", "").strip()
    if configured:
        expanded = Path(os.path.expandvars(os.path.expanduser(configured)))
        if not expanded.is_absolute():
            raise ValueError("GM_PROJECT_ROOT must be an absolute path")
        return expanded.resolve()
    return _PACKAGE_PROJECT_ROOT


def _get_directory(
    env_key: str,
    default_name: str,
    *,
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    env = _environment(environ)
    project_root = Path(root).expanduser().resolve() if root is not None else get_project_root(env)
    configured = env.get(env_key, "").strip()
    if configured:
        return _expand_path(configured, project_root)
    return (project_root / default_name).resolve()


def get_data_dir(
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    return _get_directory("GM_DATA_DIR", "data", root=root, environ=environ)


def get_books_dir(
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    return _get_directory("GM_BOOKS_DIR", "books", root=root, environ=environ)


def get_artifacts_dir(
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    return _get_directory("GM_ARTIFACTS_DIR", "artifacts", root=root, environ=environ)


def get_reports_dir(
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    return _get_directory("GM_REPORTS_DIR", "reports", root=root, environ=environ)


def get_config_dir(
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    return _get_directory("GM_CONFIG_DIR", "config", root=root, environ=environ)

def get_data_path(
    *parts: str,
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Resolve a path inside the configured data directory without side effects.

    Canonical entry point for databases, vector stores, runtime state, and
    structured data. It deliberately does not create directories.
    """
    def _is_unsafe_component(part: str) -> bool:
        if not isinstance(part, str) or not part or "\x00" in part:
            return True
        # Check both path grammars. On Windows, Path("/rooted/path") is
        # rooted but is_absolute() may be False because it has no drive.
        win = PureWindowsPath(part)
        posix = PurePosixPath(part)
        if win.drive or win.root or posix.is_absolute():
            return True
        if ".." in win.parts or ".." in posix.parts:
            return True
        return False

    if any(_is_unsafe_component(part) for part in parts):
        raise ValueError("Data path components must be non-empty relative paths")
    return get_data_dir(root=root, environ=environ).joinpath(*parts)


def get_vector_store_dir(
    name: str = "chroma",
    *,
    root: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Resolve a named vector-store directory beneath the configured data dir."""
    if (
        not isinstance(name, str)
        or not name
        or Path(name).is_absolute()
        or ".." in Path(name).parts
    ):
        raise ValueError("Vector-store name must be a non-empty relative path")
    return get_data_path(name, root=root, environ=environ)
