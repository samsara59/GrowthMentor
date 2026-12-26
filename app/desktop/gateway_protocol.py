"""Shared, bounded stdio protocol for desktop subprocess gateways.

Business dispatch stays in each domain gateway. This module owns only the
repeated JSON input/output envelope and its size/error contract.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from typing import Any


def _emit(marker: str, action: Callable[[], Any], error_limit: int, json_default: Any) -> int:
    try:
        result = {"ok": True, "data": action()}
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:error_limit]}"}
    print(marker + json.dumps(result, ensure_ascii=False, default=json_default))
    return 0 if result["ok"] else 1


def run_json_gateway(
    dispatch: Callable[[dict[str, Any]], Any],
    marker: str,
    *,
    max_bytes: int,
    oversize_message: str,
    error_limit: int = 1000,
    json_default: Any = str,
) -> int:
    """Read one bounded JSON request, dispatch it, and emit one marked result."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")

    def action() -> Any:
        source = sys.stdin.read(max_bytes + 1)
        if len(source) > max_bytes:
            raise ValueError(oversize_message)
        payload = json.loads(source)
        return dispatch(payload)

    return _emit(marker, action, error_limit, json_default)


def json_entrypoint(dispatch: Callable, marker: str, **options) -> Callable[[], None]:
    """Keep the CLI exit status and bounded stdio handling identical across gateways."""
    def main() -> None:
        raise SystemExit(run_json_gateway(dispatch, marker, **options))

    return main


def run_static_gateway(
    action: Callable[[], Any],
    marker: str,
    *,
    error_limit: int = 400,
    json_default: Any = None,
) -> int:
    """Emit a marked result for a read-only operation that takes no stdin."""
    return _emit(marker, action, error_limit, json_default)

_NO_INPUT = object()


def invoke_gateway(
    module: str,
    marker: str,
    payload: Any = _NO_INPUT,
    *,
    timeout: float,
    missing: str,
    failure: str,
    error_limit: int,
    exit_error: str | None = None,
    hide_window: bool = False,
    stdout_fallback: bool = True,
    ensure_ascii: bool = False,
) -> Any:
    """Run one desktop worker. Only its last marked line is a protocol response."""
    from app.desktop.data import ROOT, runtime_python

    options = {}
    if payload is not _NO_INPUT:
        options["input"] = json.dumps(payload, ensure_ascii=ensure_ascii)
    if hide_window:
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [runtime_python(), "-m", module], cwd=str(ROOT), text=True,
        capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False, **options,
    )
    line = next((s for s in reversed(proc.stdout.splitlines()) if s.startswith(marker)), None)
    if line is None:
        diagnostic = proc.stderr or (proc.stdout if stdout_fallback else "") or missing
        raise RuntimeError(diagnostic[-error_limit:])
    envelope = json.loads(line[len(marker):])
    if not envelope.get("ok"):
        raise RuntimeError(envelope.get("error", failure))
    if proc.returncode:
        # A successful-looking message alone cannot confirm a persistent write.
        raise RuntimeError(exit_error if exit_error is not None else envelope.get("error", failure))
    return envelope["data"]
