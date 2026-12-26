"""Attention-first desktop for real, persisted AutonomyEngine mandates and tickets.

Only reads existing work and processes authorized, queued tickets while the GUI
is open. No recurring job creation, no daemon, no automatic privilege grant.
"""

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
    QLabel, QMessageBox, QPushButton, QSpinBox, QSplitter, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import CopiedPayloadQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.signoff_mode import p8_signoff_mode
from app.desktop.governance_panel import GovernancePanel
from app.desktop.professional_panel import ProfessionalPanel
from app.superagent.registry import load_projects
MARKER = "GM_AUTONOMY_JSON:"  # Keep GUI independent of GrowthMentor model dependencies.


class AutonomyJob(CopiedPayloadQThread):
    error_limit = 700

    def execute(self):
        return invoke_gateway(
            "app.desktop.autonomy_gateway", MARKER, self.payload,
            timeout=40, error_limit=700,
            missing="自治桥接没有返回结构化结果", failure="自治操作未成功",
            hide_window=True, stdout_fallback=False,
        )


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _populate(table, rows):
    table.setRowCount(len(rows))
    for r, values in enumerate(rows):
        for c, value in enumerate(values):
            table.setItem(r, c, QTableWidgetItem(str(value)))


def _selected(table, column=0):
    row = table.currentRow()
    item = table.item(row, column) if row >= 0 else None
    return item.text() if item is not None else None


class AutonomyPanel(QWidget):
    snapshot_changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        self._operation = ""
        self._dashboard = {}
        self._last_error = ""
        self._p8_signoff = p8_signoff_mode()

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("默认不打扰：仅需要决策的事项优先显示。有效授权内执行，不逐项审批。"))
        self.summary = QLabel("尚未读取；点击“刷新状态”查看授权和待办事项。")
        outer.addWidget(self.summary)

        line = QHBoxLayout()
        self.project = QComboBox()
        for project in load_projects():
            self.project.addItem(project["name"], project["id"])
        line.addWidget(QLabel("项目"))
        line.addWidget(self.project, 1)
        self.observe_btn = QPushButton("记录建议（不执行）")
        self.inspect_btn = QPushButton("在授权范围内检查一次")
        line.addWidget(self.observe_btn)
        line.addWidget(self.inspect_btn)
        outer.addLayout(line)

        opts = QHBoxLayout()
        self.hours = QSpinBox()
        self.hours.setRange(1, 168)
        self.hours.setValue(24)
        self.uses = QSpinBox()
        self.uses.setRange(1, 100)
        self.uses.setValue(5)
        opts.addWidget(QLabel("有效小时"))
        opts.addWidget(self.hours)
        opts.addWidget(QLabel("最大次数"))
        opts.addWidget(self.uses)
        self.grant_btn = QPushButton("签发一次持续授权")
        self.refresh_btn = QPushButton("刷新状态")
        opts.addWidget(self.grant_btn)
        opts.addWidget(self.refresh_btn)
        outer.addLayout(opts)

        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)

        attention_page = QWidget()
        attention_layout = QVBoxLayout(attention_page)
        attention_layout.addWidget(QLabel("只有未解决的授权请求、无法自动恢复的异常才进入这里。"))
        self.attentions = _table(["编号", "项目", "类型", "需要处理的事项"])
        attention_layout.addWidget(self.attentions)
        self.ack_btn = QPushButton("标记选中事项已知悉（不代表问题解决）")
        attention_layout.addWidget(self.ack_btn)
        self.tabs.addTab(attention_page, "需要你处理")

        mandate_page = QWidget()
        mandate_layout = QVBoxLayout(mandate_page)
        self.mandates = _table(["授权 ID", "项目", "状态", "已用 / 总数", "有效期"])
        mandate_layout.addWidget(self.mandates)
        self.revoke_btn = QPushButton("撤销选中的授权（未执行任务同步阻断）")
        mandate_layout.addWidget(self.revoke_btn)
        self.tabs.addTab(mandate_page, "持续授权")

        history_page = QWidget()
        history_layout = QVBoxLayout(history_page)
        self.tickets = _table(["工单 ID", "项目", "能力", "状态", "更新时间"])
        history_layout.addWidget(self.tickets)
        self.auto_queue = QCheckBox("允许自动处理已有授权的排队工单（不自动新建工单）")
        self.auto_queue.setChecked(False)
        self.auto_queue.setEnabled(not self._p8_signoff)
        if self._p8_signoff:
            self.auto_queue.setToolTip("P8 人工验收模式：禁止自动处理排队工单")
        self.auto_queue.toggled.connect(self._set_auto_queue)
        history_layout.addWidget(self.auto_queue)
        self.process_btn = QPushButton("立即处理已排队工单（最多 10 条）")
        history_layout.addWidget(self.process_btn)
        self.tabs.addTab(history_page, "执行历史")

        self.footer = QLabel("正式授权只包括 project.inspect；旧工作流保留在兼容工作台。")
        outer.addWidget(self.footer)

        self.observe_btn.clicked.connect(lambda: self.start("observe", project_id=self.project.currentData()))
        self.inspect_btn.clicked.connect(lambda: self.start("inspect", project_id=self.project.currentData()))
        self.refresh_btn.clicked.connect(self.reload)
        self.grant_btn.clicked.connect(self.grant)
        self.revoke_btn.clicked.connect(self.revoke)
        self.ack_btn.clicked.connect(self.acknowledge)
        self.process_btn.clicked.connect(lambda: self.start("process", limit=10))
        if self._p8_signoff:
            for button in (self.observe_btn, self.inspect_btn, self.grant_btn,
                           self.revoke_btn, self.ack_btn, self.process_btn):
                button.setEnabled(False)
                button.setToolTip("P8 人工验收模式：仅允许读取状态")

        # No polling or queue processing starts during widget construction.
        self.timer = QTimer(self)
        self.timer.setInterval(20000)
        self.timer.timeout.connect(self.reload)

    def _set_auto_queue(self, enabled: bool):
        if self._p8_signoff or getattr(self, "_gm_shutting_down", False):
            self.timer.stop()
            return
        if enabled:
            self.timer.start()
            self.reload()
        else:
            self.timer.stop()

    def _set_busy(self, busy):
        self._busy = busy
        for button in (self.observe_btn, self.inspect_btn, self.grant_btn,
                       self.refresh_btn, self.revoke_btn, self.ack_btn, self.process_btn):
            if self._p8_signoff and button is not self.refresh_btn:
                button.setEnabled(False)
            else:
                button.setEnabled(not busy)
        self.project.setEnabled(not busy and not self._p8_signoff)
        self.hours.setEnabled(not busy and not self._p8_signoff)
        self.uses.setEnabled(not busy and not self._p8_signoff)

    def start(self, operation, **kwargs):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self._busy:
            return
        self._set_busy(True)
        self._operation = operation
        self.job = AutonomyJob({"operation": operation, **kwargs}, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _done(self, data):
        if self._operation == "status":
            self._dashboard = data
            self._render(data)
            self.snapshot_changed.emit(data)
            self.footer.setText("状态来自本地持久化记录；正常成功不需要额外审批。")
        elif self._operation != "process" or data:
            self.footer.setText(f"{self._operation} 已执行；结果写入实际治理记录。")
        self._last_error = ""

    def _failed(self, error):
        self._last_error = error
        self.footer.setText("操作失败（没有报告成功）：" + error[:180])
        if self._operation not in ("status", "process"):
            QMessageBox.warning(self, "治理操作失败", error)

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        operation = self._operation
        error = self._last_error
        self._set_busy(False)
        if operation == "status":
            queued = self._dashboard.get("queued_count", 0) > 0
            if queued and self.auto_queue.isChecked() and not error:
                QTimer.singleShot(0, lambda: self.start("process", limit=10))
        elif not error:
            QTimer.singleShot(0, self.reload)

    def reload(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        if not self._busy:
            self.start("status")

    def _render(self, data):
        attention = data.get("attention_required", [])
        mandates = data.get("mandates", [])
        work = data.get("work", {}).get("tickets", [])
        now = datetime.now().timestamp()
        active = sum(item["status"] == "active"
                     and item["expires_at"] > now
                     and item["uses"] < item["max_uses"]
                     for item in mandates)
        ready = sum(item["state"] == "ready" for item in work)
        self.summary.setText(
            f"需要处理 {len(attention)} 项   ·   有效授权 {active} 份   ·   近期完成 {ready} 项"
            "  |  成功任务仅存历史"
        )
        _populate(self.attentions, [[item["id"], item["project_id"], item["kind"], item["summary"]]
                                    for item in attention])
        _populate(self.mandates, [
            [item["id"], item["project_id"],
             ("已过期" if item["expires_at"] <= now and item["status"] == "active"
              else "额度用尽" if item["uses"] >= item["max_uses"] and item["status"] == "active"
              else item["status"]),
             f"{item['uses']} / {item['max_uses']}",
             datetime.fromtimestamp(item["expires_at"]).strftime("%Y-%m-%d %H:%M")]
            for item in mandates
        ])
        _populate(self.tickets, [[item["id"], item["project_id"], item["capability"],
                                  item["state"], item["updated_at"]] for item in work])

    def grant(self):
        project = self.project.currentData()
        hours, uses = self.hours.value(), self.uses.value()
        phrase = f"AUTHORIZE {project} {uses} {hours}"
        entered, ok = QInputDialog.getText(
            self, "一次授权、多次执行",
            f"仅授予 {project} 的 project.inspect 只读能力，最多 {uses} 次，{hours} 小时内有效。"
            f"\n不会授予写文件、删除或修改代码权限。\n请填写：{phrase}",
        )
        if ok and entered.strip() == phrase:
            self.start("grant", project_id=project, hours=hours,
                       max_uses=uses, confirmation=phrase)

    def revoke(self):
        mandate = _selected(self.mandates)
        if not mandate:
            QMessageBox.information(self, "撤销授权", "先选择一份授权。")
            return
        phrase = "REVOKE " + mandate[:8]
        entered, ok = QInputDialog.getText(
            self, "撤销授权", f"撤销 {mandate[:8]}，将阻断尚未执行的相关工单。"
            f"\n已经开始的只读任务可能完成。请填写：{phrase}",
        )
        if ok and entered.strip() == phrase:
            self.start("revoke", mandate_id=mandate, confirmation=phrase)

    def acknowledge(self):
        chosen = _selected(self.attentions)
        if chosen:
            self.start("ack", attention_id=int(chosen))


class AutonomyWorkspace(QWidget):
    """AIP workbench shell around the existing authorization and execution panels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from app.desktop.visual_workspaces import (
            RadialModelDiagram, WorkflowPipelineWidget, visual_card, status_pill,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        heading = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("自主工作 · AIP 个人工作台")
        title.setObjectName("visualTitle")
        subtitle = QLabel("以 AI 员工与工作流放大个人能力；执行、授权、质量和交付均保留可追溯记录。")
        subtitle.setObjectName("visualSubtitle")
        subtitle.setWordWrap(True)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        heading.addLayout(title_col, 1)
        heading.addWidget(status_pill("本地优先 · 权限受控", "good"), 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(heading)

        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        aip, aip_layout = visual_card(
            "AIP 个人工作闭环",
            "Analyze 识别问题 · Proceed 规划方案 · Implement 执行与验证。",
        )
        aip_layout.addWidget(RadialModelDiagram(
            "AIP 工作台", "任务价值闭环",
            (
                ("A · 分析", "目标 · 约束", "#2AA9B2"),
                ("P · 推进", "计划 · 决策", "#8969C8"),
                ("I · 实施", "执行 · 验证", "#35A66F"),
            ),
        ), 1)
        top.addWidget(aip)

        team, team_layout = visual_card(
            "AI 员工能力团队",
            "角色能力模板，不代表固定数量的 Agent 或当前正在运行的实例。",
        )
        role_grid = QGridLayout()
        role_grid.setHorizontalSpacing(8)
        role_grid.setVerticalSpacing(8)
        roles = (
            ("研究员", "检索 · 证据", "#E4F4F4"),
            ("规划师", "目标 · 路径", "#E6F4E9"),
            ("执行员", "工具 · 任务", "#F0EAF9"),
            ("质检员", "验证 · 风险", "#FFF1DF"),
            ("知识员", "整理 · 沉淀", "#E6F4E9"),
            ("交付员", "报告 · 产物", "#E4F4F4"),
        )
        for index, (name, detail, tint) in enumerate(roles):
            tile = QFrame()
            tile.setObjectName("visualInsetCard")
            tile.setStyleSheet(f"QFrame#visualInsetCard {{ background:{tint}; border:1px solid #E5EAE2; border-radius:10px; }}")
            col = QVBoxLayout(tile)
            col.setContentsMargins(9, 8, 9, 8)
            col.setSpacing(3)
            label = QLabel(name)
            label.setStyleSheet("font-weight:750;color:#244B38;")
            detail_label = QLabel(detail)
            detail_label.setObjectName("visualSubtitle")
            detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(label, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(detail_label, 0, Qt.AlignmentFlag.AlignCenter)
            role_grid.addWidget(tile, index // 3, index % 3)
        team_layout.addLayout(role_grid)
        self.queue_status = QLabel("尚未读取任务队列；进入下方任务与授权页后点击刷新状态。")
        self.queue_status.setObjectName("visualSubtitle")
        self.queue_status.setWordWrap(True)
        team_layout.addWidget(self.queue_status)
        top.addWidget(team)
        top.setStretchFactor(0, 4)
        top.setStretchFactor(1, 6)
        root.addWidget(top, 3)

        self.workflow_visual = WorkflowPipelineWidget(
            "工作流执行轨迹",
            (("输入", "目标 / 资料"), ("AI 规划", "任务拆解"),
             ("协同执行", "工具 / Agent"), ("独立质检", "证据 / 质量"),
             ("交付复盘", "成果 / 经验")),
            "工作流结构示意 · 实际状态以执行记录为准",
        )
        root.addWidget(self.workflow_visual, 1)

        tabs_card, tabs_layout = visual_card(
            "任务执行与治理",
            "沿用现有 AutonomyEngine、独立核验与治理面板，不创建第二套执行 Runtime。",
        )
        self.tabs = QTabWidget()
        self.tabs.setObjectName("visualTabs")
        self.autonomy = AutonomyPanel(self)
        self.professional = ProfessionalPanel(self)
        self.legacy = GovernancePanel(self)
        self.tabs.addTab(self.autonomy, "任务与授权")
        self.tabs.addTab(self.professional, "独立核验")
        self.tabs.addTab(self.legacy, "治理与审计")
        self.autonomy.snapshot_changed.connect(self._update_queue_status)
        tabs_layout.addWidget(self.tabs, 1)
        root.addWidget(tabs_card, 5)

    def _update_queue_status(self, data):
        attention = data.get("attention_required", []) or []
        mandates = data.get("mandates", []) or []
        tickets = data.get("work", {}).get("tickets", []) or []
        self.queue_status.setText(
            f"真实队列状态：待处理 {len(attention)} 项 · 授权记录 {len(mandates)} 份 · 工单 {len(tickets)} 条"
        )

    @property
    def job(self):
        for panel in (self.autonomy, self.professional, self.legacy):
            task = getattr(panel, "job", None)
            if task is not None and task.isRunning():
                return task
        return None

    def reload(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self.autonomy.reload()
        self.legacy.reload()
