"""Qt worker lifecycle and argument handling for desktop gateway jobs."""
from PySide6.QtCore import QThread, Signal


class _WorkerQThread(QThread):
    failed = Signal(str)
    error_limit: int | None = None

    def execute(self):
        raise NotImplementedError

    def send_result(self, result):
        self.done.emit(result)

    def run(self):
        try:
            self.send_result(self.execute())
        except Exception as exc:
            message = str(exc)
            if self.error_limit is not None:
                message = f"{type(exc).__name__}: {message[:self.error_limit]}"
            self.failed.emit(message)


class RequestQThread(_WorkerQThread):
    def __init__(self, request, parent=None):
        super().__init__(parent)
        self.request = request


class CommandQThread(_WorkerQThread):
    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation


class CopiedPayloadQThread(_WorkerQThread):
    done = Signal(object)

    def __init__(self, payload, parent=None):
        super().__init__(parent)
        self.payload = dict(payload)


class GatewayQThread(_WorkerQThread):
    done = Signal(dict)


class PayloadQThread(GatewayQThread):
    def __init__(self, payload, parent=None):
        super().__init__(parent)
        self.payload = payload


class OperationQThread(GatewayQThread):
    def __init__(self, operation: str, payload: dict | None = None, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.payload = payload or {}

    def invoke(self, worker, timeout: int) -> dict:
        return worker({"operation": self.operation, **self.payload}, timeout=timeout)
