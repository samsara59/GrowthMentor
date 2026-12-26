from __future__ import annotations

import json
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QLineEdit, QComboBox, QMessageBox, QFormLayout, QSpinBox,
)
from app.superagent.p10_complete_delivery import P10CompleteService
from app.signoff_mode import p8_signoff_mode


class P10CompletePanel(QWidget):
    """Unified data lineage, dataset freeze and governed P5/P6/P7 release console."""

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.service = P10CompleteService(root)
        self.signoff_mode = p8_signoff_mode()
        self._write_buttons = []
        layout = QVBoxLayout(self)

        intro = QLabel(
            "P10 完整治理：统一数据血缘、数据集冻结、P5/P6/P7 候选登记、评估、人工审批、"
            "P5 分阶段灰度、监测与回滚。P6 训练和 P7 架构热切换不会自动执行。"
            + ("当前处于 P8 人工签收模式：本页只读，写操作已禁用。" if self.signoff_mode else "")
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.layer = QComboBox()
        self.layer.addItems(["p5", "p6", "p7"])
        self.freeze_kind = QComboBox()
        self.freeze_kind.addItems([
            "p5_test_set", "p6_dataset", "p7_baseline",
            "accepted_evidence", "brain_runs", "all_metadata",
        ])
        self.dataset_key = QLineEdit()
        self.dataset_key.setPlaceholderText("P6 数据集 ID；其他冻结类型可留空")
        self.freeze_id = QLineEdit()
        self.freeze_id.setPlaceholderText("冻结后粘贴 freeze_id")
        self.native_id = QLineEdit()
        self.native_id.setPlaceholderText("P5 candidate_id / P6 adapter_id / P7 candidate_id")
        self.candidate_id = QLineEdit()
        self.candidate_id.setPlaceholderText("P10 candidate_id")
        self.source_refs = QLineEdit()
        self.source_refs.setPlaceholderText("证据引用，以逗号分隔；例如 brain_run_id,evidence_id")
        self.reviewer = QLineEdit("human")
        self.judge_model = QLineEdit("qwen3:4b")
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("审批/回滚理由，至少 12 个字符")
        self.confirmation = QLineEdit()
        self.confirmation.setPlaceholderText("按操作要求输入明确确认短语")
        self.rollout_pct = QSpinBox()
        self.rollout_pct.setRange(25, 100)
        self.rollout_pct.setSingleStep(25)
        self.rollout_pct.setValue(25)
        form.addRow("RSI 层", self.layer)
        form.addRow("冻结类型", self.freeze_kind)
        form.addRow("数据集 ID", self.dataset_key)
        form.addRow("Freeze ID", self.freeze_id)
        form.addRow("原生候选 ID", self.native_id)
        form.addRow("P10 候选 ID", self.candidate_id)
        form.addRow("来源引用", self.source_refs)
        form.addRow("审核人", self.reviewer)
        form.addRow("独立评估模型", self.judge_model)
        form.addRow("理由", self.reason)
        form.addRow("确认短语", self.confirmation)
        form.addRow("灰度目标百分比", self.rollout_pct)
        layout.addLayout(form)

        row1 = QHBoxLayout()
        self.refresh_button = QPushButton("刷新总状态")
        self.sync_button = QPushButton("同步数据与血缘")
        self.freeze_button = QPushButton("冻结数据集")
        self.diagnose_button = QPushButton("L1/L2/L3 诊断")
        self._write_buttons.extend([self.sync_button, self.freeze_button, self.diagnose_button])
        row1.addWidget(self.refresh_button)
        row1.addWidget(self.sync_button)
        row1.addWidget(self.freeze_button)
        row1.addWidget(self.diagnose_button)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        for label, callback in (
            ("登记候选", self.register_candidate),
            ("运行 P5 A/B", self.run_p5_experiment),
            ("P6 前后输出盲评", self.evaluate_p6_outputs),
            ("评估候选", self.evaluate_candidate),
            ("批准候选", self.approve_candidate),
            ("拒绝候选", self.reject_candidate),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row2.addWidget(button)
            self._write_buttons.append(button)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        for label, callback in (
            ("启动 P5 10% 灰度", self.start_canary),
            ("监测灰度", self.monitor),
            ("推进灰度", self.advance),
            ("回滚", self.rollback),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row3.addWidget(button)
            self._write_buttons.append(button)
        self.watch = QPushButton("持续监测")
        self.watch.setCheckable(True)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(60000)
        self.monitor_timer.timeout.connect(self._poll_canary)
        self.watch.toggled.connect(self._watch_changed)
        self.candidate_id.textChanged.connect(lambda: self.watch.setChecked(False))
        self._write_buttons.append(self.watch)
        row3.addWidget(self.watch)
        layout.addLayout(row3)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("P10 状态、冻结指纹、评估结果、审批和灰度监测记录")
        layout.addWidget(self.output, 1)

        self.refresh_button.clicked.connect(self.refresh)
        for button in self._write_buttons:
            button.setEnabled(not self.signoff_mode)
        self.sync_button.clicked.connect(self.sync)
        self.freeze_button.clicked.connect(self.freeze)
        self.diagnose_button.clicked.connect(self.diagnose)

    def _show(self, result):
        self.output.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))

    def _run(self, callback):
        try:
            self._show(callback())
        except Exception as exc:
            QMessageBox.warning(self, "P10 操作未完成", f"{type(exc).__name__}: {exc}")

    def refresh(self):
        self._run(self.service.status)

    def sync(self):
        self._run(self.service.sync)

    def freeze(self):
        self._run(lambda: self.service.freeze_dataset(
            self.freeze_kind.currentText(), self.dataset_key.text().strip()
        ))

    def diagnose(self):
        self._run(self.service.diagnose)

    def register_candidate(self):
        refs = [x.strip() for x in self.source_refs.text().split(",") if x.strip()]
        self._run(lambda: self.service.register_candidate(
            self.layer.currentText(), self.native_id.text().strip(),
            self.freeze_id.text().strip(), refs or [self.freeze_id.text().strip()],
            self.reason.text().strip(),
        ))

    def run_p5_experiment(self):
        self._run(lambda: self.service.run_p5_experiment(self.candidate_id.text().strip()))

    def evaluate_p6_outputs(self):
        self._run(lambda: self.service.evaluate_p6_outputs(
            self.candidate_id.text().strip(), self.judge_model.text().strip(),
            self.confirmation.text().strip(),
        ))

    def evaluate_candidate(self):
        self._run(lambda: self.service.evaluate_candidate(self.candidate_id.text().strip()))

    def approve_candidate(self):
        self._run(lambda: self.service.approve_candidate(
            self.candidate_id.text().strip(), "approve", self.reviewer.text().strip(),
            self.reason.text().strip(), self.confirmation.text().strip(),
        ))

    def reject_candidate(self):
        self._run(lambda: self.service.approve_candidate(
            self.candidate_id.text().strip(), "reject", self.reviewer.text().strip(),
            self.reason.text().strip(), self.confirmation.text().strip(),
        ))

    def start_canary(self):
        cid = self.candidate_id.text().strip()
        self._run(lambda: self.service.start_canary(cid, self.confirmation.text().strip()))

    def _watch_changed(self, enabled):
        if enabled:
            candidate = self.candidate_id.text().strip()
            if self.signoff_mode or not candidate or QMessageBox.question(
                self, "持续监测", f"本页可见时每分钟监测 {candidate}？发现严重反馈或质量退化时会自动回滚 P5。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                self.watch.setChecked(False)
                return
            self.watch.setText("停止监测")
            self.monitor_timer.start()
        else:
            self.monitor_timer.stop()
            self.watch.setText("持续监测")

    def hideEvent(self, event):
        self.watch.setChecked(False)
        super().hideEvent(event)

    def _poll_canary(self):
        if not self.watch.isChecked() or not self.isVisible() or self.signoff_mode:
            self.watch.setChecked(False)
            return
        try:
            result = self.service.monitor_rollout(self.candidate_id.text().strip())
        except Exception as exc:
            self.watch.setChecked(False)
            self.output.setPlainText(f"监测已停止 · {type(exc).__name__} · {exc}")
            return
        self._show(result)
        if result["automatic_rollback"] or result["status"] == "monitor_unavailable":
            self.watch.setChecked(False)

    def monitor(self):
        self._run(lambda: self.service.monitor_rollout(self.candidate_id.text().strip()))

    def advance(self):
        cid = self.candidate_id.text().strip()
        self._run(lambda: self.service.advance_canary(
            cid, self.rollout_pct.value(), self.reviewer.text().strip(),
            self.reason.text().strip(), self.confirmation.text().strip(),
        ))

    def rollback(self):
        cid = self.candidate_id.text().strip()
        self._run(lambda: self.service.rollback(
            cid, self.reason.text().strip(), self.confirmation.text().strip()
        ))
