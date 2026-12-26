"""Operator-requested diagnostics. Never send user content or use cloud fallback."""

from __future__ import annotations
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
from urllib.parse import urlsplit

from app.core.paths import get_data_dir, get_books_dir, get_config_dir
from app.desktop.workspace_sources import scan
from app.modeling.providers import OllamaProvider


def check_model():
    try:
        provider = OllamaProvider()
        url = urlsplit(provider.base_url)
        if (
            url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
        ):
            return "配置指向非本机或含私密参数，已跳过连接"
        conn = (HTTPSConnection if url.scheme == "https" else HTTPConnection)(
            url.hostname, url.port, timeout=2
        )
        try:
            conn.request("GET", url.path.rstrip("/") + "/api/tags")
            response = conn.getresponse()
            if response.status != 200:
                return f"模型列表请求未成功 · HTTP {response.status}"
            payload = json.loads(response.read(1_000_000))
        finally:
            conn.close()
        models = {m["name"] for m in payload["models"] if isinstance(m.get("name"), str)}
        if provider.default_model in models or provider.default_model + ":latest" in models:
            return "本机服务可访问，已找到配置的对话模型"
        return "本机服务可访问，未找到配置的对话模型"
    except (OSError, TypeError, KeyError, ValueError, AttributeError, HTTPException) as exc:
        return f"本机模型服务不可用或配置无效 · {type(exc).__name__}"


def diagnose(root):
    lines = []
    for label, folder in [
        ("数据", get_data_dir(root)),
        ("配置", get_config_dir(root)),
        ("书籍", get_books_dir(root)),
    ]:
        lines.append(f"{label} · {folder} · " + ("可定位" if folder.is_dir() else "目录缺失"))
    lines.extend(
        ["", "模型网关 · " + check_model(), "仅检查本地模型清单，未执行推理或调用云端。", ""]
    )
    sources = scan(root, display=True, limit=1)["sources"]
    for key, meta in sources.items():
        status = meta["provider_status"]
        label = {
            "READY": "可读",
            "READ_ERROR": "读取失败",
            "SOURCE_MISSING": "来源缺失",
            "SCHEMA_MISSING": "尚未建表",
            "SCHEMA_MISMATCH": "字段不匹配",
        }.get(status, status)
        lines.append(f"{label} · {key}")
    return "\n".join(lines)
