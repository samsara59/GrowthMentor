"""CPU/GPU resource router for GrowthMentor's Ollama judge."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[2]
LOGDIR = ROOT / "reports" / "rsi_device_router"

CPU_URL = "http://127.0.0.1:11435"
CPU_HOST = "127.0.0.1:11435"

START_LOCK = threading.Lock()


def _api_json(url, timeout=2.0):
    from app.modeling.transport import request_json
    return request_json(url, timeout=timeout, bypass_proxy=True, max_response_bytes=2_000_000)


def _alive(pid):
    if os.name != "nt" or pid <= 0:
        return False

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel.OpenProcess.restype = wintypes.HANDLE

    kernel.GetExitCodeProcess.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL

    kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False

    try:
        code = wintypes.DWORD(0)
        ok = kernel.GetExitCodeProcess(
            handle, ctypes.byref(code)
        )
        return bool(ok) and code.value == 259
    finally:
        kernel.CloseHandle(handle)


def _ollama_exe():
    found = shutil.which("ollama")
    if found:
        return found

    local = os.environ.get("LOCALAPPDATA")
    if local:
        path = (
            Path(local)
            / "Programs"
            / "Ollama"
            / "ollama.exe"
        )
        if path.is_file():
            return str(path)

    raise RuntimeError(
        "Ollama executable unavailable; CPU routing stopped"
    )


def _gpu_metrics():
    exe = shutil.which("nvidia-smi")

    if not exe and os.name == "nt":
        exe_path = (
            Path(os.environ.get(
                "ProgramFiles", r"C:\Program Files"
            ))
            / "NVIDIA Corporation"
            / "NVSMI"
            / "nvidia-smi.exe"
        )
        if exe_path.is_file():
            exe = str(exe_path)

    if not exe:
        return None

    try:
        completed = subprocess.run(
            [
                exe,
                "--query-gpu=utilization.gpu,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            ),
        )

        if completed.returncode != 0:
            return None

        records = [
            line.strip().split(",")
            for line in completed.stdout.splitlines()
            if line.strip()
        ]

        # Fail closed on unknown multi-GPU placement.
        if len(records) != 1 or len(records[0]) != 3:
            return None

        util, free, total = (
            int(float(value.strip()))
            for value in records[0]
        )

        if not (
            0 <= util <= 100
            and 0 <= free <= total
            and total > 0
        ):
            return None

        return {
            "util": util,
            "free_mib": free,
            "total_mib": total,
        }

    except (
        OSError,
        ValueError,
        subprocess.TimeoutExpired,
    ):
        return None


def _ensure_cpu_server():
    """Start an isolated CPU-only Ollama service on demand."""

    LOGDIR.mkdir(parents=True, exist_ok=True)
    state_path = LOGDIR / "cpu_server.json"

    with START_LOCK:
        ready = False

        try:
            ready = isinstance(
                _api_json(CPU_URL + "/api/version"),
                dict,
            )
        except Exception:
            pass

        if ready:
            try:
                metadata = json.loads(
                    state_path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                raise RuntimeError(
                    "Port 11435 is occupied by an unmanaged service"
                )

            if (
                metadata.get("mode") != "cpu"
                or not _alive(int(metadata.get("pid", 0)))
            ):
                raise RuntimeError(
                    "CPU Ollama service identity cannot be verified"
                )
            return

        exe = _ollama_exe()
        env = os.environ.copy()

        env.update({
            "OLLAMA_HOST": CPU_HOST,
            "CUDA_VISIBLE_DEVICES": "-1",
            "HIP_VISIBLE_DEVICES": "-1",
            "ROCR_VISIBLE_DEVICES": "-1",
            "GGML_VK_VISIBLE_DEVICES": "-1",
            "OLLAMA_VULKAN": "0",
            "OLLAMA_KEEP_ALIVE": "60s",
            "OLLAMA_MAX_LOADED_MODELS": "1",
            "OLLAMA_NUM_PARALLEL": "1",
        })

        flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

        log_path = LOGDIR / "cpu_ollama.log"

        with log_path.open("ab") as log:
            process = subprocess.Popen(
                [exe, "serve"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=flags,
                close_fds=True,
            )

        for _ in range(40):
            if process.poll() is not None:
                raise RuntimeError(
                    "CPU Ollama exited during startup; "
                    "inspect cpu_ollama.log"
                )

            try:
                response = _api_json(
                    CPU_URL + "/api/version",
                    timeout=1,
                )
                if isinstance(response, dict):
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError(
                "CPU Ollama did not become ready"
            )

        temporary = state_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({
                "pid": process.pid,
                "mode": "cpu",
                "host": CPU_HOST,
            }),
            encoding="utf-8",
        )
        os.replace(temporary, state_path)


def _verify_cpu_inference(model):
    """Reject GPU-backed results from the CPU endpoint."""

    try:
        result = _api_json(
            CPU_URL + "/api/ps",
            timeout=4,
        )
    except Exception as exc:
        raise RuntimeError(
            "Cannot verify CPU model placement"
        ) from exc

    models = result.get("models", [])

    matching = [
        item for item in models
        if item.get("name") == model
        or item.get("model") == model
    ]

    for item in matching:
        size_vram = item.get("size_vram")

        if (
            size_vram is not None
            and int(size_vram) != 0
        ):
            raise RuntimeError(
                "CPU endpoint unexpectedly used GPU memory"
            )


class RoutedOllamaClient:
    """Drop-in wrapper preserving the existing judge API."""

    def __init__(self, primary):
        self.primary = primary
        self.model = primary.model
        self.num_predict = primary.num_predict

        # Reduce GPU model residency after judge calls.
        self.primary.keep_alive = "30s"

        self._cpu_client = None
        self._last_route = "gpu"
        self._last_switch = 0.0
        self._gpu_ok_streak = 0

    def __getattr__(self, key):
        return getattr(self.primary, key)

    def _select(self):
        stats = _gpu_metrics()

        util_limit = int(os.getenv(
            "GM_RSI_GPU_BUSY_PCT", "70"
        ))
        min_free = int(os.getenv(
            "GM_RSI_GPU_MIN_FREE_MIB", "3200"
        ))

        mode = os.getenv(
            "GM_RSI_DEVICE", "auto"
        ).strip().lower()

        if mode not in {"auto", "cpu", "gpu"}:
            raise RuntimeError(
                "GM_RSI_DEVICE must be auto/cpu/gpu"
            )

        if mode != "auto":
            selection = mode
            reason = "forced_by_environment"

        elif stats is None:
            selection = "cpu"
            reason = "gpu_monitor_unavailable"

        elif (
            stats["util"] >= util_limit
            or stats["free_mib"] < min_free
        ):
            selection = "cpu"
            reason = "gpu_busy_or_insufficient_memory"

        else:
            selection = "gpu"
            reason = "gpu_available"

        # Hysteresis prevents rapid CPU/GPU oscillation.
        if (
            mode == "auto"
            and selection == "gpu"
            and self._last_route == "cpu"
        ):
            self._gpu_ok_streak += 1

            if (
                self._gpu_ok_streak < 2
                and time.monotonic() - self._last_switch < 60
            ):
                selection = "cpu"
                reason = "gpu_recovery_hysteresis"

        else:
            self._gpu_ok_streak = 0

        if selection != self._last_route:
            self._last_switch = time.monotonic()

        self._last_route = selection
        return selection, reason, stats

    def _client_cpu(self):
        _ensure_cpu_server()

        if self._cpu_client is None:
            client_class = type(self.primary)

            self._cpu_client = client_class(
                model=self.primary.model,
                base_url=CPU_URL,
                timeout=max(900, self.primary.timeout),
                num_gpu=0,
                response_format=self.primary.response_format,
                api_mode=self.primary.api_mode,
                think=self.primary.think,
                num_predict=self.num_predict,
                keep_alive="60s",
            )

        self._cpu_client.num_predict = self.num_predict
        return self._cpu_client

    def _audit(
        self, device, reason, stats, success, error=None
    ):
        try:
            LOGDIR.mkdir(parents=True, exist_ok=True)

            record = {
                "at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "device": device,
                "reason": reason,
                "gpu": stats,
                "model": self.model,
                "success": bool(success),
                "error_type": (
                    type(error).__name__
                    if error else None
                ),
            }

            path = LOGDIR / "routes.jsonl"

            with path.open(
                "a", encoding="utf-8"
            ) as log:
                log.write(
                    json.dumps(
                        record, ensure_ascii=True
                    ) + "\n"
                )

        except OSError:
            pass

    def generate(self, prompt):
        selection, reason, stats = self._select()

        if selection == "cpu":
            try:
                output = self._client_cpu().generate(
                    prompt
                )
                _verify_cpu_inference(self.model)

            except Exception as exc:
                self._audit(
                    "cpu", reason, stats, False, exc
                )
                raise

            self._audit(
                "cpu", reason, stats, True
            )
            return output

        self.primary.num_predict = self.num_predict

        try:
            output = self.primary.generate(prompt)

        except RuntimeError as exc:
            message = str(exc).lower()

            resource_failure = any(
                token in message
                for token in (
                    "out of memory",
                    "not enough vram",
                    "cuda error",
                )
            )

            if not resource_failure:
                self._audit(
                    "gpu", reason, stats, False, exc
                )
                raise

            self._audit(
                "gpu", "gpu_oom", stats, False, exc
            )

            try:
                output = self._client_cpu().generate(
                    prompt
                )
                _verify_cpu_inference(self.model)

            except Exception as cpu_exc:
                self._audit(
                    "cpu", "gpu_oom_fallback",
                    stats, False, cpu_exc
                )
                raise

            self._last_route = "cpu"
            self._last_switch = time.monotonic()

            self._audit(
                "cpu", "gpu_oom_fallback",
                stats, True
            )
            return output

        self._audit("gpu", reason, stats, True)
        return output


def status():
    result = {
        "gpu": _gpu_metrics(),
        "gpu_endpoint": "not_running",
        "cpu_endpoint": "not_running",
    }

    for name, url in (
        ("gpu", "http://127.0.0.1:11434"),
        ("cpu", CPU_URL),
    ):
        try:
            result[name + "_endpoint"] = _api_json(
                url + "/api/version"
            )
        except Exception:
            pass

    return result


if __name__ == "__main__":
    import sys

    if "--start-cpu" in sys.argv:
        _ensure_cpu_server()

    print(json.dumps(
        status(), indent=2, ensure_ascii=True
    ))