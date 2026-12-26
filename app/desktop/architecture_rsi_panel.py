"""P7 Architecture RSI GUI: declarative candidate, simulation, human review."""
from __future__ import annotations

import json

from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import OperationQThread
from app.desktop.rsi_job_panel import RSIJobPanel
from app.desktop.gateway_protocol import invoke_gateway

MARKER = "GM_ARCHITECTURE_RSI_JSON:"
REVIEW_CONFIRMATION = "REVIEW_P7_ARCHITECTURE"
WITHDRAW_CONFIRMATION = "WITHDRAW_P7_ARCHITECTURE"


def _invoke(payload: dict, timeout: int = 180) -> dict:
    return invoke_gateway(
        "app.desktop.architecture_rsi_gateway", MARKER, payload,
        timeout=timeout, error_limit=1600,
        missing="P7 子进程没有返回结构化结果", failure="P7 操作失败",
    )


class ArchitectureRSIJob(OperationQThread):
    error_limit = 1200

    def execute(self):
        return {"operation": self.operation, "data": self.invoke(_invoke, timeout=300)}


class ArchitectureRSIPanel(RSIJobPanel):
    """P7 evaluates architecture proposals without executing or deploying code."""

    job_type = ArchitectureRSIJob
    phase = "P7"
    busy_message = "P7 正在处理；只执行固定模板的静态评估，不运行候选 Agent 代码。"
    failure_message = "P7 操作失败；未修改生产架构。"
    block_close_while_running = True

    def _build_ui(self):
        root = QVBoxLayout(self)
        intro = QLabel(
            "P7 优化的是 Agent 组织结构、拓扑和调度策略。候选只使用固定白名单节点与边，"
            "在静态场景中评估；不会执行候选代码、修改 LangGraph、改变权限或热切换生产架构。"
            "Action 等有副作用的节点必须串行经过现有 Governance。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.status_label = QLabel("正在读取 P7 架构状态…")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_baseline_tab(), "1. 生产架构基线")
        self.tabs.addTab(self._build_candidate_tab(), "2. 架构候选")
        self.tabs.addTab(self._build_evaluation_tab(), "3. 沙箱评估")
        self.tabs.addTab(self._build_review_tab(), "4. 审核与撤销")
        root.addWidget(self.tabs, 1)

        footer = QLabel(
            "验收边界：P7 的分数是静态架构模拟，不是实际吞吐、延迟或质量提升。"
            "批准状态仅表示可进入 P8 的真实隔离回放，不代表生产部署。"
        )
        footer.setWordWrap(True)
        root.addWidget(footer)

    def _build_baseline_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.refresh_button = QPushButton("只读刷新")
        self.inspect_button = QPushButton("检查生产架构与运行轨迹")
        self.refresh_button.clicked.connect(self.refresh)
        self.inspect_button.clicked.connect(lambda: self._start("inspect_runtime"))
        row.addWidget(self.refresh_button)
        row.addWidget(self.inspect_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.baseline_detail = QPlainTextEdit()
        self.baseline_detail.setReadOnly(True)
        self.baseline_detail.setPlaceholderText("生产 Brain 基线、代码指纹和脱敏运行轨迹统计")
        layout.addWidget(self.baseline_detail, 1)
        return page

    def _build_candidate_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("有界恢复型单 Planner", "bounded_recovery")
        self.profile_combo.addItem("最短路径单 Planner", "minimal_fast_path")
        self.profile_combo.addItem("只读证据并行评估型", "parallel_readonly_review")
        self.candidate_name = QLineEdit()
        self.candidate_name.setPlaceholderText("可选：为候选架构命名")
        self.profile_description = QLabel("选择一个固定架构模板；不接受任意 Python、Shell 或动态节点。")
        self.profile_description.setWordWrap(True)
        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        form.addRow("候选架构模板", self.profile_combo)
        form.addRow("候选名称", self.candidate_name)
        form.addRow("模板说明", self.profile_description)
        layout.addLayout(form)
        self.create_button = QPushButton("创建架构候选")
        self.create_button.clicked.connect(self.create_candidate)
        layout.addWidget(self.create_button)
        layout.addWidget(QLabel("候选列表"))
        self.candidate_table = QTableWidget(0, 5)
        self.candidate_table.setHorizontalHeaderLabels(["候选 ID", "名称", "模板", "状态", "创建时间"])
        self.candidate_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.candidate_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.candidate_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.candidate_table, 1)
        return page

    def _build_evaluation_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.eval_combo = QComboBox()
        self.evaluate_button = QPushButton("运行静态架构模拟")
        self.evaluate_button.clicked.connect(self.evaluate_candidate)
        row.addWidget(QLabel("候选架构"))
        row.addWidget(self.eval_combo, 1)
        row.addWidget(self.evaluate_button)
        layout.addLayout(row)
        self.evaluation_detail = QPlainTextEdit()
        self.evaluation_detail.setReadOnly(True)
        self.evaluation_detail.setPlaceholderText("基线与候选的结构安全、场景覆盖、估算延迟、复杂度及得分差异")
        layout.addWidget(self.evaluation_detail, 1)
        return page

    def _build_review_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.review_combo = QComboBox()
        self.review_note = QPlainTextEdit()
        self.review_note.setPlaceholderText("说明为什么批准/拒绝；批准仅进入 P8 隔离回放，不会部署到生产。")
        self.review_note.setMaximumHeight(90)
        form.addRow("候选架构", self.review_combo)
        form.addRow("人工审核理由", self.review_note)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.approve_button = QPushButton("批准进入 P8 隔离回放")
        self.reject_button = QPushButton("拒绝候选")
        self.withdraw_button = QPushButton("撤销候选")
        self.approve_button.clicked.connect(lambda: self.review_candidate("approve"))
        self.reject_button.clicked.connect(lambda: self.review_candidate("reject"))
        self.withdraw_button.clicked.connect(self.withdraw_candidate)
        row.addWidget(self.approve_button)
        row.addWidget(self.reject_button)
        row.addWidget(self.withdraw_button)
        layout.addLayout(row)
        layout.addStretch(1)
        return page

    def _job_buttons(self):
        return (
            self.refresh_button, self.inspect_button, self.create_button,
            self.evaluate_button, self.approve_button, self.reject_button,
            self.withdraw_button,
        )

    def _profile_changed(self):
        descriptions = {
            "bounded_recovery": "最多 4 步、2 次有界交接；仍只有一个 Planner，失败安全停止。",
            "minimal_fast_path": "最多 2 步；用于测试低复杂度快速路径，可能降低多步任务覆盖。",
            "parallel_readonly_review": "只并行 knowledge 与 evidence_review；Action、审批和写操作不并行。",
        }
        self.profile_description.setText(descriptions.get(self.profile_combo.currentData(), "固定模板"))

    def create_candidate(self):
        profile = self.profile_combo.currentData()
        if not profile:
            return
        self._start("create_candidate", {"profile": profile, "name": self.candidate_name.text().strip()})

    def _selected_id(self, combo: QComboBox):
        return combo.currentData()

    def evaluate_candidate(self):
        candidate_id = self._selected_id(self.eval_combo)
        if not candidate_id:
            QMessageBox.information(self, "选择候选", "请先创建并选择一个架构候选。")
            return
        self._start("evaluate", {"candidate_id": candidate_id})

    def review_candidate(self, action: str):
        candidate_id = self._selected_id(self.review_combo)
        note = self.review_note.toPlainText().strip()
        if not candidate_id:
            QMessageBox.information(self, "选择候选", "请先选择一个已评估的候选。")
            return
        if len(note) < 12:
            QMessageBox.information(self, "补充审核理由", "审核理由至少需要 12 个字符。")
            return
        if action == "approve":
            answer = QMessageBox.warning(
                self, "确认批准架构候选",
                "批准仅允许候选进入 P8 的隔离回放，不会修改生产 LangGraph、权限或模型。是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._start("review_candidate", {"candidate_id": candidate_id, "action": action,
                                          "note": note, "confirmation": REVIEW_CONFIRMATION})

    def withdraw_candidate(self):
        candidate_id = self._selected_id(self.review_combo)
        if not candidate_id:
            QMessageBox.information(self, "选择候选", "请先选择一个架构候选。")
            return
        answer = QMessageBox.warning(
            self, "确认撤销候选", "撤销后候选不能进入 P8 隔离回放。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start("withdraw_candidate", {"candidate_id": candidate_id,
                                            "note": self.review_note.toPlainText().strip() or "用户主动撤销架构候选",
                                            "confirmation": WITHDRAW_CONFIRMATION})

    def _done(self, result: dict):
        operation, data = result["operation"], result["data"]
        if operation == "inspect_runtime":
            self.baseline_detail.setPlainText(json.dumps(data, ensure_ascii=False, indent=2))
        elif operation == "evaluate":
            self.evaluation_detail.setPlainText(json.dumps(data.get("evaluation", {}), ensure_ascii=False, indent=2))
        if "snapshot" in data:
            self.snapshot = data["snapshot"]
        elif operation == "snapshot":
            self.snapshot = data
        self._render_snapshot()
        self.status_label.setText("P7 操作完成；生产 Brain 拓扑和执行权限保持不变。")

    def _render_snapshot(self):
        status = self.snapshot.get("status", {})
        telemetry = self.snapshot.get("telemetry", {})
        self.status_label.setText(
            f"P7 数据库：{'已创建' if status.get('database_exists') else '尚未创建'} · "
            f"候选 {status.get('candidate_count', 0)} · 已批准进入 P8 {status.get('approved_for_p8', 0)} · "
            f"Brain 运行轨迹 {telemetry.get('observed_runs', status.get('observed_brain_runs', 0))} · "
            "生产拓扑未修改"
        )
        baseline = self.snapshot.get("baseline", {})
        if baseline and not self.baseline_detail.toPlainText():
            self.baseline_detail.setPlainText(json.dumps({"baseline": baseline, "telemetry": telemetry},
                                                         ensure_ascii=False, indent=2))
        candidates = self.snapshot.get("candidates", [])
        self.candidate_table.setRowCount(len(candidates))
        for row, item in enumerate(candidates):
            values = (item["candidate_id"], item["name"], item["profile"], item["status"], item["created_at"])
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setData(256, item["candidate_id"])
                self.candidate_table.setItem(row, col, cell)
        for combo in (self.eval_combo, self.review_combo):
            selected = combo.currentData()
            combo.clear()
            for item in candidates:
                combo.addItem(f"{item['name']} · {item['status']}", item["candidate_id"])
            index = combo.findData(selected)
            if index >= 0:
                combo.setCurrentIndex(index)
