"""P1.3C: original experience/compare/verification flow embedded in the desktop."""
import json

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import RequestQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.experience_worker import MARKER


def invoke_worker(payload, timeout=1200):
    return invoke_gateway(
        "app.desktop.experience_worker", MARKER, payload,
        timeout=timeout, error_limit=1500,
        missing="执行器没有返回有效结果", failure="经历分析失败",
        exit_error="经历工作流异常退出，本轮未确认保存",
    )


class ExperienceJob(RequestQThread):
    done = Signal(dict)

    def execute(self):
        return invoke_worker(self.request)


class ExperiencePanel(QWidget):
    """Data remains in the existing agent_sessions table, not a new profile."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self.token = None
        self.current_sid = None
        self.stage = "idle"
        outer = QVBoxLayout(self)
        form = QGridLayout()
        self.sid = QLineEdit("growth_acceptance_20261102")
        form.addWidget(QLabel("经历会话 ID"), 0, 0)
        form.addWidget(self.sid, 0, 1)
        self.load_button = QPushButton("载入原有经历与报告（只读）")
        self.load_button.clicked.connect(lambda: self.start("load"))
        form.addWidget(self.load_button, 1, 1)
        outer.addLayout(form)

        row = QHBoxLayout()
        self.start_button = QPushButton("开始经历访谈")
        self.compare_button = QPushButton("跨经历分析 /compare")
        self.start_button.clicked.connect(lambda: self.start("/start"))
        self.compare_button.clicked.connect(lambda: self.start("/compare"))
        row.addWidget(self.start_button)
        row.addWidget(self.compare_button)
        outer.addLayout(row)

        verify_row = QHBoxLayout()
        self.index = QSpinBox()
        self.index.setRange(1, 999)
        self.verify_button = QPushButton("验证候选 /verify")
        self.reanalyze_button = QPushButton("重新分析指定经历")
        self.verify_button.clicked.connect(lambda: self.start(f"/verify {self.index.value()}"))
        self.reanalyze_button.clicked.connect(lambda: self.start(f"/reanalyze {self.index.value()}"))
        verify_row.addWidget(QLabel("编号"))
        verify_row.addWidget(self.index)
        verify_row.addWidget(self.verify_button)
        verify_row.addWidget(self.reanalyze_button)
        outer.addLayout(verify_row)

        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setPlaceholderText("载入后显示真实经历、单经历分析、候选优势和待验证问题")
        outer.addWidget(QLabel("原始经历与分析证据（候选假设不等于个人事实）"))
        outer.addWidget(self.summary, 2)

        self.response = QPlainTextEdit()
        self.response.setReadOnly(True)
        self.response.setMaximumHeight(125)
        outer.addWidget(QLabel("工作流回复与执行路径"))
        outer.addWidget(self.response)

        self.message = QPlainTextEdit()
        self.message.setPlaceholderText("在访谈或验证阶段输入你的真实回答")
        self.message.setMaximumHeight(78)
        outer.addWidget(self.message)
        actions = QHBoxLayout()
        self.answer_button = QPushButton("提交访谈 / 验证回答")
        self.retry_button = QPushButton("重试验证 /retryverify")
        self.cancel_button = QPushButton("结束验证 /cancelverify")
        self.answer_button.clicked.connect(lambda: self.start(self.message.toPlainText()))
        self.retry_button.clicked.connect(lambda: self.start("/retryverify"))
        self.cancel_button.clicked.connect(lambda: self.start("/cancelverify"))
        for button in (self.answer_button, self.retry_button, self.cancel_button):
            actions.addWidget(button)
        outer.addLayout(actions)
        self.status = QLabel("请先载入会话。原始 Streamlit 界面仍保留。")
        outer.addWidget(self.status)
        self.buttons = [self.load_button, self.start_button, self.compare_button,
                        self.verify_button, self.reanalyze_button,
                        self.answer_button, self.retry_button, self.cancel_button]
        self._set_busy(False)

    def _set_busy(self, busy):
        for button in self.buttons:
            button.setEnabled(not busy and (button == self.load_button or self.token is not None))
        self.message.setReadOnly(busy)
        self.sid.setReadOnly(busy)
        if busy:
            self.status.setText("旧 LangGraph 正在后台执行；完成并验证写入后才更新界面…")

    def start(self, command):
        if self.job is not None and self.job.isRunning():
            return
        sid = self.sid.text().strip()
        if not sid:
            QMessageBox.warning(self, "经历会话", "请填写会话 ID")
            return
        request = {"action": "load" if command == "load" else "run", "session_id": sid}
        if command != "load":
            if sid != self.current_sid or self.token is None:
                QMessageBox.warning(self, "会话版本", "会话 ID 已改变，请重新载入")
                return
            request.update({"message": command, "expected_token": self.token})
        self._set_busy(True)
        self.job = ExperienceJob(request, self)
        self.job.done.connect(self.show_result)
        self.job.failed.connect(self.on_error)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def show_result(self, data):
        self.token = data["token"]
        self.current_sid = self.sid.text().strip()
        state = data["session"]
        self.stage = state["stage"]
        details = [f"会话：{self.current_sid}", f"阶段：{self.stage}",
                   f"经历：{len(state['experiences'])} 条", ""]
        for number, item in enumerate(state["experiences"], 1):
            assessment = state["assessments"][number - 1]
            details.extend([f"【经历 {number}】", f"情境：{item.get('situation', '')}",
                            f"行动：{item.get('action', '')}", f"结果：{item.get('outcome', '')}",
                            f"分析：{'已保存' if assessment is not None else '尚未获得'}"])
            if assessment is not None:
                details.append("单经历分析原始内容：" + json.dumps(assessment, ensure_ascii=False, indent=2))
            details.append("")
        report = state.get("report")
        if report:
            details.append("【跨经历候选 · 未经过个人确认】")
            for number, candidate in enumerate(report.get("candidates", []), 1):
                details.extend([f"{number}. {candidate.get('name', '')}",
                                f"解释：{candidate.get('interpretation', '')}",
                                f"不确定性：{candidate.get('uncertainty', '')}"])
                for evidence in candidate.get("supports", []):
                    details.append(f"  证据：经历{evidence.get('experience_number')} "
                                   f"{evidence.get('source_field')}「{evidence.get('quote')}」")
                for evidence in candidate.get("possible_counterevidence", []):
                    details.append(f"  反证线索：经历{evidence.get('experience_number')} "
                                   f"{evidence.get('source_field')}「{evidence.get('quote')}」")
                details.append("")
            details.extend(["下一步待确认的问题：" + str(report.get("next_question", "")),
                            "分析限制：" + str(report.get("limitations", "")), ""])
        if state.get("draft"):
            details.append("【未完成的经历草稿】" + json.dumps(state["draft"], ensure_ascii=False))
        verification = state.get("verification")
        if verification:
            details.append("【验证状态】")
            details.append(f"候选：{verification.get('candidate_name')}")
            details.append(f"待回答：{verification.get('pending_question')}")
            details.append(f"已完成验证轮数：{len(verification.get('turns', []))}")
            if verification.get("pending_answer"):
                details.append("上一轮验证回答已保存但未分析，优先使用『重试验证』")
        self.summary.setPlainText("\n".join(details))
        reply = data.get("reply")
        self.response.setPlainText(
            (("Agent：" + reply["message"] + "\n模式：" + reply["mode"] + "\n") if reply else "只读载入\n")
            + "执行路径：" + " → ".join(data.get("path", [])) + "\n"
            + "写入状态：" + data["save"]
        )
        self.status.setText(f"会话 {self.current_sid} · {self.stage} · {data['save']}")
        if data["status"] == "completed" and data["save"] == "committed":
            self.message.clear()

    def on_error(self, error):
        self.status.setText("本轮失败或会话发生冲突，未确认写入；请重新载入。")
        self.token = None  # Require explicit reload after failure.
        QMessageBox.warning(self, "旧工作流执行失败", error)
