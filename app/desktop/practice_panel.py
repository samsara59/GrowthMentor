"""P1.3D Qt panel: confirmed A/B practice and feedback, using original PracticeStore."""
import json

from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import PayloadQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.practice_worker import MARKER
from app.agent.practice_alignment import alignment_issue


def invoke_worker(payload, timeout=900):
    return invoke_gateway(
        "app.desktop.practice_worker", MARKER, payload,
        timeout=timeout, error_limit=1400,
        missing="实践工作进程未返回数据", failure="实践操作失败",
        exit_error="实践工作进程异常退出，未确认本轮操作成功",
    )


class PracticeJob(PayloadQThread):
    def execute(self):
        return invoke_worker(self.payload)


class PracticePanel(QWidget):
    """A generated plan is only proposed until user clicks confirm."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = None
        self.current_sid = None
        self.token = None
        self.plans = []
        self.mentor_panel = None
        self.mentor_tabs = None
        self._running = False

        body = QVBoxLayout(self)
        self.tabs = QTabWidget()
        body.addWidget(self.tabs)
        practice_page = QWidget()
        practice_body = QVBoxLayout(practice_page)
        self.tabs.addTab(practice_page, "实践计划与记录")
        top = QHBoxLayout()
        self.session_id = QLineEdit("my_growth")
        self.session_id.setPlaceholderText("与成长导师使用同一会话 ID")
        self.sync_button = QPushButton("从导师同步会话")
        self.sync_button.clicked.connect(self.sync_from_mentor)
        self.load_button = QPushButton("刷新实践记录")
        self.load_button.clicked.connect(lambda: self.start("load"))
        top.addWidget(QLabel("会话 ID"))
        top.addWidget(self.session_id, 1)
        top.addWidget(self.sync_button)
        top.addWidget(self.load_button)
        practice_body.addLayout(top)

        options = QGridLayout()
        self.option_a = QLineEdit("算法研究")
        self.option_b = QLineEdit("产品开发")
        self.generate_button = QPushButton("由原导师模型生成 A/B 待确认方案")
        self.generate_button.clicked.connect(lambda: self.start("generate"))
        options.addWidget(QLabel("方向 A"), 0, 0)
        options.addWidget(self.option_a, 0, 1)
        options.addWidget(QLabel("方向 B"), 0, 2)
        options.addWidget(self.option_b, 0, 3)
        options.addWidget(self.generate_button, 1, 0, 1, 4)
        practice_body.addLayout(options)
        practice_body.addWidget(QLabel("实践计划 · 只有用户确认后才能进入 active"))

        plan_row = QHBoxLayout()
        self.plan = QComboBox()
        self.plan.currentIndexChanged.connect(self.display_selected)
        self.confirm_button = QPushButton("人工确认开始")
        self.cancel_button = QPushButton("取消方案")
        self.complete_button = QPushButton("确认完成 A/B 实践")
        self.confirm_button.clicked.connect(lambda: self.start("confirm"))
        self.cancel_button.clicked.connect(lambda: self.start("cancel"))
        self.complete_button.clicked.connect(lambda: self.start("complete"))
        plan_row.addWidget(self.plan, 1)
        plan_row.addWidget(self.confirm_button)
        plan_row.addWidget(self.cancel_button)
        plan_row.addWidget(self.complete_button)
        practice_body.addLayout(plan_row)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("选择实践方案后，显示真实 A/B 任务、控制条件和历史日志")
        practice_body.addWidget(self.details, 2)

        practice_body.addWidget(QLabel("记录真实实践（用户自述，不自动判定为能力优势）"))
        metrics = QHBoxLayout()
        self.arm = QComboBox()
        self.arm.addItems(["A", "B"])
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 240)
        self.minutes.setValue(45)
        self.willingness = QSpinBox()
        self.willingness.setRange(1, 5)
        self.willingness.setValue(3)
        self.engagement = QSpinBox()
        self.engagement.setRange(1, 5)
        self.engagement.setValue(3)
        for label, widget in (("活动", self.arm), ("分钟", self.minutes),
                              ("再次投入意愿", self.willingness), ("过程投入感", self.engagement)):
            metrics.addWidget(QLabel(label))
            metrics.addWidget(widget)
        practice_body.addLayout(metrics)
        self.reflection = QPlainTextEdit()
        self.reflection.setPlaceholderText("描述真实完成的步骤、投入或抗拒的原因。不可自动伪造实践经历。")
        self.reflection.setMaximumHeight(75)
        practice_body.addWidget(self.reflection)
        self.log_button = QPushButton("保存本次真实实践反馈")
        self.log_button.clicked.connect(lambda: self.start("log"))
        practice_body.addWidget(self.log_button)
        self.review_button = QPushButton("回到导师对话，复盘已记录的实践")
        self.review_button.clicked.connect(self.review_in_mentor)
        practice_body.addWidget(self.review_button)
        self.status = QLabel("请先刷新或从导师同步同一会话。")
        practice_body.addWidget(self.status)
        self.buttons = [self.sync_button, self.load_button, self.generate_button,
                        self.confirm_button, self.cancel_button, self.complete_button,
                        self.log_button, self.review_button]
        self.feedback_panel = PracticeFeedbackLoopPanel(lambda: self.session_id.text().strip(), self)
        self.tabs.addTab(self.feedback_panel, "决策—结果反馈闭环")
        self._busy(False)

    def set_mentor_panel(self, panel, tabs=None):
        self.mentor_panel = panel
        self.mentor_tabs = tabs

    def review_in_mentor(self):
        if self.mentor_panel is None or self.mentor_tabs is None:
            QMessageBox.warning(self, "导师复盘", "成长导师未连接")
            return
        p = self.selected()
        if p is None or not p.get("logs"):
            QMessageBox.warning(self, "导师复盘", "请先记录真实实践反馈")
            return
        sid = self.session_id.text().strip()
        if self.mentor_panel.session_id.text().strip() != sid:
            self.mentor_panel.session_id.setText(sid)
        # Only load the real session; sending the review remains an explicit user action.
        if getattr(self.mentor_panel, "active_sid", None) != sid:
            self.mentor_panel.start("load")
        self.mentor_panel.message.setPlainText(
            "请根据我已经保存的 A/B 实践记录，分析观察到的差异、可能的干扰因素和下一步要验证的问题。"
            "请不要把未经独立核验的自述提升为确定的优势标签。"
        )
        self.mentor_tabs.setCurrentWidget(self.mentor_panel)

    def sync_from_mentor(self):
        if self.mentor_panel is None:
            self.status.setText("成长导师尚未连接")
            return
        self.session_id.setText(self.mentor_panel.session_id.text().strip())
        self.start("load")

    def selected(self):
        pid = self.plan.currentData()
        return next((p for p in self.plans if p["plan_id"] == pid), None)

    def _busy(self, busy):
        self._running = busy
        for button in self.buttons:
            button.setEnabled(not busy)
        if getattr(self, "feedback_panel", None) is not None:
            self.feedback_panel.set_parent_busy(busy)
        for input_widget in (self.session_id, self.option_a, self.option_b, self.reflection):
            input_widget.setReadOnly(busy)
        self.plan.setEnabled(not busy)
        if busy:
            self.status.setText("原 PracticeStore 正在执行操作；完成后刷新。")
        else:
            self.display_selected()

    def display_selected(self):
        p = self.selected()
        if p is None:
            self.details.setPlainText("当前会话没有已保存的 A/B 实践方案。")
        else:
            protocol = p["protocol"]
            logs = p.get("logs", [])
            a_count = sum(x["arm"] == "A" for x in logs)
            b_count = sum(x["arm"] == "B" for x in logs)
            lines = [
                f"方案 #{p['plan_id']} | 状态：{p['status']}",
                f"A：{protocol.get('option_a','')}    B：{protocol.get('option_b','')}",
                f"待验证问题：{protocol.get('question','')}",
                f"共同问题：{protocol.get('common_problem','')}",
                f"A 任务：{protocol.get('task_a','')}",
                f"A 交付：{protocol.get('output_a','')}",
                f"B 任务：{protocol.get('task_b','')}",
                f"B 交付：{protocol.get('output_b','')}",
                f"每次建议投入：{protocol.get('minutes_per_session','')} 分钟",
                "控制条件：" + "；".join(protocol.get("constants", [])),
                "观察指标：" + "；".join(protocol.get("observations", [])),
                "局限性：" + str(protocol.get("limitations", "")),
                "确认问题：" + str(protocol.get("confirmation_question", "")),
                f"\n用户自述日志：A {a_count} 次，B {b_count} 次（完成至少需要每组 2 次）",
            ]
            for item in logs:
                lines.append(
                    f"#{item['log_id']} {item['arm']} {item['minutes']}分钟 "
                    f"意愿{item['willingness']}/5 投入{item['engagement']}/5 · {item['reflection']}"
                )
            issue = alignment_issue(protocol)
            if issue:
                lines.insert(0, "【质量阻断】" + issue + "。请取消并重新生成。")
            self.details.setPlainText("\n".join(lines))
        status = p["status"] if p else None
        orientation_error = alignment_issue(p["protocol"]) if p else None
        ready = (not self._running and self.token is not None
                 and self.session_id.text().strip() == self.current_sid)
        active = status == "active"
        self.review_button.setEnabled(not self._running and bool(p and p.get("logs")))
        self.confirm_button.setEnabled(ready and status == "proposed" and not orientation_error)
        self.cancel_button.setEnabled(ready and status in ("proposed", "active"))
        self.log_button.setEnabled(ready and active and not orientation_error)
        a_count = sum(x["arm"] == "A" for x in p.get("logs", [])) if p else 0
        b_count = sum(x["arm"] == "B" for x in p.get("logs", [])) if p else 0
        self.complete_button.setEnabled(ready and active and not orientation_error and a_count >= 2 and b_count >= 2)
        self.generate_button.setEnabled(ready and not any(x["status"] in ("proposed", "active") for x in self.plans))

    def start(self, action):
        if self.job is not None and self.job.isRunning():
            return
        sid = self.session_id.text().strip()
        if not sid:
            QMessageBox.warning(self, "实践会话", "请提供会话 ID")
            return
        payload = {"action": action, "session_id": sid}
        if action != "load":
            if self.current_sid != sid or self.token is None:
                QMessageBox.warning(self, "实践版本", "会话已更改，请先刷新实践记录")
                return
            payload["expected_token"] = self.token
            if action == "generate":
                payload.update({"option_a": self.option_a.text(), "option_b": self.option_b.text()})
            else:
                p = self.selected()
                if p is None:
                    QMessageBox.warning(self, "实践方案", "请先选择一个方案")
                    return
                payload["plan_id"] = p["plan_id"]
                if action in ("confirm", "cancel", "complete"):
                    labels = {"confirm": "确认开始执行这份实践？", "cancel": "确定取消这份实践？", "complete": "确认两组实践均已完成？"}
                    if QMessageBox.question(self, "人工确认", labels[action]) != QMessageBox.StandardButton.Yes:
                        return
                if action == "log":
                    reflection = self.reflection.toPlainText().strip()
                    if not reflection:
                        QMessageBox.warning(self, "真实反馈", "请填写本次实践的真实经历")
                        return
                    payload.update({"arm": self.arm.currentText(), "minutes": self.minutes.value(),
                                    "willingness": self.willingness.value(), "engagement": self.engagement.value(),
                                    "reflection": reflection})
        self._busy(True)
        self.job = PracticeJob(payload, self)
        self.job.done.connect(self.show_result)
        self.job.failed.connect(self.on_error)
        self.job.finished.connect(lambda: self._busy(False))
        self.job.start()

    def show_result(self, data):
        self.current_sid = data["session_id"]
        self.token = data["token"]
        previous = self.plan.currentData()
        self.plans = data["plans"]
        self.plan.blockSignals(True)
        self.plan.clear()
        for item in self.plans:
            proto = item["protocol"]
            self.plan.addItem(f"#{item['plan_id']} · {proto.get('option_a','')} / {proto.get('option_b','')} · {item['status']}", item["plan_id"])
        if previous is not None:
            idx = self.plan.findData(previous)
            if idx >= 0:
                self.plan.setCurrentIndex(idx)
        self.plan.blockSignals(False)
        self.display_selected()
        self.status.setText(data.get("message") or f"会话 {self.current_sid} · {len(self.plans)} 份真实实践记录")
        if data["status"] == "completed" and "日志 #" in data.get("message", ""):
            self.reflection.clear()
        self.feedback_panel.refresh()

    def on_error(self, error):
        self.token = None
        self.status.setText("操作未确认成功；请刷新实际实践状态")
        QMessageBox.warning(self, "实践操作失败", error)


class PracticeFeedbackLoopPanel(QWidget):
    """P15: GUI for preview → pre-registered decision → real outcome → user closure."""

    def __init__(self, session_id_getter, parent=None):
        super().__init__(parent)
        self.session_id_getter = session_id_getter
        self.job = None
        self._last_action = None
        self._refresh_after = False
        self._job_busy = False
        self._parent_busy = False
        self.last_preview = None
        self.last_evaluation = None
        self.status_data = {}

        layout = QVBoxLayout(self)
        note = QLabel(
            "决策—结果反馈闭环：先查看已完成实践，再登记事前预测；后续实践完成后比较两轮数据，"
            "最后由你确认复盘。所有分数均为用户自述，不等于客观能力、因果效果或长期优势。"
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        source_row = QHBoxLayout()
        self.source = QComboBox()
        self.followup = QComboBox()
        self.metric_selector = QComboBox()
        self.metric_selector.addItem("过程投入感", "engagement")
        self.metric_selector.addItem("再次投入意愿", "willingness")
        self.refresh_button = QPushButton("刷新闭环状态")
        self.preview_button = QPushButton("预览基线差异")
        source_row.addWidget(QLabel("已完成基线实践"))
        source_row.addWidget(self.source, 2)
        source_row.addWidget(QLabel("指标"))
        source_row.addWidget(self.metric_selector)
        source_row.addWidget(self.refresh_button)
        source_row.addWidget(self.preview_button)
        layout.addLayout(source_row)

        decision_row = QHBoxLayout()
        self.followup_prediction = QComboBox()
        self.followup_prediction.addItem("预计 A 更高", "A")
        self.followup_prediction.addItem("预计 B 更高", "B")
        self.followup_prediction.addItem("预计差异不明显", "uncertain")
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("事前预测理由（10–180 字）")
        self.register_button = QPushButton("确认并登记事前决策")
        decision_row.addWidget(QLabel("待跟进实践"))
        decision_row.addWidget(self.followup, 2)
        decision_row.addWidget(QLabel("预测"))
        decision_row.addWidget(self.followup_prediction)
        decision_row.addWidget(self.reason, 2)
        decision_row.addWidget(self.register_button)
        layout.addLayout(decision_row)

        result_row = QHBoxLayout()
        self.decision = QComboBox()
        self.evaluate_button = QPushButton("评估后续结果")
        self.reflection = QPlainTextEdit()
        self.reflection.setPlaceholderText("结果复盘（10–180 字）：记录实际观察、交付物变化和仍需核验的因素")
        self.reflection.setMaximumHeight(65)
        self.close_button = QPushButton("人工确认并保存结果")
        result_row.addWidget(QLabel("已登记决策"))
        result_row.addWidget(self.decision, 2)
        result_row.addWidget(self.evaluate_button)
        layout.addLayout(result_row)
        layout.addWidget(self.reflection)
        layout.addWidget(self.close_button)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("基线预览、事前决策、后续评估和人工确认结果")
        layout.addWidget(self.output, 1)
        self.status = QLabel("请刷新已有实践记录。")
        layout.addWidget(self.status)

        self.buttons = [
            self.refresh_button, self.preview_button, self.register_button,
            self.evaluate_button, self.close_button,
        ]
        self.refresh_button.clicked.connect(self.refresh)
        self.preview_button.clicked.connect(self.preview_source)
        self.register_button.clicked.connect(self.register_decision)
        self.evaluate_button.clicked.connect(self.evaluate_followup)
        self.close_button.clicked.connect(self.close_result)
        self.source.currentIndexChanged.connect(self._invalidate_preview)
        self.metric_selector.currentIndexChanged.connect(self._invalidate_preview)
        self.decision.currentIndexChanged.connect(self._invalidate_evaluation)
        self._busy(False)
        self.refresh()

    def _busy(self, busy):
        self._job_busy = busy
        self._apply_busy_state()

    def set_parent_busy(self, busy):
        self._parent_busy = busy
        self._apply_busy_state()

    def _apply_busy_state(self):
        busy = self._job_busy or self._parent_busy
        for button in self.buttons:
            button.setEnabled(not busy)
        for widget in (self.source, self.followup, self.metric_selector,
                       self.followup_prediction, self.reason, self.decision,
                       self.reflection):
            widget.setEnabled(not busy)
        if busy:
            self.status.setText("实践记录或反馈闭环正在执行；请等待当前操作完成。")

    def _start(self, action, **fields):
        if self.job is not None and self.job.isRunning():
            return
        sid = self.session_id_getter()
        if not sid:
            QMessageBox.warning(self, "实践反馈闭环", "请先填写会话 ID")
            return
        payload = {"action": action, "session_id": sid, **fields}
        self._last_action = action
        self._busy(True)
        self.job = PracticeJob(payload, self)
        self.job.done.connect(self._show_result)
        self.job.failed.connect(self._on_error)
        self.job.finished.connect(self._on_finished)
        self.job.start()

    def refresh(self):
        if self.job is not None and self.job.isRunning():
            self._refresh_after = True
            return
        self.last_preview = None
        self.last_evaluation = None
        self._start("feedback_status")

    def _populate(self, data):
        self.status_data = data
        self.source.blockSignals(True)
        self.source.clear()
        for item in data.get("completed_sources", []):
            options = item.get("options", {})
            label = (
                f"#{item['plan_id']} · {options.get('A', '')} / {options.get('B', '')}"
            )
            self.source.addItem(label, item["plan_id"])
        self.source.blockSignals(False)

        self.followup.clear()
        for item in data.get("unfinished_plans", []):
            if item.get("status") != "active":
                continue
            options = item.get("options", {})
            label = (
                f"#{item['plan_id']} · {options.get('A', '')} / {options.get('B', '')}"
            )
            self.followup.addItem(label, item["plan_id"])

        self.decision.blockSignals(True)
        self.decision.clear()
        for item in data.get("registered_decisions", []):
            state = "已闭环" if item.get("closed") else "待评估"
            self.decision.addItem(
                f"决策笔记 #{item['note_id']} · 预测 {item.get('prediction')} · {state}",
                item["note_id"],
            )
        self.decision.blockSignals(False)

        self.status.setText(
            f"合格完成实践 {data.get('eligible_completed_cards', 0)} 项 · "
            f"待确认后续计划 {len(data.get('unfinished_plans', []))} 项 · "
            f"已登记决策 {len(data.get('registered_decisions', []))} 项。"
            + str(data.get("message", ""))
        )

    def _invalidate_preview(self, *_):
        self.last_preview = None

    def _invalidate_evaluation(self, *_):
        self.last_evaluation = None

    def preview_source(self):
        source_id = self.source.currentData()
        if source_id is None:
            QMessageBox.information(self, "基线预览", "当前会话没有已完成且合格的 A/B 实践。")
            return
        self._start(
            "feedback_preview",
            source_id=int(source_id),
            metric=self.metric_selector.currentData(),
        )

    def register_decision(self):
        source_id = self.source.currentData()
        followup_id = self.followup.currentData()
        reason = self.reason.text().strip()
        if source_id is None or followup_id is None:
            QMessageBox.warning(self, "登记事前决策", "需要选择已完成的基线实践和 active 后续实践。")
            return
        if not self.last_preview or self.last_preview.get("source_plan_id") != source_id:
            QMessageBox.warning(self, "登记事前决策", "请先预览当前基线实践，确保登记使用最新来源指纹。")
            return
        if self.last_preview.get("metric") != self.metric_selector.currentData():
            QMessageBox.warning(self, "登记事前决策", "指标已变化，请重新预览。")
            return
        if QMessageBox.question(
            self, "明确确认",
            "确认将当前预测登记为事前决策？此记录会写入原成长笔记，不能代替后续真实实践。"
        ) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            "feedback_register",
            source_id=int(source_id),
            followup_id=int(followup_id),
            metric=self.metric_selector.currentData(),
            prediction=self.followup_prediction.currentData(),
            reason=reason,
            expected_source_fingerprint=self.last_preview["source_fingerprint"],
            confirmed=True,
        )

    def evaluate_followup(self):
        decision_id = self.decision.currentData()
        if decision_id is None:
            QMessageBox.information(self, "评估结果", "当前没有已登记的事前决策。")
            return
        self._start("feedback_evaluate", decision_note_id=int(decision_id))

    def close_result(self):
        decision_id = self.decision.currentData()
        reflection = self.reflection.toPlainText().strip()
        if decision_id is None:
            QMessageBox.warning(self, "确认结果", "请先选择一条已登记决策。")
            return
        if not self.last_evaluation or self.last_evaluation.get("decision_note_id") != decision_id:
            QMessageBox.warning(self, "确认结果", "请先评估当前决策的后续实践。")
            return
        if self.last_evaluation.get("status") != "evaluated_self_report_only":
            QMessageBox.information(self, "确认结果", "后续实践尚未完成；不能保存结果或形成经验。")
            return
        if self.last_evaluation.get("closure_note_id") is not None:
            QMessageBox.information(self, "确认结果", "该决策的结果已经由用户确认，不能重复写入。")
            return
        if QMessageBox.question(
            self, "人工确认结果",
            "确认将本次用户自述复盘写入原成长笔记？系统不会将其标记为客观验证的能力或因果结论。"
        ) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            "feedback_close",
            decision_note_id=int(decision_id),
            reflection=reflection,
            expected_source_fingerprint=self.last_evaluation["source_fingerprint"],
            expected_followup_fingerprint=self.last_evaluation["followup_fingerprint"],
            confirmed=True,
        )

    def _show_result(self, data):
        feedback = data.get("feedback", {})
        action = self._last_action
        self.output.setPlainText(json.dumps(feedback, ensure_ascii=False, indent=2))
        if action == "feedback_status":
            self._populate(feedback)
        elif action == "feedback_preview":
            self.last_preview = feedback
            self.status.setText(feedback.get("information_goal", "基线预览完成"))
        elif action == "feedback_register":
            self.status.setText(feedback.get("note", "事前决策已登记"))
            self._refresh_after = True
        elif action == "feedback_evaluate":
            self.last_evaluation = feedback
            self.status.setText(feedback.get("note", feedback.get("status", "评估完成")))
        elif action == "feedback_close":
            self.status.setText(feedback.get("note", "结果已由用户确认"))
            self.reflection.clear()
            self.last_evaluation = None
            self._refresh_after = True

    def _on_error(self, error):
        self.status.setText("P15 操作未确认成功；请刷新后检查原始记录。")
        QMessageBox.warning(self, "实践反馈闭环", error)

    def _on_finished(self):
        self.job = None
        self._busy(False)
        if self._refresh_after:
            self._refresh_after = False
            self.refresh()
