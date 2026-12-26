"""Shared lifecycle for the three RSI workbenches that run one job at a time."""
from PySide6.QtWidgets import QMessageBox, QWidget

from app.desktop.gateway_jobs import OperationQThread


class RSIJobPanel(QWidget):
    job_type: type[OperationQThread]
    phase: str
    busy_message: str
    failure_message: str
    block_close_while_running = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: OperationQThread | None = None
        self.snapshot: dict = {}
        self._busy = False
        self._build_ui()

    def _start(self, operation: str, payload: dict | None = None):
        if self.job is not None and self.job.isRunning():
            return
        self._set_busy(True)
        self.job = self.job_type(operation, payload, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def refresh(self):
        self._start("snapshot")

    def _set_busy(self, busy: bool):
        self._busy = busy
        for button in self._job_buttons():
            button.setEnabled(not busy)
        if busy:
            self.status_label.setText(self.busy_message)

    def _failed(self, error: str):
        self.status_label.setText(self.failure_message)
        QMessageBox.warning(self, f"{self.phase} 操作失败", error)

    def closeEvent(self, event):  # noqa: N802
        if self.block_close_while_running and self.job is not None and self.job.isRunning():
            event.ignore()
            QMessageBox.information(self, "任务仍在运行", f"请等待 {self.phase} 操作完成后再关闭窗口。")
            return
        super().closeEvent(event)
