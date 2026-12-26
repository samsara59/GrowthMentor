"""Editorial versions and explicit, local-only Markdown exports. No publishing API."""

from pathlib import Path
import re

from app.core.value_codec import sha256_json, sha256_bytes, utc_iso_z
from app.memory.workspace_records import add_revision, append_entry, transaction, current_entry

CHANNELS = ("微信公众号", "小红书")
DRAFT = "content_draft"
_PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/]|file://|/users/|/home/|(?:api[_-]?key|token|password|授权码|密码)\s*[:=：]"
    r"|\bsk-[\w-]{12,}|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|(?<!\d)\d{17}[0-9x](?!\d)|\.gmkey\b|\b(?:localhost|127\.0\.0\.1)\b)"
)


def format_post(f):
    title = f["title"]
    tags = " ".join("#" + t.lstrip("#") for t in f["tags"].split() if t.strip("#"))
    if f["channel"] == CHANNELS[0]:
        return f"# {title}\n\n{f['body']}\n\n---\n\n参考资料 · {f['reference']}\n\n{tags}".strip()
    return f"{title}\n\n{f['body']}\n\n资料来源 · {f['reference']}\n\n{tags}".strip()


def check(f):
    issues = []
    if not f["public"]:
        issues.append("资料未确认可公开")
    if not f["reference"]:
        issues.append("缺少可公开的出处")
    if _PRIVATE.search(format_post(f)):
        issues.append("检测到联系方式、私有路径或凭据特征")
    return issues


def save(path, values, previous=None):
    if previous and previous["kind"] != DRAFT:
        raise ValueError("草稿来源无效。")
    data = {
        k: str(values.get(k, "")).strip() for k in ("title", "body", "channel", "tags", "reference")
    }
    if data["channel"] not in CHANNELS or not data["title"] or not data["body"]:
        raise ValueError("请选择渠道并填写标题和正文。")
    data["public"] = values.get("public") is True
    fingerprint = sha256_json(data)
    if previous and previous["fields"]["digest"] == fingerprint:
        return previous["entry_id"]
    return append_entry(
        path,
        DRAFT,
        dict(data, digest=fingerprint, status="草稿"),
        entry_id=(previous or {}).get("entry_id"),
        revision=(previous or {}).get("revision", 0),
    )


def _locked(conn, record):
    current = current_entry(conn, DRAFT, record["entry_id"])
    if not current or current != record:
        raise ValueError("草稿版本已变化，请重新载入。")
    issues = check(current["fields"])
    if issues:
        raise ValueError("、".join(issues))
    return current["fields"]


def approve(path, record, *, confirmed=False):
    if not confirmed:
        raise PermissionError("请核对当前版本的渠道和内容。")
    with transaction(path) as conn:
        fields = _locked(conn, record)
        return add_revision(
            conn,
            DRAFT,
            dict(fields, status="允许本机导出"),
            entry_id=record["entry_id"],
            revision=record["revision"],
        )


def export(path, record, parent):
    """Recover an interrupted export only if the existing file matches its approved bytes."""
    with transaction(path) as conn:
        f = _locked(conn, record)
        if f["status"] != "允许本机导出":
            raise PermissionError("请先确认当前版本。")
        data = (format_post(f) + "\n").encode("utf8")
        digest = sha256_bytes(data)
        receipt = "editorial:" + record["entry_id"] + ":" + str(record["revision"])
        filename = f"{f['channel']}-{record['entry_id'][:8]}-v{record['revision']}-{digest[:10]}.md"
        target = Path(parent) / filename
        old = current_entry(conn, "content_export", receipt)
        if target.is_symlink():
            raise ValueError("不能导出到链接文件。")
        if old:
            if not target.is_file() or target.read_bytes() != data:
                raise ValueError("该版本已导出，请检查原目录中的文件。")
            return target
        if target.exists():
            if target.read_bytes() != data:
                raise FileExistsError("目标存在不同内容，已保留原件。")
        else:
            with target.open("xb") as stream:
                stream.write(data)
        add_revision(
            conn,
            "content_export",
            dict(
                title=f["title"],
                channel=f["channel"],
                revision=record["revision"],
                digest=digest,
                filename=filename,
                at=utc_iso_z(),
                status="本机已导出",
            ),
            entry_id=receipt,
        )
    return target
