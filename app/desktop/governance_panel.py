"""P1.3E.2: real authorization/ticket desk. No new Supervisor or project writes."""
import json
import sqlite3
from contextlib import closing

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget, QAbstractItemView,
)

from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.studio_bridge import MARKER
from app.superagent.governance import GovernanceEngine
from app.superagent.registry import load_projects


def workflow_topology(timeout=30):
    """Use the real GrowthMentor environment, not the lightweight Qt venv."""
    return invoke_gateway(
        "app.desktop.studio_bridge", MARKER,
        timeout=timeout, error_limit=1000,
        missing="旧工作流拓扑读取失败", failure="旧 LangGraph 拓扑读取失败",
        stdout_fallback=False,
    )


class GovernanceJob(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, operation, *, project_id=None, ticket_id=None, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.project_id = project_id
        self.ticket_id = ticket_id

    def run(self):
        try:
            if self.operation == "graph":
                result = {"operation": "graph", "data": workflow_topology()}
            else:
                engine = GovernanceEngine()
                if self.operation == "observe":
                    data = engine.request(self.project_id, "project.inspect", explicit=False)
                elif self.operation == "request":
                    data = engine.request(self.project_id, "project.inspect", explicit=True)
                elif self.operation == "run":
                    data = engine.run(self.ticket_id)
                elif self.operation == "recover":
                    data = engine.recover(self.ticket_id)
                else:
                    raise ValueError("未知治理操作")
                result = {"operation": self.operation, "data": data}
            self.done.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {str(exc)[:700]}")


class GovernancePanel(QWidget):
    """Attention-first UI driven by actual persisted governance decisions."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self._busy = False
        root = QVBoxLayout(self)
        root.addWidget(QLabel("治理内核：只有明确授权的 project.inspect 可以执行。主动建议仅记录。"))

        line = QHBoxLayout()
        self.project = QComboBox()
        for p in load_projects():
            self.project.addItem(f"{p['name']}（{p['role']}）", p["id"])
        line.addWidget(QLabel("项目"))
        line.addWidget(self.project, 1)
        self.observe_btn = QPushButton("登记主动建议（仅观察）")
        self.approve_btn = QPushButton("明确授权只读检查")
        self.reload_btn = QPushButton("刷新工单")
        line.addWidget(self.observe_btn)
        line.addWidget(self.approve_btn)
        line.addWidget(self.reload_btn)
        root.addLayout(line)
        self.observe_btn.clicked.connect(lambda: self.start("observe"))
        self.approve_btn.clicked.connect(self.approve)
        self.reload_btn.clicked.connect(self.reload)

        self.attention = QLabel("读取待处理事项…")
        root.addWidget(self.attention)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        tickets_widget = QWidget()
        layout = QVBoxLayout(tickets_widget)
        self.tickets = QTableWidget(0, 5)
        self.tickets.setHorizontalHeaderLabels(["项目", "能力", "状态", "更新时间", "工单 ID"])
        self.tickets.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tickets.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tickets.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tickets.horizontalHeader().setStretchLastSection(True)
        self.tickets.itemSelectionChanged.connect(self.show_ticket)
        layout.addWidget(self.tickets, 2)
        controls = QHBoxLayout()
        self.run_btn = QPushButton("执行选中的已授权工单")
        self.recover_btn = QPushButton("人工恢复中断的只读工单")
        self.run_btn.clicked.connect(lambda: self.ticket_action("run"))
        self.recover_btn.clicked.connect(lambda: self.ticket_action("recover"))
        controls.addWidget(self.run_btn)
        controls.addWidget(self.recover_btn)
        layout.addLayout(controls)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择工单后显示授权内容、执行结果与事件日志")
        layout.addWidget(self.detail, 2)
        tabs.addTab(tickets_widget, "工单与审计事件")

        decisions_widget = QWidget()
        decisions_layout = QVBoxLayout(decisions_widget)
        self.decisions = QTableWidget(0, 4)
        self.decisions.setHorizontalHeaderLabels(["项目", "能力", "结果", "原因"])
        self.decisions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.decisions.horizontalHeader().setStretchLastSection(True)
        decisions_layout.addWidget(self.decisions)
        tabs.addTab(decisions_widget, "准入决策（含未授权观察）")

        studio_widget = QWidget()
        studio_layout = QVBoxLayout(studio_widget)
        studio_layout.addWidget(QLabel("旧 LangGraph 实际拓扑 · 仅只读结构，不是实时节点日志"))
        self.graph_btn = QPushButton("读取原 Studio 工作流节点与连线")
        self.graph_btn.clicked.connect(lambda: self.start("graph"))
        studio_layout.addWidget(self.graph_btn)
        self.graph_view = QPlainTextEdit()
        self.graph_view.setReadOnly(True)
        self.graph_view.setPlainText("尚未读取。这个操作不会调用模型或执行工作流。")
        studio_layout.addWidget(self.graph_view)
        tabs.addTab(studio_widget, "旧 Brain / LangGraph 拓扑")

        self.status = QLabel("仅显示本机真实数据；不会自动授权外部操作。")
        root.addWidget(self.status)
        self._buttons = [self.observe_btn, self.approve_btn, self.reload_btn,
                         self.run_btn, self.recover_btn, self.graph_btn]

    def selected_ticket(self):
        row = self.tickets.currentRow()
        if row < 0:
            return None
        item = self.tickets.item(row, 4)
        return item.text() if item is not None else None

    def approve(self):
        project_id = self.project.currentData()
        decision = QMessageBox.question(
            self, "授予有限权限",
            f"是否授权检查 {project_id} 的项目路径、存在状态和 Git 版本？\n"
            "仅允许 project.inspect，不允许执行任意命令或写入项目。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if decision == QMessageBox.StandardButton.Yes:
            self.start("request")

    def ticket_action(self, operation):
        ticket_id = self.selected_ticket()
        if not ticket_id:
            QMessageBox.information(self, "工单", "请先选中一个真实工单。")
            return
        if operation == "run":
            response = QMessageBox.question(
                self, "执行授权任务", "仅执行选中工单所允许的只读项目检查。继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if response != QMessageBox.StandardButton.Yes:
                return
        self.start(operation, ticket_id=ticket_id)

    def _set_busy(self, busy):
        self._busy = busy
        for b in self._buttons:
            b.setEnabled(not busy)
        self.project.setEnabled(not busy)
        if busy:
            self.status.setText("治理操作正在执行；完成前不会更新成功状态。")
        else:
            self.show_ticket()

    def start(self, operation, *, ticket_id=None):
        if self.job is not None and self.job.isRunning():
            return
        self._set_busy(True)
        self.job = GovernanceJob(operation, project_id=self.project.currentData(),
                                 ticket_id=ticket_id, parent=self)
        self.job.done.connect(self.completed)
        self.job.failed.connect(self.failed)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def completed(self, result):
        op, data = result["operation"], result["data"]
        if op == "graph":
            nodes = "\n".join("  · " + x for x in data["nodes"])
            edges = "\n".join("  · " + x["source"] + " → " + x["target"]
                              for x in data["edges"])
            self.graph_view.setPlainText("节点（实际代码导出）：\n" + nodes +
                                         "\n\n连线（实际代码导出）：\n" + edges +
                                         "\n\n注意：这不是实时执行事件。")
        else:
            self.reload(prefer_ticket=data.get("ticket_id") or data.get("id"))
        self.status.setText(f"{op}：已返回真实结果。" +
                            (f" {data.get('outcome', '')}" if op != "graph" else ""))

    def failed(self, message):
        self.status.setText("执行失败；未标记为成功。请检查错误。")
        self.reload()
        QMessageBox.warning(self, "治理工作台失败", message)

    def reload(self, prefer_ticket=None):
        try:
            engine = GovernanceEngine()
            view = engine.overview()
            states = [item["state"] for item in view["tickets"]]
            queued = states.count("queued")
            running = states.count("running")
            failed = states.count("failed")
            ready = states.count("ready")
            self.attention.setText(
                f"需关注：待执行 {queued}  ·  运行中 {running}  ·  失败 {failed}  |  已完成 {ready}"
                "    （正常任务不主动打扰）"
            )
            current = prefer_ticket or self.selected_ticket()
            self.tickets.blockSignals(True)
            self.tickets.setRowCount(len(view["tickets"]))
            select_row = -1
            for row, entry in enumerate(view["tickets"]):
                values = [entry["project_id"], entry["capability"], entry["state"],
                          entry["updated_at"], entry["id"]]
                for col, value in enumerate(values):
                    self.tickets.setItem(row, col, QTableWidgetItem(str(value)))
                if entry["id"] == current:
                    select_row = row
            self.tickets.blockSignals(False)
            if select_row >= 0:
                self.tickets.selectRow(select_row)
            elif self.tickets.rowCount():
                self.tickets.selectRow(0)
            else:
                self.detail.setPlainText("没有工单。可以登记观察建议或明确申请只读检查。")
            self.decisions.setRowCount(len(view["decisions"]))
            for row, entry in enumerate(view["decisions"]):
                for col, value in enumerate([entry["project_id"], entry["capability"],
                                             entry["outcome"], entry["reason"]]):
                    self.decisions.setItem(row, col, QTableWidgetItem(str(value)))
            self.show_ticket()
        except Exception as exc:
            self.status.setText("读取工单失败。")
            QMessageBox.warning(self, "治理数据库错误", str(exc))

    def show_ticket(self):
        ticket_id = self.selected_ticket()
        if not ticket_id:
            self.run_btn.setEnabled(False)
            self.recover_btn.setEnabled(False)
            return
        try:
            engine = GovernanceEngine()
            ticket = engine.get_ticket(ticket_id)
            with closing(sqlite3.connect(engine.db_path)) as conn:
                events = conn.execute(
                    "SELECT event, detail, created_at FROM ticket_events "
                    "WHERE ticket_id=? ORDER BY id", (ticket_id,),
                ).fetchall()
            lines = [
                f"工单 ID：{ticket['id']}", f"项目：{ticket['project_id']}",
                f"能力：{ticket['capability']}", f"状态：{ticket['state']}",
                "授权范围：" + json.dumps(ticket["mandate"], ensure_ascii=False, indent=2),
                "执行结果：" + json.dumps(ticket.get("result"), ensure_ascii=False, indent=2),
                "\n审计事件：",
            ]
            lines.extend(f"{ts}  {name}  {detail}" for name, detail, ts in events)
            self.detail.setPlainText("\n".join(lines))
            self.run_btn.setEnabled(not self._busy and ticket["state"] == "queued")
            self.recover_btn.setEnabled(not self._busy and ticket["state"] == "running"
                                        and ticket["capability"] == "project.inspect")
        except Exception as exc:
            self.detail.setPlainText(f"工单查询失败：{type(exc).__name__}: {exc}")
            self.run_btn.setEnabled(False)
            self.recover_btn.setEnabled(False)
