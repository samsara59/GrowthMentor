"""Run an explicit desktop operation without blocking Qt painting or navigation events."""

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QProgressBar


class _Job(QThread):
    def __init__(self, parent, operation):
        super().__init__(parent)
        self.operation = operation
        self.error = None

    def run(self):
        try:
            self.result = self.operation()
        except Exception as error:
            self.error = error


class _Progress(QDialog):
    def reject(self):
        if not self.job.isRunning():
            super().reject()


def run_local(parent, title, operation):
    """Workers may only return plain data. Widgets stay on the main thread."""
    dialog = _Progress(parent)
    dialog.setWindowTitle(title)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(title + "，请稍候…"))
    bar = QProgressBar()
    bar.setMinimumWidth(300)
    bar.setRange(0, 0)
    layout.addWidget(bar)
    job = dialog.job = _Job(dialog, operation)
    job.finished.connect(dialog.accept, Qt.ConnectionType.QueuedConnection)
    job.start()
    dialog.exec()
    job.wait()
    dialog.deleteLater()
    if job.error is not None:
        raise job.error
    return job.result
