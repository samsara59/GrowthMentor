"""Goal/evidence/action UI: read-only recommendations, explicit user goal edit."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import RequestQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.superagent.registry import load_projects
from app.desktop.goal_gateway import MARKER


class GoalJob(RequestQThread):
    done = Signal(object)
    error_limit = 350

    def __init__(self, request, parent=None):
        super().__init__(dict(request), parent)

    def execute(self):
        return invoke_gateway(
            "app.desktop.goal_gateway", MARKER, self.request,
            timeout=40, error_limit=500,
            missing="目标规划器没有输出", failure="规划器执行失败",
            hide_window=True, stdout_fallback=False,
        )


class GoalPlannerPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        self._op = ""
        self._error = False
        self._goals = []
        self._proposals = []
        body = QVBoxLayout(self)
        body.addWidget(QLabel(
            "长期目标 · 证据 → 行动：目标由你明确确认，系统仅依结构化证据自动重排候选行动。"
            "\n候选分数不是长期价值或专业判断；此版本不会执行候选行动、创建工单或要求审批。"
        ))
        row = QHBoxLayout()
        self.project = QComboBox()
        for item in load_projects():
            self.project.addItem(item["name"], item["id"])
        self.goal_text = QLineEdit()
        self.goal_text.setMaxLength(160)
        self.goal_text.setPlaceholderText("例如：提高该项目结果的可验证性（至少五个字）")
        self.importance = QSpinBox()
        self.importance.setRange(1, 5)
        self.importance.setValue(3)
        self.create_btn = QPushButton("确认并保存目标")
        row.addWidget(QLabel("项目"))
        row.addWidget(self.project)
        row.addWidget(QLabel("长期目标"))
        row.addWidget(self.goal_text, 1)
        row.addWidget(QLabel("重要程度"))
        row.addWidget(self.importance)
        row.addWidget(self.create_btn)
        body.addLayout(row)
        body.addWidget(QLabel("已确认的目标（暂停后不会再参与规划）"))
        self.goal_table = QTableWidget(0, 4)
        self.goal_table.setHorizontalHeaderLabels(["项目", "用户确认的目标", "重要程度", "状态"])
        self.goal_table.horizontalHeader().setStretchLastSection(True)
        body.addWidget(self.goal_table, 1)
        actions = QHBoxLayout()
        self.pause_btn = QPushButton("暂停选中目标")
        self.resume_btn = QPushButton("恢复选中目标")
        self.refresh_btn = QPushButton("依据最新证据重新排序")
        actions.addWidget(self.pause_btn)
        actions.addWidget(self.resume_btn)
        actions.addStretch(1)
        actions.addWidget(self.refresh_btn)
        body.addLayout(actions)
        self.summary = QLabel("正在读取真实目标与结构化证据…")
        body.addWidget(self.summary)
        self.plan_table = QTableWidget(0, 6)
        self.plan_table.setHorizontalHeaderLabels([
            "项目", "目标", "状态证据", "候选优先度", "排序分", "建议行动",
        ])
        self.plan_table.horizontalHeader().setStretchLastSection(True)
        body.addWidget(self.plan_table, 2)
        body.addWidget(QLabel("说明：缺少证据显示“证据不足”，不会触发人工审批；专业执行和独立评估在后续阶段接入。"))
        for table in (self.goal_table, self.plan_table):
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.create_btn.clicked.connect(self.create)
        self.pause_btn.clicked.connect(lambda: self.set_state("pause"))
        self.resume_btn.clicked.connect(lambda: self.set_state("resume"))
        self.refresh_btn.clicked.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.setInterval(60000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def _set_busy(self, value):
        self._busy = value
        for button in (self.create_btn, self.pause_btn, self.resume_btn, self.refresh_btn):
            button.setEnabled(not value)

    def _dispatch(self, operation, **kwargs):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._busy:
            return
        self._set_busy(True)
        self._error = False
        self._op = operation
        self.job = GoalJob({"operation": operation, **kwargs}, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def create(self):
        title = self.goal_text.text().strip()
        project_id = self.project.currentData()
        importance = self.importance.value()
        if len(title) < 5:
            QMessageBox.information(self, "目标需要具体", "请输入至少五个字符的长期目标。")
            return
        ok = QMessageBox.question(
            self, "确认长期目标", f"确认保存到本机？\n项目：{project_id}\n目标：{title}\n重要程度：{importance}/5"
            "\n这不会授权执行任何工作。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ok == QMessageBox.StandardButton.Yes:
            self._dispatch("add", project_id=project_id, title=title,
                           importance=importance, confirmed=True)

    def set_state(self, operation):
        row = self.goal_table.currentRow()
        if not 0 <= row < len(self._goals):
            return
        goal = self._goals[row]
        if goal["state"] == ("paused" if operation == "pause" else "active"):
            return
        self._dispatch(operation, goal_id=goal["id"])

    def refresh(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._dispatch("plan")

    def _done(self, result):
        if self._op != "plan":
            self.goal_text.clear() if self._op == "add" else None
            self.summary.setText("目标状态已更新，正在重新排序…")
            return
        self._goals = result.get("goals", [])
        self._proposals = result.get("proposals", [])
        self.goal_table.setRowCount(len(self._goals))
        for row, goal in enumerate(self._goals):
            for col, value in enumerate((goal["project_id"], goal["title"],
                                         str(goal["importance"]), goal["state"])):
                self.goal_table.setItem(row, col, QTableWidgetItem(value))
        self.plan_table.setRowCount(len(self._proposals))
        for row, plan in enumerate(self._proposals):
            columns = (plan["project_id"], plan["goal_title"], plan["state"],
                       plan["level"], str(plan["score"]), plan["suggestion"])
            for col, value in enumerate(columns):
                item = QTableWidgetItem(value)
                item.setToolTip(plan["rationale"])
                self.plan_table.setItem(row, col, item)
        self.summary.setText(
            f"人工确认目标 {len(self._goals)} 个 · 活跃候选 {len(self._proposals)} 项 · "
            f"本次排序变化 {result.get('changed_plans', 0)} 项 · 自动执行 0 项"
        )
        if not self._goals:
            self.summary.setText("尚未确认长期目标。请先确认一个具体目标；系统不会凭空设置价值观或自动执行。")

    def _failed(self, error):
        self._error = True
        self.summary.setText("目标规划失败：" + error[:220])

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        operation = self._op
        error = self._error
        self._set_busy(False)
        if operation != "plan" and not error:
            QTimer.singleShot(0, self.refresh)

    def reload(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self.refresh()
