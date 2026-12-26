"""Read-only inventory and preview for an exported Joplin Markdown folder.

This module deliberately does not connect to Joplin's SQLite database, mutate
source files, import records into the GrowthMentor database, or hash every byte
in a large archive. It scans filesystem metadata and reads a selected note only
when the user requests a preview.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class MarkdownFileInfo:
    path: Path
    relative_path: str
    title: str
    size_bytes: int
    modified_at: datetime


@dataclass(frozen=True)
class FolderScanReport:
    root: Path
    markdown_files: tuple[MarkdownFileInfo, ...]
    markdown_count: int
    other_file_count: int
    total_file_count: int
    total_bytes: int
    truncated: bool
    attachments: tuple[Path, ...] = ()


def scan_markdown_tree(root: str | Path, *, max_files: int = 100_000) -> FolderScanReport:
    """Inventory a Joplin export folder without reading note bodies or writing files."""
    base = Path(root).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        raise NotADirectoryError(f"所选路径不是有效文件夹：{base}")
    if max_files < 1:
        raise ValueError("max_files 必须大于 0")

    markdown: list[MarkdownFileInfo] = []
    other_count = 0
    attachments = []
    total_count = 0
    total_bytes = 0
    truncated = False

    def incomplete(error):
        nonlocal truncated
        truncated = True

    for current, directories, filenames in os.walk(
        base, topdown=True, followlinks=False, onerror=incomplete
    ):
        current_path = Path(current)
        safe_directories = []
        for name in directories:
            child = current_path / name
            try:
                if not child.is_symlink() and child.resolve() == child.absolute():
                    safe_directories.append(name)
            except OSError:
                truncated = True
                continue
        directories[:] = safe_directories

        for filename in filenames:
            file_path = current_path / filename
            try:
                if file_path.is_symlink():
                    continue
                info = file_path.stat(follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    continue
            except OSError:
                truncated = True
                continue

            if total_count >= max_files:
                truncated = True
                break

            total_count += 1
            total_bytes += int(info.st_size)
            suffix = file_path.suffix.lower()
            if suffix in {".md", ".markdown"}:
                try:
                    relative = file_path.relative_to(base).as_posix()
                except ValueError:
                    relative = file_path.name
                markdown.append(
                    MarkdownFileInfo(
                        path=file_path,
                        relative_path=relative,
                        title=file_path.stem,
                        size_bytes=int(info.st_size),
                        modified_at=datetime.fromtimestamp(info.st_mtime),
                    )
                )
            else:
                other_count += 1
                if any(
                    part.casefold() in {"_resources", "resources"}
                    for part in file_path.relative_to(base).parts[:-1]
                ):
                    attachments.append(file_path)
        if truncated:
            break

    markdown.sort(key=lambda item: item.modified_at, reverse=True)
    return FolderScanReport(
        root=base,
        markdown_files=tuple(markdown),
        markdown_count=len(markdown),
        other_file_count=other_count,
        total_file_count=total_count,
        total_bytes=total_bytes,
        truncated=truncated,
        attachments=tuple(attachments),
    )


def read_markdown_preview(
    path: str | Path,
    *,
    max_bytes: int = 64 * 1024,
    max_chars: int = 16_000,
) -> tuple[str, bool]:
    """Read a bounded UTF-8 preview of one selected Markdown note."""
    target = Path(path).expanduser().resolve(strict=True)
    if not target.is_file() or target.suffix.lower() not in {".md", ".markdown"}:
        raise ValueError("预览目标必须是 Markdown 文件")
    if max_bytes < 1 or max_chars < 1:
        raise ValueError("预览上限必须大于 0")
    with target.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    truncated = len(raw) > max_bytes
    text = raw[:max_bytes].decode("utf-8-sig", errors="replace")
    if len(text) > max_chars:
        text = text[:max_chars]
        truncated = True
    return text, truncated


def human_size(size_bytes: int) -> str:
    value = float(max(0, size_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"
