"""P1.3F.1: present verified-source status reports, not claimed business success."""
import json
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QPlainTextEdit,
                               QVBoxLayout, QWidget)
from app.desktop.gateway_jobs import RequestQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.signoff_mode import p8_signoff_mode
from app.desktop.professional_gateway import MARKER


class ProfessionalJob(RequestQThread):
    done = Signal(object)
    error_limit = 400

    def execute(self):
        return invoke_gateway(
            "app.desktop.professional_gateway", MARKER, self.request,
            timeout=40, error_limit=400,
            missing="No report returned", failure="Report operation failed",
            ensure_ascii=True, hide_window=True, stdout_fallback=False,
        )


class ProfessionalPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        self._operation = ""
        self.reports = []
        self._p8_signoff = p8_signoff_mode()
        body = QVBoxLayout(self)
        body.addWidget(QLabel(
            "专业任务 · 独立规则核验：只分析已完成且有效授权的只读检查工单。"
            "\n不再次访问项目、不扣授权额度、不修改代码；“一致”不等于论文或算法效果已验证。"))
        buttons = QHBoxLayout()
        self.sweep_btn = QPushButton("整理已授权工单（无需再次审批）")
        self.refresh_btn = QPushButton("刷新报告历史")
        self.auto_sweep = QCheckBox("允许定时整理已授权工单")
        self.auto_sweep.setChecked(False)
        self.auto_sweep.setEnabled(not self._p8_signoff)
        self.summary = QLabel("尚未读取报告历史；点击“刷新报告历史”。")
        buttons.addWidget(self.sweep_btn)
        buttons.addWidget(self.refresh_btn)
        buttons.addWidget(self.auto_sweep)
        buttons.addStretch(1)
        body.addLayout(buttons)
        body.addWidget(self.summary)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["项目", "专业检查类型", "证据核验", "信号数", "报告时间"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        body.addWidget(self.table, 3)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        body.addWidget(QLabel("所选报告的证据、结论与局限"))
        body.addWidget(self.details, 2)
        self.sweep_btn.clicked.connect(lambda: self._start("sweep"))
        self.refresh_btn.clicked.connect(lambda: self._start("status"))
        self.auto_sweep.toggled.connect(self._set_auto_sweep)
        self.table.itemSelectionChanged.connect(self._show_details)
        self.timer = QTimer(self)
        self.timer.setInterval(120000)
        self.timer.timeout.connect(lambda: self._start("sweep"))
        if self._p8_signoff:
            self.sweep_btn.setEnabled(False)
            self.sweep_btn.setToolTip("P8 人工验收模式：暂不写入本地专业报告")

    def _set_auto_sweep(self, enabled: bool):
        if self._p8_signoff or getattr(self, "_gm_shutting_down", False):
            self.timer.stop()
            return
        if enabled:
            self.timer.start()
            self._start("sweep")
        else:
            self.timer.stop()

    def _start(self, operation):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._busy:
            return
        self._busy = True
        self._operation = operation
        self.sweep_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.job = ProfessionalJob({"operation": operation}, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _done(self, result):
        if self._operation == "sweep":
            self.summary.setText(
                f"新整理报告 {result.get('count', 0)} 份，合并重复来源 "
                f"{result.get('deduplicated_sources', 0)} 条；未创建工单、未扣减授权次数。")
            return
        self.reports = result.get("reports", [])
        self.table.setRowCount(len(self.reports))
        for row, item in enumerate(self.reports):
            report = item["report"]
            evaluation = item["evaluation"]
            data = (item["project_id"], report["kind"], evaluation["verdict"],
                    str(report["signal_count"]), item["created_at"])
            for col, value in enumerate(data):
                self.table.setItem(row, col, QTableWidgetItem(value))
        self.summary.setText(f"历史报告 {len(self.reports)} 份。核验的是来源/契约一致性，不是业务质量。")
        if self.reports:
            self.table.selectRow(0)
        else:
            self.details.setPlainText("尚无符合条件的已授权工单。需要先由原自主执行器完成只读检查。")

    def _show_details(self):
        row = self.table.currentRow()
        if not 0 <= row < len(self.reports):
            return
        item = self.reports[row]
        report = item["report"]
        evaluation = item["evaluation"]
        self.details.setPlainText(
            f"项目：{item['project_id']}\n"
            f"来源工单：{item['source_ticket_id']}\n"
            f"共享相同证据的工单：{item['source_ticket_count']} 条\n"
            f"状态：{report['assessment']}\n"
            f"建议：{report['suggestion']}\n"
            f"证据核验：{evaluation['verdict']}\n"
            f"原因：{evaluation['reason']}\n"
            f"业务成效经过独立验证：否\n"
            f"结构化状态信号：\n"
            + json.dumps(report["signals"], ensure_ascii=False, indent=2))

    def _failed(self, error):
        self.summary.setText("专业报告失败：" + error)

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        operation = self._operation
        self._busy = False
        self.sweep_btn.setEnabled(not self._p8_signoff)
        self.refresh_btn.setEnabled(True)
        if operation == "sweep" and not self._p8_signoff:
            QTimer.singleShot(0, lambda: self._start("status"))

    def reload(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._start("sweep")
