"""Opt-in TLS inbox. No outbound calls, public file tree, or device key uploads."""

import argparse
import asyncio
import json
from pathlib import Path
import sqlite3

from app.signoff_mode import require_write_allowed
from app.ingestion.device_sync import _load, accept_envelope
from growthmentor.interfaces.api.routes import ROUTES

LIMIT = 8 * 1024 * 1024


def create_app(path, pairings):
    require_write_allowed("启动同步收件箱")
    if not Path(path).is_file():
        raise FileNotFoundError("需要已有工作台数据库。")
    keys = {}
    for file in pairings:
        cred = _load(file, 2048)
        if cred["device"] in keys:
            raise ValueError("配对设备重复。")
        keys[cred["device"]] = cred
    if not keys:
        raise ValueError("请指定配对文件。")

    async def handle(scope, receive):
        if scope.get("scheme") != "https":
            return 403, {}
        if (scope["method"], scope["path"]) != ROUTES["client_sync"]:
            return 404, {}
        headers = dict(scope["headers"])
        if headers.get(b"content-type", b"").split(b";")[0].lower() != b"application/json":
            return 415, {}
        if int(headers.get(b"content-length", b"0")) > LIMIT:
            return 413, {}
        body = bytearray()
        async with asyncio.timeout(20):
            while True:
                event = await receive()
                if event["type"] != "http.request":
                    return 400, {}
                body.extend(event.get("body", b""))
                if len(body) > LIMIT:
                    return 413, {}
                if not event.get("more_body"):
                    break
        packet = json.loads(body.decode("utf8"))
        if not isinstance(packet, dict) or set(packet) != {"device", "payload", "signature"}:
            return 400, {}
        device = packet.pop("device")
        if not isinstance(device, str) or device not in keys:
            return 403, {}
        count = await asyncio.to_thread(accept_envelope, path, packet, keys[device])
        return 200, dict(accepted=count, received=packet["signature"])

    async def app(scope, receive, send):
        if scope["type"] != "http":
            raise RuntimeError("Only HTTPS POST is supported")
        try:
            status, data = await handle(scope, receive)
        except PermissionError:
            status, data = 403, {}
        except (ValueError, TypeError, RecursionError, OverflowError):
            status, data = 400, {}
        except TimeoutError:
            status, data = 408, {}
        except (sqlite3.Error, OSError):
            status, data = 503, {}
        await send(
            dict(
                type="http.response.start",
                status=status,
                headers=[(b"content-type", b"application/json"), (b"cache-control", b"no-store")],
            )
        )
        await send(dict(type="http.response.body", body=json.dumps(data).encode()))

    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description="只接收已配对设备的签名速记，默认仅本机")
    parser.add_argument("--engine", required=True, type=Path)
    parser.add_argument("--pair", action="append", required=True, type=Path)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8443, type=int)
    args = parser.parse_args()
    uvicorn.run(
        create_app(args.engine, args.pair),
        host=args.host,
        port=args.port,
        ssl_keyfile=args.key,
        ssl_certfile=args.cert,
        proxy_headers=False,
        access_log=False,
        lifespan="off",
        limit_concurrency=12,
        ws="none",
    )


if __name__ == "__main__":
    main()
