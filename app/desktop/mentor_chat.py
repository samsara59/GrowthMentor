"""P1.3B: interactive mentor tab inside the existing PySide6 desktop window."""
import json

from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import PayloadQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.mentor_worker import MARKER


def invoke_worker(payload, timeout=360):
    return invoke_gateway(
        "app.desktop.mentor_worker", MARKER, payload,
        timeout=timeout, error_limit=1200,
        missing="导师进程没有返回有效数据", failure="导师执行失败",
        exit_error="导师进程异常退出，未确认保存成功",
    )


class MentorJob(PayloadQThread):
    def execute(self):
        return invoke_worker(self.payload)


class MentorChatPanel(QWidget):
    """Create/load/send real mentor turns with revision checks and no GUI blocking."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.revision = None
        self.active_sid = None
        self.job = None
        layout = QVBoxLayout(self)

        form = QGridLayout()
        self.session_id = QLineEdit("my_growth")
        self.session_id.setPlaceholderText("会话 ID")
        self.program = QComboBox()
        self.goal = QLineEdit()
        self.goal.setPlaceholderText("新会话目标；留空则使用所选成长计划的默认目标")
        form.addWidget(QLabel("会话 ID"), 0, 0)
        form.addWidget(self.session_id, 0, 1)
        form.addWidget(QLabel("成长计划"), 1, 0)
        form.addWidget(self.program, 1, 1)
        form.addWidget(QLabel("成长目标"), 2, 0)
        form.addWidget(self.goal, 2, 1)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.load_button = QPushButton("载入已有会话")
        self.create_button = QPushButton("创建新会话")
        self.load_button.clicked.connect(lambda: self.start("load"))
        self.create_button.clicked.connect(lambda: self.start("create"))
        buttons.addWidget(self.load_button)
        buttons.addWidget(self.create_button)
        layout.addLayout(buttons)

        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setPlaceholderText("导师对话记录会显示在这里")
        self.trace = QPlainTextEdit()
        self.trace.setReadOnly(True)
        self.trace.setMaximumHeight(130)
        self.trace.setPlaceholderText("模型动作、实际执行轨迹和保存信息")
        layout.addWidget(QLabel("成长对话（使用原 AdaptiveMentor）"))
        layout.addWidget(self.history, stretch=1)
        layout.addWidget(QLabel("本轮可追溯执行记录"))
        layout.addWidget(self.trace)

        self.message = QPlainTextEdit()
        self.message.setMaximumHeight(100)
        self.message.setPlaceholderText("输入真实经历、成长困惑或对导师的追问")
        layout.addWidget(self.message)
        self.send_button = QPushButton("发送并保存本轮")
        self.send_button.clicked.connect(lambda: self.start("send"))
        layout.addWidget(self.send_button)
        self.status = QLabel("尚未打开会话。不会自动创建或写入数据。")
        layout.addWidget(self.status)
        self._set_busy(False)
        self.load_programs()

    def load_programs(self):
        try:
            programs = invoke_worker({"action": "programs"}, timeout=30)["programs"]
            for p in programs:
                self.program.addItem(p["name"], p["id"])
            idx = self.program.findData("self_discovery")
            if idx >= 0:
                self.program.setCurrentIndex(idx)
        except Exception as exc:
            self.create_button.setEnabled(False)
            self.status.setText("成长计划目录加载失败：" + str(exc))

    def _set_busy(self, busy):
        self.load_button.setEnabled(not busy)
        self.create_button.setEnabled(not busy and self.program.count() > 0)
        self.send_button.setEnabled(not busy and self.active_sid is not None)
        self.session_id.setReadOnly(busy)
        self.message.setReadOnly(busy)
        if busy:
            self.status.setText("正在执行；模型响应期间 GUI 不会冻结…")

    def start(self, action):
        if self.job is not None and self.job.isRunning():
            return
        sid = self.session_id.text().strip()
        if not sid:
            QMessageBox.warning(self, "会话", "请输入会话 ID")
            return
        request = {"action": action, "session_id": sid}
        if action == "create":
            request.update({"program_id": self.program.currentData(), "goal": self.goal.text()})
        if action == "send":
            if sid != self.active_sid or self.revision is None:
                QMessageBox.warning(self, "会话", "会话 ID 发生变化，请重新载入")
                return
            request.update({"message": self.message.toPlainText(), "revision": self.revision})
        self._set_busy(True)
        self.job = MentorJob(request, self)
        self.job.done.connect(lambda data, operation=action: self.accept_result(operation, data))
        self.job.failed.connect(self.on_error)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def accept_result(self, action, data):
        status = data["status"]
        if status == "not_found":
            self.active_sid, self.revision = None, None
            self.history.clear()
            self.status.setText("没有已保存的会话。需要新会话时请点击创建。")
            return
        if status == "model_error":
            self.trace.setPlainText(data.get("warning") or "模型失败，未保存")
            self.status.setText("模型未成功，本轮没有保存；检查模型后重试")
            return

        self.active_sid = self.session_id.text().strip()
        self.revision = data["revision"]
        self.history.setPlainText("\n\n".join(
            ("用户：" if item["role"] == "user" else "导师：") + item["content"]
            for item in data["history"]
        ))
        self.history.verticalScrollBar().setValue(self.history.verticalScrollBar().maximum())
        self.goal.setText(data.get("goal") or "")
        pid = data.get("program_id")
        if pid and (idx := self.program.findData(pid)) >= 0:
            self.program.setCurrentIndex(idx)
        turn = data.get("turn") or {}
        parts = [f"存储版本：{self.revision}", f"状态：{status}"]
        if turn:
            parts.extend([f"动作：{turn.get('action')}", "实际轨迹："])
            parts.extend("- " + str(x) for x in turn.get("trace", []))
            sources = turn.get("sources") or []
            if sources:
                parts.append("检索来源（候选，尚未独立核验）：")
                parts.extend("- " + json.dumps(src, ensure_ascii=False)[:500] for src in sources)
            if turn.get("experiment_protocol") is not None:
                parts.append("模型提出了实践方案；已登记为待确认，不代表已授权执行。")
        if data.get("warning"):
            parts.append("注意：" + data["warning"])
        self.trace.setPlainText("\n".join(parts))
        self.status.setText(f"会话 {self.active_sid} · v{self.revision} · {status}")
        if action == "send" and status == "saved":
            self.message.clear()

    def on_error(self, message):
        self.status.setText("执行失败；原会话没有标记为成功。")
        QMessageBox.warning(self, "导师操作失败", message)
