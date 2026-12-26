"""Signed offline capture. Pairing files stay outside the journal, UI logs and backups."""

import hmac
import json
from pathlib import Path
import re
import secrets

from app.core.value_codec import sha256_bytes, sha256_json
from app.memory.workspace_records import add_revision, transaction, current_entry, revise, entries

SCHEMA = "gm.capture.v1"


def pair(path, label, output):
    if not label.strip() or len(label) > 60 or Path(output).suffix.lower() != ".gmkey":
        raise ValueError("请填写设备名称并使用新的 .gmkey 文件。")
    key = secrets.token_bytes(32)
    device = secrets.token_hex(16)
    with transaction(path) as conn:
        add_revision(
            conn,
            "device",
            dict(
                title=label.strip(),
                device=device,
                key_hash=sha256_bytes(key),
                status="已配对",
                cursor=0,
            ),
            entry_id="device:" + device,
        )
        with Path(output).open("x", encoding="utf8") as stream:
            json.dump(dict(device=device, key=key.hex()), stream)
    return device


def _device(conn, device):
    row = current_entry(conn, "device", "device:" + device)
    if not row or row["fields"]["status"] != "已配对":
        raise PermissionError("设备未配对或已被撤销。")
    return row


def revoke(path, device):
    with transaction(path) as conn:
        revise(conn, _device(conn, device), status="已撤销")


def _load(file, limit):
    with Path(file).open("rb") as stream:
        body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError("文件过大，请分批导入。")
    data = json.loads(body.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("文件格式无效。")
    return data


def import_packet(path, packet, pairing):
    credential = _load(pairing, 2048)
    envelope = _load(packet, 8 * 1024 * 1024)
    return accept_envelope(path, envelope, credential)


def accept_envelope(path, envelope, credential):
    device = str(credential.get("device", ""))
    secret = bytes.fromhex(str(credential.get("key", "")))
    if not re.fullmatch("[a-f0-9]{32}", device) or len(secret) != 32:
        raise ValueError("设备标识或配对密钥格式无效。")
    payload = str(envelope.get("payload", "")).encode("utf8")
    signature = bytes.fromhex(str(envelope.get("signature", "")))
    if not hmac.compare_digest(hmac.digest(secret, payload, "sha256"), signature):
        raise PermissionError("设备签名与内容不一致。")
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("device") != device:
        raise ValueError("同步包格式或设备不匹配。")
    items = data.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 1000:
        raise ValueError("每批需要 1 至 1000 条记录。")
    with transaction(path) as conn:
        d = _device(conn, device)
        if not hmac.compare_digest(d["fields"]["key_hash"], sha256_bytes(secret)):
            raise PermissionError("配对文件不匹配。")
        count = 0
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not re.fullmatch("[a-f0-9]{32}", item["id"])
                or not isinstance(item.get("text"), str)
                or not 1 <= len(item["text"].strip()) <= 4000
            ):
                raise ValueError("无效的记录编号或内容。")
            identifier = item["id"]
            text = item["text"].strip()
            digest = sha256_json([identifier, text])
            # Device retries are idempotent. Same event ID with edited text remains reviewable.
            key = f"packet:{device}:{digest}"
            if current_entry(conn, "device_event", key):
                continue
            add_revision(
                conn,
                "device_event",
                dict(device=device, event=identifier, quote=text, source_hash=digest),
                entry_id=key,
            )
            count += 1
        if count:
            revise(conn, d, cursor=d["fields"]["cursor"] + count)
    return count


def incoming(path):
    active = {
        r["fields"]["device"]
        for r in entries(path, ["device"])
        if r["fields"]["status"] == "已配对"
    }
    for row in entries(path, ["device_event"]):
        f = row["fields"]
        if f["device"] in active:
            yield dict(
                entry_id="device-event:" + f["event"],
                source_ref="offline:" + f["device"] + "/" + f["event"],
                quote=f["quote"],
                source_hash=f["source_hash"],
            )
