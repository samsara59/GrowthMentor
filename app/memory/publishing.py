"""Versioned outbound operations. The local export permission is never used to publish."""

from contextlib import closing
from html import escape
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from app.signoff_mode import require_write_allowed
from app.core.value_codec import sha256_json, sha256_text, utc_iso_z
from app.memory import content_drafts as posts
from app.memory.workspace_records import (
    add_revision,
    current_entry,
    require_entry,
    revise,
    transaction,
)

RECEIPT = "publication_receipt"
WECHAT, RED = posts.CHANNELS
_API = {
    "upload": "draft/add",
    "inspect": "draft/get",
    "submit": "freepublish/submit",
    "poll": "freepublish/get",
}
_UNKNOWN = "结果待核对"


def _config(channel):
    if channel not in posts.CHANNELS:
        raise ValueError("请选择支持的渠道。")
    name = "WECHAT" if channel == WECHAT else "XHS"
    return (
        os.getenv("GM_" + name + "_APP_KEY", "").strip(),
        os.getenv("GM_" + name + "_ACCESS_TOKEN", "").strip(),
    )


def destination(channel):
    return _config(channel)[0]


def _credentials(channel, account):
    require_write_allowed("平台授权与发布")
    name, token = _config(channel)
    if not token or not re.fullmatch(r"[a-zA-Z0-9_-]{3,100}", name) or account != name:
        raise PermissionError("请核对渠道、目标账号和运行环境中的授权信息。")
    return token


def _post(action, body, token):
    # Direct HTTPS, fixed host. Never forward a token via redirects or log URLs.
    route = "/cgi-bin/" + _API[action] + "?" + urlencode({"access_token": token})
    with closing(HTTPSConnection("api.weixin.qq.com", timeout=15)) as conn:
        conn.request(
            "POST",
            route,
            json.dumps(body, ensure_ascii=False).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("没有平台确认。")
        payload = response.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise ValueError("响应过大。")
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("无效响应。")
        return data


def _article(fields, cover):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{3,256}", cover):
        raise ValueError("请填写公众号已有的封面素材 ID。")
    lines = posts.format_post(fields).split("\n\n", 1)[1].splitlines()
    return dict(
        title=fields["title"],
        content="".join("<p>" + escape(line) + "</p>" for line in lines if line.strip()),
        thumb_media_id=cover,
    )


def receipt_key(row, account):
    return "publication:" + sha256_json([row["entry_id"], row["fields"]["digest"], account])


def _base(row, account):
    f = row["fields"]
    return dict(
        title=f["title"],
        channel=f["channel"],
        account=account,
        draft=row["entry_id"],
        draft_revision=row["revision"],
        digest=f["digest"],
    )


def _check(conn, row, channel):
    f = posts._locked(conn, row)
    if f["channel"] != channel or any(c in f["title"] for c in "\n\r"):
        raise ValueError("请核对渠道，标题应为单行。")
    return f


def _verify_remote(f, receipt, token):
    try:
        expected = _article(f, receipt["cover"])
        result = _post("inspect", {"media_id": receipt["media_id"]}, token)
        articles = result["news_item"]
        if len(articles) == 1 and all(articles[0][k] == v for k, v in expected.items()):
            return
    except (OSError, HTTPException, KeyError, ValueError, TypeError, IndexError, RecursionError):
        pass
    raise ValueError("平台草稿无法核实或已变化，已停止发布。请先核对后台内容和封面。")


def wechat(path, row, account, action, *, cover="", confirmed=False):
    """Reserve each non-idempotent step before I/O. Unknown results never auto-retry."""
    if confirmed is not True or action not in {"upload", "submit"}:
        raise PermissionError("需要单独确认本次对外操作。")
    token = _credentials(WECHAT, account)
    key = receipt_key(row, account)
    with transaction(path) as conn:
        f = _check(conn, row, WECHAT)
        prior = current_entry(conn, RECEIPT, key)
        if action == "upload":
            if prior and prior["fields"]["status"] != "上传被拒":
                raise ValueError("本版已请求上传，请先核对回执。")
            body = dict(articles=[_article(f, cover)])
        else:
            if not prior or prior["fields"]["status"] not in ("平台草稿", "提交被拒"):
                raise ValueError("请先上传并核对平台草稿或已有回执。")
            body = {"media_id": prior["fields"]["media_id"]}
    if action == "submit":
        _verify_remote(f, prior["fields"], token)
    with transaction(path) as conn:
        _check(conn, row, WECHAT)
        if prior:
            if require_entry(conn, RECEIPT, key) != prior:
                raise ValueError("回执已更新，请刷新。")
            revise(
                conn,
                prior,
                action=action,
                status=_UNKNOWN,
                confirmed_at=utc_iso_z(),
                code=None,
                cover=cover if action == "upload" else prior["fields"]["cover"],
            )
        else:
            if current_entry(conn, RECEIPT, key):
                raise ValueError("已有请求，请检查回执。")
            add_revision(
                conn,
                RECEIPT,
                dict(
                    _base(row, account),
                    action=action,
                    status=_UNKNOWN,
                    cover=cover,
                    confirmed_at=utc_iso_z(),
                ),
                entry_id=key,
            )
        reserved = require_entry(conn, RECEIPT, key)
    try:
        result = _post(action, body, token)
        code = result.get("errcode", 0)
        field = "media_id" if action == "upload" else "publish_id"
        identifier = result.get(field)
        if type(code) is int and code > 0:
            changes = dict(status="上传被拒" if action == "upload" else "提交被拒", code=code)
        elif (
            type(code) is int
            and code == 0
            and type(identifier) in (str, int)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", str(identifier))
        ):
            changes = {
                field: str(identifier),
                "status": "平台草稿" if action == "upload" else "已提交待查询",
            }
        else:
            raise ValueError("没有有效回执。")
    except (OSError, HTTPException, TypeError, ValueError, RecursionError):
        raise ValueError("平台结果未知，已阻止重复请求，请到平台核对。") from None
    with transaction(path) as conn:
        revise(conn, reserved, **changes)
    return changes["status"]


def poll(path, receipt):
    with transaction(path) as conn:
        current = require_entry(conn, RECEIPT, receipt["entry_id"])
        f = current["fields"]
        if current != receipt or f["channel"] != WECHAT or not f.get("publish_id"):
            raise ValueError("请刷新并选择已有发布编号的公众号回执。")
    token = _credentials(WECHAT, f["account"])
    try:
        data = _post("poll", {"publish_id": f["publish_id"]}, token)
        if data.get("errcode", 0) != 0 or type(data.get("publish_status")) is not int:
            raise ValueError("无状态")
        code = data["publish_status"]
    except (OSError, ValueError, HTTPException, RecursionError):
        raise ValueError("查询未获确认，请稍后再查。") from None
    status = {
        0: "平台确认发布",
        1: "发布中",
        2: "原创校验未通过",
        3: "发布失败",
        4: "平台审核未通过",
        5: "用户删除",
        6: "平台已封禁",
    }.get(code, "状态待核对")
    with transaction(path) as conn:
        receipt_data = dict(status=status, platform_status=code, checked_at=utc_iso_z())
        article_id = data.get("article_id", "")
        if (
            code == 0
            and isinstance(article_id, str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", article_id)
        ):
            receipt_data["article_id"] = article_id
        revise(conn, current, **receipt_data)
    return status


def _public_image(url):
    parts = urlsplit(url)
    domain = parts.hostname or ""
    if (
        parts.scheme != "https"
        or not re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", parts.netloc)
        or domain.endswith((".local", ".internal", ".localhost", ".lan"))
        or parts.fragment
        or parts.query
        or not parts.path.strip("/")
        or len(url) > 2048
        or re.search(r"[\s\\<>]", url)
    ):
        raise ValueError("请填写可公开访问的 HTTPS 图片地址，不含签名、参数或内网地址。")
    return url


def _verify_config(account, token):
    nonce = secrets.token_hex(16)
    stamp = str(time.time_ns() // 1_000_000)
    signature = sha256_text(f"appKey={account}&nonce={nonce}&timeStamp={stamp}" + token)
    return dict(appKey=account, nonce=nonce, timestamp=stamp, signature=signature)


def red_share(path, row, account, images, target, *, confirmed=False):
    """Export a short-lived SDK launch page. A handoff is never a publication receipt."""
    if confirmed is not True:
        raise PermissionError("请逐项确认图片和账号。")
    token = _credentials(RED, account)
    if not 1 <= len(images) <= 9:
        raise ValueError("请选择 1 至 9 张公开图片。")
    images = [_public_image(url) for url in images]
    if Path(target).suffix.lower() != ".html":
        raise ValueError("请使用新的 HTML 文件。")
    config = dict(
        shareInfo=dict(type="normal", images=images), verifyConfig=_verify_config(account, token)
    )
    data = json.dumps(config, ensure_ascii=True).replace("<", "\\u003c")
    html = (
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>分享至小红书</title><h2>分享公开图片</h2><p>请在小红书中填写文案并确认发布。</p>
<button id="send">打开小红书</button><p id="result"></p>
<script src="https://fe-static.xhscdn.com/biz-static/goten/xhs-1.0.1.js"></script>
<script>
const config="""
        + data
        + """;
document.getElementById("send").onclick=()=>{
 const result=document.getElementById("result");
 const fail=()=>{result.textContent="无法唤起，请核对授权域名、客户端或签名有效期。"};
 try {xhs.share({...config,fail})} catch(e){fail()}
};
</script></html>"""
    )
    with transaction(path) as conn:
        _check(conn, row, RED)
        with Path(target).open("x", encoding="utf8") as stream:
            stream.write(html)
        add_revision(
            conn,
            RECEIPT,
            dict(
                _base(row, account),
                status="已生成分享页，待客户端确认",
                confirmed_at=utc_iso_z(),
                media_digest=sha256_json(images),
                count=len(images),
            ),
        )


def note_link(path, receipt, url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc not in {"www.xiaohongshu.com", "xiaohongshu.com"}
        or not re.fullmatch(r"/(?:explore|discovery/item)/[a-zA-Z0-9]+/?", parts.path)
    ):
        raise ValueError("请填写小红书公开笔记的原始链接。")
    with transaction(path) as conn:
        if (
            require_entry(conn, RECEIPT, receipt["entry_id"]) != receipt
            or receipt["fields"]["channel"] != RED
        ):
            raise ValueError("请刷新并选择小红书分享记录。")
        revise(
            conn,
            receipt,
            status="用户登记链接，未经平台验证",
            url="https://" + parts.netloc + parts.path,
        )
