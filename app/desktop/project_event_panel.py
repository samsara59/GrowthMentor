"""Real project-change watcher. No fake telemetry or recurring ticket creation."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import CommandQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.signoff_mode import p8_signoff_mode

MARKER = "GM_PROJECT_EVENTS_JSON:"


class ProjectEventJob(CommandQThread):
    completed = Signal(object)
    error_limit = 400

    def send_result(self, result):
        self.completed.emit(result)

    def execute(self):
        return invoke_gateway(
            "app.desktop.project_event_gateway", MARKER, {'operation': self.operation},
            timeout=100, error_limit=650,
            missing="没有收到结构化事件结果", failure="项目事件扫描失败",
            ensure_ascii=True, hide_window=True, stdout_fallback=False,
        )


class ProjectEventPanel(QWidget):
    scan_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        self._operation = ""
        self._p8_signoff = p8_signoff_mode()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "项目事件：首次扫描仅建立基线；后续 Git 提交或指定状态文件变化才生成事件。"
            "\n未经授权仅观察，有效授权内自动执行；普通成功不要求人工审批。"
        ))
        controls = QHBoxLayout()
        self.auto = QCheckBox("窗口开启时每 2 分钟检查项目变化")
        self.auto.setChecked(not self._p8_signoff)
        if self._p8_signoff:
            self.auto.setEnabled(False)
            self.auto.setToolTip("P8 人工验收模式：禁止自动扫描")
            self.scan_button_text = "手动扫描变化（不创建或执行工单）"
        else:
            self.scan_button_text = "立即扫描项目并处理已授权任务"
        self.scan_button = QPushButton(self.scan_button_text)
        controls.addWidget(self.auto)
        controls.addStretch(1)
        controls.addWidget(self.scan_button)
        layout.addLayout(controls)
        self.summary = QLabel("等待首次项目扫描…")
        layout.addWidget(self.summary)
        self.sources = QTableWidget(0, 3)
        self.sources.setHorizontalHeaderLabels(["项目", "本次扫描状态", "变化信号 / 说明"])
        layout.addWidget(self.sources, 1)
        layout.addWidget(QLabel("最近变化：以下数据来自项目注册表和本地 SQLite 审计记录"))
        self.events = QTableWidget(0, 5)
        self.events.setHorizontalHeaderLabels(["项目", "事件状态", "变化证据", "工单 ID", "记录时间"])
        layout.addWidget(self.events, 2)
        for table in (self.sources, self.events):
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.horizontalHeader().setStretchLastSection(True)
        self.scan_button.clicked.connect(self.scan)
        self.timer = QTimer(self)
        self.timer.setInterval(120000)
        self.timer.timeout.connect(self._periodic_scan)
        if not self._p8_signoff:
            self.timer.start()
            QTimer.singleShot(0, self.scan)

    @staticmethod
    def _fill(table, rows):
        table.setRowCount(len(rows))
        for i, values in enumerate(rows):
            for j, value in enumerate(values):
                table.setItem(i, j, QTableWidgetItem(str(value)))

    def _periodic_scan(self):
        if self.auto.isChecked():
            self.scan()

    def scan(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._busy:
            return
        self._busy = True
        self._operation = "scan" if self._p8_signoff else "cycle"
        self.scan_button.setEnabled(False)
        self.job = ProjectEventJob(self._operation, self)
        self.job.completed.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _done(self, data):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._operation == "scan":
            scans = data if isinstance(data, list) else []
            changes = sum(x.get("status") == "observed" for x in scans)
            errors = sum(x.get("status") == "error" for x in scans)
            baselines = sum(x.get("status") == "baseline" for x in scans)
            self.summary.setText(
                f"被动验收扫描：项目 {len(scans)} 个、变化 {changes} 项、"
                f"首次基线 {baselines} 项、失败 {errors} 项；未创建或执行工单。"
            )
            self._fill(self.sources, [
                [x.get("project_id", ""), x.get("status", "unknown"),
                 x.get("changed_signals", "无变化")]
                for x in scans
            ])
            self._fill(self.events, [])
            if errors:
                self.summary.setToolTip(str([x for x in scans if x.get("status") == "error"])[:800])
            return

        if self._operation == "cycle":
            scans = data.get("scans", [])
            changes = sum(x.get("status") in ("queued", "observed") for x in scans)
            errors = sum(x.get("status") == "error" for x in scans)
            baselines = sum(x.get("status") == "baseline" for x in scans)
            executed = sum(x.get("state") == "ready" for x in data.get("executed", []))
            self.summary.setText(
                f"本次检测：变化 {changes} 项、首次基线 {baselines} 项、完成工单 {executed} 项"
                f"、扫描失败 {errors} 项。无变化不产生工单。"
            )
            event_data = data.get("events", {})
            if errors:
                failed = [x for x in scans if x.get("status") == "error"]
                self.summary.setToolTip(str(failed)[:800])
            self.scan_finished.emit()
        else:
            event_data = data
        self._fill(self.sources, [
            [x["project_id"], x["sequence"], x["updated_at"]]
            for x in event_data.get("sources", [])
        ])
        self._fill(self.events, [
            [x["project_id"], x["state"], x["changed_signals"],
             (x["ticket_id"] or "仅观察")[:16], x["created_at"]]
            for x in event_data.get("events", [])
        ])

    def _failed(self, error):
        self.summary.setText("项目事件扫描失败：" + error[:280])

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._busy = False
        self.scan_button.setEnabled(True)
