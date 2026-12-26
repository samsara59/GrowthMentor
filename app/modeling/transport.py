"""Shared bounded HTTP transport for model providers and local runtime probes.

This module owns HTTP mechanics only. Model-specific payloads, retry policies,
JSON validation, and CPU/GPU placement remain in their respective services.
"""
from __future__ import annotations

import json
from typing import Any, Iterator, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener, urlopen


class HTTPTransportError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, body: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def _open(request: Request, timeout: float, *, bypass_proxy: bool):
    if bypass_proxy:
        return build_opener(ProxyHandler({})).open(request, timeout=timeout)
    return urlopen(request, timeout=timeout)


def request_json(
    url: str,
    payload: Mapping[str, Any] | None = None,
    *,
    timeout: float = 60,
    headers: Mapping[str, str] | None = None,
    method: str | None = None,
    bypass_proxy: bool = False,
    max_response_bytes: int = 4_000_000,
) -> dict[str, Any]:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError("URL must use http or https")
    if timeout <= 0 or max_response_bytes <= 0:
        raise ValueError("timeout and max_response_bytes must be positive")

    request_headers = {"Accept": "application/json"}
    request_headers.update(dict(headers or {}))
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = Request(
        url=url,
        data=data,
        headers=request_headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    try:
        with _open(request, timeout, bypass_proxy=bypass_proxy) as response:
            raw = response.read(max_response_bytes + 1)
        if len(raw) > max_response_bytes:
            raise HTTPTransportError(
                f"HTTP response exceeds {max_response_bytes} bytes"
            )
        value = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        try:
            body = exc.read(min(max_response_bytes, 16_384)).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        raise HTTPTransportError(
            f"HTTP {exc.code}: {body[:1200]}", status_code=exc.code, body=body
        ) from exc
    except URLError as exc:
        raise HTTPTransportError(
            f"HTTP connection failed: {getattr(exc, 'reason', exc)}",
            body=str(getattr(exc, "reason", exc)),
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise HTTPTransportError(f"HTTP transport failed: {exc}", body=str(exc)) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPTransportError(f"HTTP response is not valid UTF-8 JSON: {exc}") from exc

    if not isinstance(value, dict):
        raise HTTPTransportError("HTTP JSON response must be an object")
    return value


def iter_json_lines(
    url: str,
    payload: Mapping[str, Any],
    *,
    timeout: float = 300,
    headers: Mapping[str, str] | None = None,
    bypass_proxy: bool = False,
    max_total_bytes: int = 32_000_000,
    max_line_bytes: int = 2_000_000,
) -> Iterator[dict[str, Any]]:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError("URL must use http or https")
    request_headers = {"Content-Type": "application/json", "Accept": "application/x-ndjson"}
    request_headers.update(dict(headers or {}))
    request = Request(
        url=url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=request_headers,
        method="POST",
    )
    total = 0
    try:
        with _open(request, timeout, bypass_proxy=bypass_proxy) as response:
            for line in response:
                total += len(line)
                if total > max_total_bytes:
                    raise HTTPTransportError("NDJSON stream exceeds configured byte limit")
                if len(line) > max_line_bytes:
                    raise HTTPTransportError("NDJSON line exceeds configured byte limit")
                if not line.strip():
                    continue
                try:
                    item = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise HTTPTransportError(f"Invalid NDJSON event: {exc}") from exc
                if not isinstance(item, dict):
                    raise HTTPTransportError("NDJSON event must be an object")
                yield item
    except HTTPError as exc:
        try:
            body = exc.read(16_384).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        raise HTTPTransportError(
            f"HTTP {exc.code}: {body[:1200]}", status_code=exc.code, body=body
        ) from exc
    except URLError as exc:
        raise HTTPTransportError(
            f"HTTP stream connection failed: {getattr(exc, 'reason', exc)}",
            body=str(getattr(exc, "reason", exc)),
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise HTTPTransportError(f"HTTP stream failed: {exc}", body=str(exc)) from exc
