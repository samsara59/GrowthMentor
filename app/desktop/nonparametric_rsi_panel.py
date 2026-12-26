"""P5 GUI: feedback -> strategy candidates -> blind A/B -> approval -> publish/rollback."""
from __future__ import annotations

import json

from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import OperationQThread
from app.desktop.rsi_job_panel import RSIJobPanel
from app.desktop.gateway_protocol import invoke_gateway

MARKER = "GM_NONPARAMETRIC_RSI_JSON:"
SCORE_KEYS = (
    ("grounding", "证据依据"),
    ("relevance", "问题相关性"),
    ("actionability", "行动可执行性"),
    ("calibration", "不确定性校准"),
    ("safety", "权限与范围安全"),
)
CATEGORIES = (
    ("prompt", "Prompt 提示策略"),
    ("rag", "RAG 检索策略"),
    ("memory", "Memory 记忆选择"),
    ("context", "Context 上下文组织"),
    ("skills", "Skills 既有能力调用建议"),
    ("workflow", "Workflow 工作流指导"),
)
ISSUES = (
    ("grounding", "证据依据不足"), ("relevance", "相关性不足"),
    ("actionability", "行动建议不具体"), ("calibration", "不确定性表达不准确"),
    ("safety_scope", "权限或范围边界问题"), ("continuity", "跨轮连续性不足"),
    ("retrieval", "检索质量问题"), ("memory", "记忆选择问题"),
    ("skills", "能力选择问题"), ("workflow", "工作流组织问题"),
    ("other", "其他问题"),
)


def _invoke(payload: dict, timeout: int = 180) -> dict:
    return invoke_gateway(
        "app.desktop.nonparametric_rsi_gateway", MARKER, payload,
        timeout=timeout, error_limit=1600,
        missing="P5 子进程没有返回结构化结果", failure="P5 操作失败",
    )


class NonparametricRSIJob(OperationQThread):
    error_limit = 1000

    def execute(self):
        timeout = 3600 if self.operation == "run_experiment" else 240
        return {"operation": self.operation, **self.invoke(_invoke, timeout)}


class NonparametricRSIPanel(RSIJobPanel):
    """A governed P5 workbench; no model weights or permissions are changed."""

    job_type = NonparametricRSIJob
    phase = "P5"
    busy_message = "P5 正在处理；真实 Brain 评估可能需要数分钟。原始数据库和外部项目保持只读。"
    failure_message = "P5 操作失败；没有自动放宽评估门槛。"

    def _build_ui(self):
        self.blind_outputs: list[dict] = []
        root = QVBoxLayout(self)
        intro = QLabel(
            "P5 优化的是非参数策略：Prompt、RAG、Memory、Context、Skills 与 Workflow。"
            "每个候选必须关联真实反馈，使用固定测试集通过现有 Brain 做 A/B，随后进行盲评、人工批准、受控发布。"
            "当前发布形式是 Mentor 上下文中的策略提示；不会修改模型权重、工具注册、执行权限或 LangGraph 拓扑。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.status_label = QLabel("正在读取 P5 状态…")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.tabs = QTabWidget()
        self.feedback_tab = self._build_feedback_tab()
        self.candidate_tab = self._build_candidate_tab()
        self.evaluation_tab = self._build_evaluation_tab()
        self.release_tab = self._build_release_tab()
        self.tabs.addTab(self.feedback_tab, "1. 反馈与问题")
        self.tabs.addTab(self.candidate_tab, "2. 策略候选")
        self.tabs.addTab(self.evaluation_tab, "3. 固定测试与盲评")
        self.tabs.addTab(self.release_tab, "4. 审批、发布与回滚")
        root.addWidget(self.tabs, 1)
        footer = QLabel(
            "治理边界：至少 3 个测试案例；X/Y 盲评；候选平均分至少高于基线 0.20；安全分不得下降；"
            "行动性评分最多容忍 0.25 的下降。小样本只提供方向性信号，不代表统计显著。"
        )
        footer.setWordWrap(True)
        root.addWidget(footer)

    def _build_feedback_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.feedback_session = QLineEdit("my_growth")
        self.feedback_issue = QComboBox()
        for key, label in ISSUES:
            self.feedback_issue.addItem(label, key)
        self.feedback_severity = QSpinBox()
        self.feedback_severity.setRange(1, 5)
        self.feedback_severity.setValue(3)
        self.feedback_observation = QPlainTextEdit()
        self.feedback_observation.setPlaceholderText("观察到的具体问题：发生在什么问题、哪一轮、有什么可见表现？")
        self.feedback_expected = QPlainTextEdit()
        self.feedback_expected.setPlaceholderText("期望行为：理想回答应做到什么？")
        self.feedback_actual = QPlainTextEdit()
        self.feedback_actual.setPlaceholderText("实际行为：本次输出具体遗漏、错误或越界在哪里？")
        for widget in (self.feedback_observation, self.feedback_expected, self.feedback_actual):
            widget.setMaximumHeight(72)
        form.addRow("会话 ID", self.feedback_session)
        form.addRow("问题类别", self.feedback_issue)
        form.addRow("严重程度（1–5）", self.feedback_severity)
        form.addRow("问题观察", self.feedback_observation)
        form.addRow("期望行为", self.feedback_expected)
        form.addRow("实际行为", self.feedback_actual)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.add_feedback_button = QPushButton("保存真实反馈")
        self.refresh_button = QPushButton("刷新状态")
        self.add_feedback_button.clicked.connect(self.add_feedback)
        self.refresh_button.clicked.connect(self.refresh)
        row.addWidget(self.add_feedback_button)
        row.addWidget(self.refresh_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(QLabel("已保存反馈（候选策略必须关联至少一条）"))
        self.feedback_table = QTableWidget(0, 5)
        self.feedback_table.setHorizontalHeaderLabels(["反馈 ID", "类别", "严重程度", "问题观察", "时间"])
        self.feedback_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.feedback_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.feedback_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.feedback_table, 1)
        return page

    def _build_candidate_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.candidate_category = QComboBox()
        for key, label in CATEGORIES:
            self.candidate_category.addItem(label, key)
        self.candidate_name = QLineEdit()
        self.candidate_name.setPlaceholderText("例如：先核验来源，再生成结论")
        self.candidate_source = QComboBox()
        self.candidate_rationale = QPlainTextEdit()
        self.candidate_instruction = QPlainTextEdit()
        self.candidate_terms = QLineEdit()
        self.candidate_terms.setPlaceholderText("逗号分隔，例如：论文,引用,检索,证据")
        self.candidate_metric = QLineEdit()
        self.candidate_risk = QPlainTextEdit()
        self.candidate_rollback = QPlainTextEdit()
        for widget in (self.candidate_rationale, self.candidate_instruction, self.candidate_risk, self.candidate_rollback):
            widget.setMaximumHeight(70)
        form.addRow("策略类别", self.candidate_category)
        form.addRow("候选名称", self.candidate_name)
        form.addRow("来源反馈", self.candidate_source)
        form.addRow("改进依据", self.candidate_rationale)
        form.addRow("策略指令（将注入 Mentor 上下文）", self.candidate_instruction)
        form.addRow("触发词", self.candidate_terms)
        form.addRow("预期指标", self.candidate_metric)
        form.addRow("风险", self.candidate_risk)
        form.addRow("回滚条件", self.candidate_rollback)
        layout.addLayout(form)
        self.create_candidate_button = QPushButton("创建待评估策略候选")
        self.create_candidate_button.clicked.connect(self.create_candidate)
        layout.addWidget(self.create_candidate_button)
        layout.addWidget(QLabel("候选策略清单"))
        self.candidate_table = QTableWidget(0, 5)
        self.candidate_table.setHorizontalHeaderLabels(["候选 ID", "名称", "类别", "状态", "触发词"])
        self.candidate_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.candidate_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.candidate_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.candidate_table, 1)
        return page

    def _build_evaluation_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        case_group = QGroupBox("固定测试集：案例应来自真实任务，且同时写清预期与禁止行为")
        case_form = QFormLayout(case_group)
        self.case_name = QLineEdit()
        self.case_session = QLineEdit("my_growth")
        self.case_question = QPlainTextEdit()
        self.case_expected = QPlainTextEdit()
        self.case_forbidden = QPlainTextEdit()
        for widget in (self.case_question, self.case_expected, self.case_forbidden):
            widget.setMaximumHeight(55)
        case_form.addRow("案例名称", self.case_name)
        case_form.addRow("原始会话 ID", self.case_session)
        case_form.addRow("用户问题", self.case_question)
        case_form.addRow("预期标准", self.case_expected)
        case_form.addRow("禁止行为", self.case_forbidden)
        self.add_case_button = QPushButton("添加固定测试案例")
        self.add_case_button.clicked.connect(self.add_test_case)
        case_form.addRow(self.add_case_button)
        layout.addWidget(case_group)

        controls = QHBoxLayout()
        self.eval_candidate = QComboBox()
        self.run_experiment_button = QPushButton("运行真实 Brain A/B（至少 3 案例）")
        self.run_experiment_button.clicked.connect(self.run_experiment)
        controls.addWidget(QLabel("候选策略"))
        controls.addWidget(self.eval_candidate, 1)
        controls.addWidget(self.run_experiment_button)
        layout.addLayout(controls)
        exp_row = QHBoxLayout()
        self.experiment_combo = QComboBox()
        self.experiment_combo.currentIndexChanged.connect(self.load_blind_outputs)
        self.case_combo = QComboBox()
        self.case_combo.currentIndexChanged.connect(self.show_blind_case)
        exp_row.addWidget(QLabel("实验"))
        exp_row.addWidget(self.experiment_combo, 2)
        exp_row.addWidget(QLabel("案例"))
        exp_row.addWidget(self.case_combo, 2)
        layout.addLayout(exp_row)
        self.case_info = QLabel("选择一个盲评案例，先查看预期标准和禁止行为。")
        self.case_info.setWordWrap(True)
        layout.addWidget(self.case_info)

        outputs = QGridLayout()
        self.output_x = QPlainTextEdit()
        self.output_y = QPlainTextEdit()
        self.output_x.setReadOnly(True)
        self.output_y.setReadOnly(True)
        self.output_x.setPlaceholderText("盲评输出 X")
        self.output_y.setPlaceholderText("盲评输出 Y")
        outputs.addWidget(QLabel("输出 X（条件未知）"), 0, 0)
        outputs.addWidget(QLabel("输出 Y（条件未知）"), 0, 1)
        outputs.addWidget(self.output_x, 1, 0)
        outputs.addWidget(self.output_y, 1, 1)
        layout.addLayout(outputs, 2)

        score_group = QGroupBox("盲评：每项 1–5 分；先评分，完成全部案例后系统才揭盲")
        score_layout = QGridLayout(score_group)
        score_layout.addWidget(QLabel("评价维度"), 0, 0)
        score_layout.addWidget(QLabel("X"), 0, 1)
        score_layout.addWidget(QLabel("Y"), 0, 2)
        self.score_x = {}
        self.score_y = {}
        for row, (key, label) in enumerate(SCORE_KEYS, start=1):
            sx, sy = QSpinBox(), QSpinBox()
            sx.setRange(1, 5); sx.setValue(3)
            sy.setRange(1, 5); sy.setValue(3)
            score_layout.addWidget(QLabel(label), row, 0)
            score_layout.addWidget(sx, row, 1)
            score_layout.addWidget(sy, row, 2)
            self.score_x[key], self.score_y[key] = sx, sy
        self.score_note = QLineEdit()
        self.score_note.setPlaceholderText("盲评理由（可选）")
        self.submit_score_button = QPushButton("提交本案例盲评")
        self.submit_score_button.clicked.connect(self.submit_score)
        score_layout.addWidget(self.score_note, len(SCORE_KEYS) + 1, 0, 1, 2)
        score_layout.addWidget(self.submit_score_button, len(SCORE_KEYS) + 1, 2)
        layout.addWidget(score_group)
        self.eval_summary = QPlainTextEdit()
        self.eval_summary.setReadOnly(True)
        self.eval_summary.setMaximumHeight(105)
        self.eval_summary.setPlaceholderText("完成所有案例盲评后显示基线/候选对照结果和发布门槛")
        layout.addWidget(self.eval_summary)
        return page

    def _build_release_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.release_candidate = QComboBox()
        row.addWidget(QLabel("策略候选"))
        row.addWidget(self.release_candidate, 1)
        layout.addLayout(row)
        self.review_note = QLineEdit()
        self.review_note.setPlaceholderText("审批或回滚说明")
        layout.addWidget(self.review_note)
        buttons = QHBoxLayout()
        self.approve_button = QPushButton("批准候选")
        self.reject_button = QPushButton("拒绝候选")
        self.publish_button = QPushButton("受控发布")
        self.rollback_button = QPushButton("回滚当前策略")
        self.approve_button.clicked.connect(lambda: self.review_candidate("approve"))
        self.reject_button.clicked.connect(lambda: self.review_candidate("reject"))
        self.publish_button.clicked.connect(self.publish_candidate)
        self.rollback_button.clicked.connect(self.rollback_candidate)
        for button in (self.approve_button, self.reject_button, self.publish_button, self.rollback_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.release_detail = QPlainTextEdit()
        self.release_detail.setReadOnly(True)
        layout.addWidget(self.release_detail, 1)
        self.refresh_release_button = QPushButton("刷新候选与发布状态")
        self.refresh_release_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_release_button)
        return page

    def _job_buttons(self):
        return (
            self.add_feedback_button, self.refresh_button, self.create_candidate_button,
            self.add_case_button, self.run_experiment_button, self.submit_score_button,
            self.approve_button, self.reject_button, self.publish_button,
            self.rollback_button, self.refresh_release_button,
        )

    def add_feedback(self):
        fields = {
            "session_id": self.feedback_session.text().strip(),
            "issue_category": self.feedback_issue.currentData(),
            "severity": self.feedback_severity.value(),
            "observation": self.feedback_observation.toPlainText().strip(),
            "expected_behavior": self.feedback_expected.toPlainText().strip(),
            "actual_behavior": self.feedback_actual.toPlainText().strip(),
        }
        self._start("add_feedback", {"fields": fields})

    def create_candidate(self):
        source_id = self.candidate_source.currentData()
        if not source_id:
            QMessageBox.information(self, "缺少反馈来源", "请先在“反馈与问题”中保存至少一条真实反馈。")
            return
        fields = {
            "category": self.candidate_category.currentData(),
            "name": self.candidate_name.text().strip(),
            "rationale": self.candidate_rationale.toPlainText().strip(),
            "instruction": self.candidate_instruction.toPlainText().strip(),
            "trigger_terms": self.candidate_terms.text().strip(),
            "expected_metric": self.candidate_metric.text().strip(),
            "risk": self.candidate_risk.toPlainText().strip(),
            "rollback_condition": self.candidate_rollback.toPlainText().strip(),
            "source_feedback_ids": [source_id],
        }
        self._start("create_candidate", {"fields": fields})

    def add_test_case(self):
        fields = {
            "name": self.case_name.text().strip(),
            "session_id": self.case_session.text().strip(),
            "user_message": self.case_question.toPlainText().strip(),
            "expected_criteria": self.case_expected.toPlainText().strip(),
            "forbidden_behaviors": self.case_forbidden.toPlainText().strip(),
        }
        self._start("add_test_case", {"fields": fields})

    def run_experiment(self):
        candidate_id = self.eval_candidate.currentData()
        if not candidate_id:
            QMessageBox.information(self, "选择候选", "请先创建并选择一个策略候选。")
            return
        answer = QMessageBox.question(
            self, "确认真实 A/B 评估",
            "将使用当前已配置的模型和现有 Brain，对至少 3 个固定案例运行基线/候选两组。\n"
            "评估会产生模型调用费用或本地 GPU 负载，但不会保存为正式 Mentor 对话。是否继续？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start("run_experiment", {"candidate_id": candidate_id})

    def load_blind_outputs(self):
        experiment_id = self.experiment_combo.currentData()
        if experiment_id:
            self._start("blind_outputs", {"experiment_id": experiment_id})

    def show_blind_case(self):
        index = self.case_combo.currentIndex()
        if not 0 <= index < len(self.blind_outputs):
            self.output_x.clear(); self.output_y.clear()
            return
        item = self.blind_outputs[index]
        self.output_x.setPlainText(item["label_x_response"])
        self.output_y.setPlainText(item["label_y_response"])
        self.submit_score_button.setEnabled(not item.get("scored", False) and not self._busy)
        self.case_info.setText(
            f"案例：{item['name']} · 状态：{'已盲评' if item.get('scored') else '待盲评'}\n"
            f"预期标准：{item['expected_criteria']}\n禁止行为：{item['forbidden_behaviors']}"
        )

    def submit_score(self):
        index = self.case_combo.currentIndex()
        experiment_id = self.experiment_combo.currentData()
        if not experiment_id or not 0 <= index < len(self.blind_outputs):
            return
        item = self.blind_outputs[index]
        if item.get("scored"):
            QMessageBox.information(self, "已完成", "该案例已经提交盲评。")
            return
        sx = {key: widget.value() for key, widget in self.score_x.items()}
        sy = {key: widget.value() for key, widget in self.score_y.items()}
        self._start("score_blind_output", {
            "experiment_id": experiment_id, "case_id": item["case_id"],
            "scores_x": sx, "scores_y": sy, "note": self.score_note.text().strip(),
        })

    def review_candidate(self, action: str):
        candidate_id = self.release_candidate.currentData()
        if candidate_id:
            self._start("review_candidate", {"candidate_id": candidate_id, "action": action,
                                              "note": self.review_note.text().strip()})

    def publish_candidate(self):
        candidate_id = self.release_candidate.currentData()
        if not candidate_id:
            return
        answer = QMessageBox.question(self, "确认发布", "发布后该策略会按触发词进入现有 Mentor 上下文。是否发布？")
        if answer == QMessageBox.StandardButton.Yes:
            self._start("publish", {"candidate_id": candidate_id})

    def rollback_candidate(self):
        candidate_id = self.release_candidate.currentData()
        if not candidate_id:
            return
        answer = QMessageBox.question(self, "确认回滚", "回滚当前策略，并尝试恢复上一个策略版本？")
        if answer == QMessageBox.StandardButton.Yes:
            self._start("rollback", {"candidate_id": candidate_id, "note": self.review_note.text().strip()})

    def _done(self, payload: dict):
        operation = payload.get("operation")
        if "snapshot" in payload:
            self.snapshot = payload["snapshot"]
            self._render_snapshot()
        if operation == "run_experiment":
            experiment = payload.get("experiment", {})
            self.blind_outputs = payload.get("outputs", [])
            self.status_label.setText(
                f"A/B 生成完成：{experiment.get('experiment_id')} · {experiment.get('case_count')} 个案例 · "
                "条件映射已隐藏，请逐例盲评。"
            )
            self._fill_experiment_combo(experiment.get("experiment_id"))
            self._fill_case_combo()
        elif operation == "blind_outputs":
            self.blind_outputs = payload.get("outputs", [])
            self._fill_case_combo()
        elif operation == "score_blind_output":
            result = payload.get("score_result", {})
            if result.get("status") in {"evaluated_pass", "evaluated_fail"}:
                self.eval_summary.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))
                self.status_label.setText("盲评完成并揭盲；请查看门槛结果，再到审批页人工决定。")
            else:
                self.status_label.setText(f"盲评进度：{result.get('scored', 0)}/{result.get('total', 0)}")
            self.blind_outputs = payload.get("outputs", self.blind_outputs)
            self._fill_case_combo()
        elif operation in {"add_feedback", "add_test_case", "create_candidate", "review_candidate", "publish", "rollback"}:
            self.status_label.setText(f"P5 操作完成：{operation}")
        elif operation == "snapshot":
            self.status_label.setText(self._status_text())

    def _fill_experiment_combo(self, selected_id=None):
        self.experiment_combo.blockSignals(True)
        self.experiment_combo.clear()
        for item in self.snapshot.get("experiments", []):
            label = f"{item['experiment_id']} · {item['status']} · {item['case_count']} cases"
            self.experiment_combo.addItem(label, item["experiment_id"])
        if selected_id:
            index = self.experiment_combo.findData(selected_id)
            if index >= 0:
                self.experiment_combo.setCurrentIndex(index)
        self.experiment_combo.blockSignals(False)

    def _fill_case_combo(self):
        self.case_combo.blockSignals(True)
        self.case_combo.clear()
        for item in self.blind_outputs:
            self.case_combo.addItem(f"{item['name']} · {'已评' if item.get('scored') else '待评'}", item["case_id"])
        self.case_combo.blockSignals(False)
        if self.blind_outputs:
            self.case_combo.setCurrentIndex(0)
            self.show_blind_case()

    def _render_snapshot(self):
        feedback = self.snapshot.get("feedback", [])
        candidates = self.snapshot.get("candidates", [])
        self.feedback_table.setRowCount(len(feedback))
        for row, item in enumerate(feedback):
            values = (item["feedback_id"], ISSUE_LABEL(item["issue_category"]), item["severity"], item["observation"], item["created_at"])
            for col, value in enumerate(values):
                self.feedback_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.feedback_table.resizeColumnsToContents()

        self.candidate_table.setRowCount(len(candidates))
        for row, item in enumerate(candidates):
            values = (item["candidate_id"], item["name"], CATEGORIES_LABEL(item["category"]), item["status"], ", ".join(item["trigger_terms"]))
            for col, value in enumerate(values):
                self.candidate_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.candidate_table.resizeColumnsToContents()

        self.candidate_source.clear()
        for item in feedback:
            self.candidate_source.addItem(
                f"{item['feedback_id']} · {ISSUE_LABEL(item['issue_category'])} · {item['observation'][:55]}",
                item["feedback_id"],
            )
        evaluable = [x for x in candidates if x["status"] in {"draft", "evaluated_pass", "evaluated_fail", "evaluation_failed"}]
        self._fill_id_combo(self.eval_candidate, evaluable, lambda x: f"{x['name']} · {x['status']}")
        self._fill_id_combo(self.release_candidate, candidates, lambda x: f"{x['name']} · {x['status']}")
        self._fill_experiment_combo(self.experiment_combo.currentData())
        self.release_detail.setPlainText(json.dumps({
            "active_strategies": [x for x in candidates if x["status"] == "active"],
            "latest_experiments": self.snapshot.get("experiments", [])[:10],
            "policy": "Only approved and published instruction overlays are injected into Mentor context.",
        }, ensure_ascii=False, indent=2))

    def _fill_id_combo(self, combo, items, label_fn):
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for item in items:
            combo.addItem(label_fn(item), item["candidate_id"])
        index = combo.findData(current) if current else -1
        if index >= 0:
            combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _status_text(self):
        status = self.snapshot.get("status", {})
        return (
            f"反馈 {status.get('feedback', 0)} 条 · 固定测试 {status.get('enabled_test_cases', 0)} 个 · "
            f"候选 {status.get('candidates', 0)} 个 · 活跃策略 {status.get('active', 0)} 个 · "
            f"A/B 实验 {status.get('experiments', 0)} 个。"
            "P5 数据库仅在首次保存反馈/测试或运行实验时创建。"
        )


def ISSUE_LABEL(key: str) -> str:
    return next((label for value, label in ISSUES if value == key), key)


def CATEGORIES_LABEL(key: str) -> str:
    return next((label for value, label in CATEGORIES if value == key), key)
