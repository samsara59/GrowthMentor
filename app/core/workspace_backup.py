"""Consistent per-database copies, with a restore rehearsal in an isolated directory."""

from __future__ import annotations

import json
from pathlib import Path
import re
import os
import stat
from pathlib import PureWindowsPath
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from app.core.sqlite_utils import backup_sqlite, readonly_sqlite
from app.core.value_codec import sha256_file, utc_iso_z

_SCHEMA = "GrowthMentor.SQLiteBackup.v1"
_BUNDLE = "GrowthMentor.WorkspaceBackup.v2"
_SQLITE = {".db", ".sqlite", ".sqlite3"}
_CONFIGS = {"superagent_projects.json", "rsi_autonomy_policy.json", "v2/settings.example.toml"}
_ROOTS = {"config", "books", "data"}


def _linked(p):
    return p.is_symlink() or (
        os.name == "nt" and bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )


def _safe_path(folder, name):
    parts = name.split("/")
    if (
        len(parts) < 2
        or parts[0] not in _ROOTS
        or any(
            not part
            or part in (".", "..")
            or part.endswith((" ", "."))
            or ":" in part
            or chr(92) in part
            or PureWindowsPath(part).is_reserved()
            for part in parts
        )
    ):
        raise ValueError("归档路径无效")
    current = folder
    for part in parts:
        current = current / part
        if _linked(current):
            raise ValueError("备份不允许引用链接文件。")
    if not current.is_file() or not current.resolve().is_relative_to(folder.resolve()):
        raise ValueError("缺少归档文件")
    return current


def _profile(path):
    with readonly_sqlite(path, query_only=True) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("数据库完整性检查失败")
        tables = {}
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            ident = '"' + name.replace('"', '""') + '"'
            columns = db.execute(f"PRAGMA table_info({ident})").fetchall()
            tables[name] = dict(
                rows=db.execute(f"SELECT count(*) FROM {ident}").fetchone()[0],
                primary_key=[r[1] for r in sorted(columns, key=lambda r: r[5]) if r[5]],
            )
    return dict(sha256=sha256_file(path), size=path.stat().st_size, tables=tables)


def _file(folder, name):
    if not re.fullmatch(r"[\w -]+(?:[.][\w -]+)*[.]db", name):
        raise ValueError("备份文件名无效")
    p = folder / name
    if p.is_symlink() or p.resolve().parent != folder.resolve() or not p.is_file():
        raise ValueError("备份文件缺失或引用了外部文件")
    return p


def _read(folder):
    folder = Path(folder)
    manifest = folder / "manifest.json"
    if manifest.is_symlink() or manifest.stat().st_size > 8_000_000:
        raise ValueError("备份清单无效")
    data = json.loads(manifest.read_text("utf8"))
    if (
        not isinstance(data, dict)
        or data.get("schema") not in (_SCHEMA, _BUNDLE)
        or not isinstance(data.get("files"), dict)
        or not data["files"]
    ):
        raise ValueError("请选择工作台数据库备份目录。")
    for name, info in data["files"].items():
        p = (_file if data["schema"] == _SCHEMA else _safe_path)(folder, name)
        if not isinstance(info, dict) or info.get("sha256") != sha256_file(p):
            raise ValueError("备份校验失败 · " + name)
    if data["schema"] == _BUNDLE and "data/superagent_engine.db" not in data["files"]:
        raise ValueError("缺少主数据库")
    return data


def _file_profile(path):
    if path.suffix.lower() in _SQLITE:
        return _profile(path)
    return dict(size=path.stat().st_size, sha256=sha256_file(path))


def restore_copy(folder, parent):
    """Only create a fresh restore folder. Never replace the running installation."""
    data = _read(folder)
    target = Path(parent) / ("gm-restored-" + uuid4().hex)
    locate = _file if data["schema"] == _SCHEMA else _safe_path
    with TemporaryDirectory(dir=parent, prefix=".restore-") as tmp:
        stage = Path(tmp) / "files"
        for name, info in data["files"].items():
            src = locate(Path(folder), name)
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with src.open("rb") as stream, dest.open("xb") as output:
                shutil.copyfileobj(stream, output)
            if _file_profile(dest) != info:
                raise ValueError("恢复副本校验失败 · " + name)
        (stage / "verified.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
        )
        stage.rename(target)
    return target


def _publish(files, parent, schema):
    target = Path(parent) / ("gm-backup-" + uuid4().hex)
    info = {"schema": schema, "created_at": utc_iso_z(), "files": {}}
    with TemporaryDirectory(dir=parent, prefix=".backup-") as tmp:
        stage = Path(tmp) / "snapshot"
        for name, source in files.items():
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if _linked(source):
                raise ValueError("拒绝备份外部链接")
            if dest.suffix.lower() in _SQLITE:
                backup_sqlite(source, dest)
            else:
                shutil.copyfile(source, dest)
            info["files"][name] = _file_profile(dest)
            if (
                "tables" not in info["files"][name]
                and sha256_file(source) != info["files"][name]["sha256"]
            ):
                raise ValueError("备份期间文件已变化，请暂停写入后重试。")
        (stage / "manifest.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8"
        )
        restore_copy(stage, tmp)
        stage.rename(target)
    return target


def backup_databases(data_dir, engine, parent):
    """Never copy arbitrary attachments, external links, environment files or credentials files."""
    data_dir = Path(data_dir)
    engine = Path(engine)
    if not engine.is_file():
        raise FileNotFoundError("工作台数据库缺失，未创建备份。")
    files = {
        p.name: p
        for p in sorted(data_dir.glob("*.db"))
        if p.is_file()
        and not p.is_symlink()
        and p.resolve() != engine.resolve()
        and p.name != "superagent_engine.db"
    }
    files["superagent_engine.db"] = engine
    for name, source in files.items():
        if source != engine:
            _file(source.parent, name)
    return _publish(files, parent, _SCHEMA)


def _inventory(root):
    """Do not follow directory symlinks or Windows junctions."""
    for p in sorted(root.iterdir()):
        name = p.name.lower()
        if (
            _linked(p)
            or name.startswith((".", "~$"))
            or name.endswith(("-wal", "-shm", "-journal", ".key", ".pem", ".pfx", ".gmkey"))
            or name in {"credentials.json", "secrets.json", "token.json", "__pycache__"}
        ):
            continue
        if p.is_dir():
            yield from _inventory(p)
        elif p.is_file():
            yield p


def backup_workspace(root, engine, parent):
    """Include data, books and the supported non-secret project configuration."""
    from app.core.paths import get_data_dir, get_books_dir, get_config_dir

    if not engine.is_file():
        raise FileNotFoundError("主数据库缺失。")
    folders = {
        "data": get_data_dir(root),
        "books": get_books_dir(root),
        "config": get_config_dir(root),
    }
    files = {}
    for prefix, folder in folders.items():
        if not folder.is_dir():
            raise FileNotFoundError(f"{prefix} 目录缺失，无法执行资料备份。")
        if Path(parent).resolve().is_relative_to(folder.resolve()):
            raise ValueError("目标不能在资料目录中，请另选位置。")
        for source in _inventory(folder):
            rel = source.relative_to(folder).as_posix()
            if prefix == "config" and rel not in _CONFIGS:
                continue
            if source.resolve() != engine.resolve():
                files[prefix + "/" + rel] = source
    files["data/superagent_engine.db"] = engine
    return _publish(files, parent, _BUNDLE)
