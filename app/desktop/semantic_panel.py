"""P1.3E.6: read-only, evidence-first semantic understanding desk."""
import json

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import CommandQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.signoff_mode import p8_signoff_mode
from app.desktop.semantic_gateway import MARKER


class SemanticJob(CommandQThread):
    done = Signal(object)
    error_limit = 400

    def __init__(self, operation="scan", parent=None):
        super().__init__(operation, parent)

    def execute(self):
        return invoke_gateway(
            "app.desktop.semantic_gateway", MARKER, {'operation': self.operation},
            timeout=45, error_limit=600,
            missing="项目状态工作进程没有输出", failure="语义感知失败",
            ensure_ascii=True, hide_window=True, stdout_fallback=False,
        )


class ProjectSemanticPanel(QWidget):
    """Show only verified structural signals, no unsupported model inference."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        self._reports = []
        self._p8_signoff = p8_signoff_mode()
        outer = QVBoxLayout(self)
        outer.addWidget(QLabel(
            "项目理解 · 只读结构化证据：区分真实阻断、待复核、完成和证据不足。"
            "\n本页不调用模型、不读取影像或个人对话、不修改项目；优先级是运维分级，不是长期价值评分。"
        ))
        header = QHBoxLayout()
        self.summary = QLabel("正在读取实际项目状态…")
        self.refresh_btn = QPushButton("扫描并解释项目状态")
        header.addWidget(self.summary, 1)
        header.addWidget(self.refresh_btn)
        outer.addLayout(header)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            "项目", "业务状态", "运维级别", "可核验状态证据", "下一建议",
        ])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        outer.addWidget(self.table, 2)
        outer.addWidget(QLabel("选中项目的证据详情（只含白名单字段；未独立核验）"))
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        outer.addWidget(self.details, 2)
        self.refresh_btn.clicked.connect(self.scan)
        self.table.itemSelectionChanged.connect(self._selected)
        if not self._p8_signoff:
            QTimer.singleShot(0, self.scan)

    def scan(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._busy:
            return
        self._busy = True
        self.refresh_btn.setEnabled(False)
        self.job = SemanticJob("scan", self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _done(self, data):
        scans = data.get("scans", [])
        changes = sum(s.get("status") == "changed" for s in scans)
        errors = [s for s in scans if s.get("status") == "error"]
        baseline = sum(s.get("status") == "baseline" for s in scans)
        self.summary.setText(
            f"项目 {len(data.get('dashboard', {}).get('current', []))} 个 · "
            f"基线 {baseline} · 状态更新 {changes} · 失败 {len(errors)}"
        )
        if errors:
            self.summary.setToolTip(str(errors)[:700])
        current = data.get("dashboard", {}).get("current", [])
        order = {"高": 0, "中": 1, "低": 2, "未知": 3}
        self._reports = sorted(current, key=lambda x: (order.get(x["priority"], 9), x["project_id"]))
        self.table.setRowCount(len(self._reports))
        for i, item in enumerate(self._reports):
            values = [item["project_id"], item["state"], item["priority"],
                      str(len(item.get("evidence", []))) + " 条", item["next_action"]]
            for j, value in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(str(value)))
        if self._reports:
            self.table.selectRow(0)
        else:
            self.details.setPlainText("没有已登记项目的语义证据。")

    def _selected(self):
        index = self.table.currentRow()
        if not 0 <= index < len(self._reports):
            return
        report = self._reports[index]
        lines = [
            "项目：" + report["project_id"],
            "状态：" + report["state"],
            "运维级别：" + report["priority"],
            "依据：" + report["reason"],
            "下一建议：" + report["next_action"],
            "独立结果核验：否；不代表模型诊断、研究结论或能力证明。",
            "", "结构化状态证据：",
        ]
        if not report.get("evidence"):
            lines.append("无可识别状态文件；不作推断")
        else:
            for item in report["evidence"]:
                lines.append(f"{item['source']} · {item['field']} = {item['state']}")
        if report.get("practice"):
            practice = report["practice"]
            lines += ["", "GrowthMentor 原实践数据库聚合计数（不读取文本）：",
                      "计划：" + json.dumps(practice["plans"], ensure_ascii=False),
                      f"实践反馈总数：{practice['feedback_count']}"]
        self.details.setPlainText("\n".join(lines))

    def _failed(self, error):
        self.summary.setText("项目状态读取失败：" + error[:160])

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._busy = False
        self.refresh_btn.setEnabled(True)
