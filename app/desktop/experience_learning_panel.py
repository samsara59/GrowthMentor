"""P4 desktop panel for reviewing cross-project experience hypotheses."""
from __future__ import annotations


from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.gateway_jobs import OperationQThread
from app.desktop.gateway_protocol import invoke_gateway

MARKER = "GM_CROSS_PROJECT_JSON:"


def _invoke(payload: dict, timeout: int = 180) -> dict:
    return invoke_gateway(
        "app.desktop.experience_learning_gateway", MARKER, payload,
        timeout=timeout, error_limit=1200,
        missing="跨项目学习进程没有返回结构化结果", failure="跨项目学习操作失败",
    )


class CrossProjectJob(OperationQThread):
    error_limit = 700

    def execute(self):
        result = {}
        if self.operation != "refresh":
            result = self.invoke(_invoke, 600 if self.operation == "scan" else 180)
        if "snapshot" not in result:
            result = {"snapshot": _invoke({"operation": "snapshot"}), **result}
        return {"kind": self.operation, **result}


class CrossProjectLearningPanel(QWidget):
    """Human-reviewed bridge from accepted project evidence to transfer hypotheses."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: CrossProjectJob | None = None
        self.suggestions: list[dict] = []
        self.patterns: list[dict] = []
        self.current_suggestion_id: str | None = None
        self.current_pattern_id: str | None = None
        self._busy = False

        root = QVBoxLayout(self)
        intro = QLabel(
            "从 P3 已确认的本人/团队实践证据中，寻找跨项目重复出现的工作机制。"
            "共享标签只用于发现候选；可迁移模式必须由人补充机制、适用条件、边界和下一步验证，并单独审核。"
            "项目事件、Agent 行为、未知归属和未审核记录不会形成个人经验结论。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        controls = QHBoxLayout()
        self.scan_button = QPushButton("扫描已确认的跨项目证据")
        self.refresh_button = QPushButton("刷新")
        self.scan_button.clicked.connect(self.scan)
        self.refresh_button.clicked.connect(self.refresh)
        controls.addWidget(self.scan_button)
        controls.addWidget(self.refresh_button)
        controls.addStretch(1)
        root.addLayout(controls)

        self.summary = QLabel("尚未扫描。扫描只读取 P3 证据台账，并在独立 P4 数据库记录候选。")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        root.addWidget(QLabel("一、跨项目共享信号候选"))
        self.suggestion_table = QTableWidget(0, 5)
        self.suggestion_table.setHorizontalHeaderLabels(["共享信号", "归属范围", "实践项目数", "证据数", "项目"])
        self.suggestion_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.suggestion_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.suggestion_table.horizontalHeader().setStretchLastSection(True)
        self.suggestion_table.itemSelectionChanged.connect(self.show_suggestion)
        root.addWidget(self.suggestion_table, 2)

        self.suggestion_detail = QPlainTextEdit()
        self.suggestion_detail.setReadOnly(True)
        self.suggestion_detail.setPlaceholderText("选择候选组，检查涉及的项目、原始证据定位和共享关键词。")
        self.suggestion_detail.setMaximumHeight(150)
        root.addWidget(self.suggestion_detail)

        root.addWidget(QLabel("二、撰写迁移假设（不能只填写一个优势名称）"))
        form = QGridLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("模式名称，例如：先定位根因，再建立可回归的修复闭环")
        self.mechanism = QPlainTextEdit()
        self.mechanism.setPlaceholderText("机制：在不同项目中重复出现的具体做法是什么？（10–1200字）")
        self.conditions = QPlainTextEdit()
        self.conditions.setPlaceholderText("适用条件：什么任务、输入或约束下适用？（5–600字）")
        self.boundaries = QPlainTextEdit()
        self.boundaries.setPlaceholderText("边界：什么情况下不适用？有哪些反例或限制？（5–600字）")
        self.transfer = QPlainTextEdit()
        self.transfer.setPlaceholderText("迁移假设：如何把该机制迁移到另一个实践项目？（10–1200字）")
        self.next_test = QPlainTextEdit()
        self.next_test.setPlaceholderText("下一步验证：设计一个可观察、可证伪的小测试。（5–600字）")
        for widget in (self.mechanism, self.conditions, self.boundaries, self.transfer, self.next_test):
            widget.setMaximumHeight(82)
        form.addWidget(QLabel("模式名称"), 0, 0)
        form.addWidget(self.name, 0, 1, 1, 3)
        form.addWidget(QLabel("迁移机制"), 1, 0)
        form.addWidget(self.mechanism, 1, 1)
        form.addWidget(QLabel("适用条件"), 1, 2)
        form.addWidget(self.conditions, 1, 3)
        form.addWidget(QLabel("适用边界"), 2, 0)
        form.addWidget(self.boundaries, 2, 1)
        form.addWidget(QLabel("迁移假设"), 2, 2)
        form.addWidget(self.transfer, 2, 3)
        form.addWidget(QLabel("下一步验证"), 3, 0)
        form.addWidget(self.next_test, 3, 1, 1, 3)
        root.addLayout(form)
        self.create_button = QPushButton("保存为待审核迁移模式")
        self.create_button.clicked.connect(self.create_pattern)
        root.addWidget(self.create_button)

        root.addWidget(QLabel("三、已保存的跨项目模式"))
        self.pattern_table = QTableWidget(0, 5)
        self.pattern_table.setHorizontalHeaderLabels(["模式", "共享信号", "归属", "项目数", "状态"])
        self.pattern_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pattern_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.pattern_table.horizontalHeader().setStretchLastSection(True)
        self.pattern_table.itemSelectionChanged.connect(self.show_pattern)
        root.addWidget(self.pattern_table, 2)
        self.pattern_detail = QPlainTextEdit()
        self.pattern_detail.setReadOnly(True)
        self.pattern_detail.setPlaceholderText("选择模式，检查完整机制、来源指纹和审核历史。")
        self.pattern_detail.setMaximumHeight(150)
        root.addWidget(self.pattern_detail)

        review = QHBoxLayout()
        self.review_note = QLineEdit()
        self.review_note.setMaxLength(1000)
        self.review_note.setPlaceholderText("审核备注（可选，最多 1000 字）")
        self.accept_button = QPushButton("确认迁移假设")
        self.reject_button = QPushButton("排除模式")
        self.reopen_button = QPushButton("重新打开")
        self.accept_button.clicked.connect(lambda: self.review("accept"))
        self.reject_button.clicked.connect(lambda: self.review("reject"))
        self.reopen_button.clicked.connect(lambda: self.review("reopen"))
        review.addWidget(self.review_note, 1)
        review.addWidget(self.accept_button)
        review.addWidget(self.reject_button)
        review.addWidget(self.reopen_button)
        root.addLayout(review)

        self.status = QLabel(
            "只有本人归属、来源仍有效且已确认的迁移模式，才可能按问题相关性进入成长导师上下文。"
            "团队模式仅用于团队经验管理，不会被当作个人能力。"
        )
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.buttons = [self.scan_button, self.refresh_button, self.create_button,
                        self.accept_button, self.reject_button, self.reopen_button]
        self._set_busy(False)
        self.refresh()

    def _set_busy(self, busy: bool):
        self._busy = busy
        for button in self.buttons:
            button.setEnabled(not busy)
        for widget in (self.name, self.mechanism, self.conditions, self.boundaries, self.transfer, self.next_test, self.review_note):
            widget.setReadOnly(busy)
        if busy:
            self.status.setText("正在分析或读取 P3 已审核证据；原始数据库与外部项目保持只读。")
        else:
            self._update_selection_buttons()

    def _update_selection_buttons(self):
        has_suggestion = self.current_suggestion_id is not None and not self._busy
        has_pattern = self.current_pattern_id is not None and not self._busy
        self.create_button.setEnabled(has_suggestion)
        self.accept_button.setEnabled(has_pattern)
        self.reject_button.setEnabled(has_pattern)
        self.reopen_button.setEnabled(has_pattern)

    def _start(self, operation: str, payload: dict | None = None):
        if self.job is not None and self.job.isRunning():
            return
        self._set_busy(True)
        self.job = CrossProjectJob(operation, payload, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def refresh(self):
        self._start("refresh")

    def scan(self):
        self._start("scan")

    def create_pattern(self):
        if not self.current_suggestion_id:
            QMessageBox.information(self, "选择候选", "请先选择一个跨项目候选组。")
            return
        fields = {
            "name": self.name.text().strip(),
            "mechanism": self.mechanism.toPlainText().strip(),
            "conditions": self.conditions.toPlainText().strip(),
            "boundaries": self.boundaries.toPlainText().strip(),
            "transfer_hypothesis": self.transfer.toPlainText().strip(),
            "next_test": self.next_test.toPlainText().strip(),
        }
        self._start("create_pattern", {"suggestion_id": self.current_suggestion_id, "fields": fields})

    def review(self, action: str):
        if not self.current_pattern_id:
            return
        self._start("review_pattern", {
            "pattern_id": self.current_pattern_id, "action": action,
            "note": self.review_note.text().strip(),
        })

    def show_suggestion(self):
        row = self.suggestion_table.currentRow()
        self.current_suggestion_id = None
        if 0 <= row < len(self.suggestions):
            item = self.suggestions[row]
            self.current_suggestion_id = item["suggestion_id"]
            lines = [
                f"共享信号：{item['concept_label']}",
                f"行为归属范围：{item['actor_scope']}",
                f"涉及项目：{'、'.join(item.get('project_names', []))}",
                f"匹配关键词：{'、'.join(item.get('matched_keywords', []))}",
                f"当前可用：{'是' if item.get('eligible') else '否；' + item.get('stale_reason', '')}",
                "说明：共享标签由固定规则产生，仅用于定位候选，不代表模型判断了能力或迁移有效性。",
                "原始证据：",
            ]
            for card in item.get("evidence", []):
                lines.append(
                    f"- [{card['project_name']}] {card['title']} | {card['source_ref']} | "
                    f"{card['source_type']} | {card['source_fingerprint'][:12]}\n  {card['summary']}"
                )
            self.suggestion_detail.setPlainText("\n".join(lines))
        else:
            self.suggestion_detail.clear()
        self._update_selection_buttons()

    def show_pattern(self):
        row = self.pattern_table.currentRow()
        self.current_pattern_id = None
        if 0 <= row < len(self.patterns):
            item = self.patterns[row]
            self.current_pattern_id = item["pattern_id"]
            lines = [
                f"模式：{item['name']}", f"状态：{item['effective_status']}",
                f"共享信号：{item['concept_label']}", f"归属范围：{item['actor_scope']}",
                f"项目：{'、'.join(item.get('project_names', []))}",
                f"迁移机制：{item['mechanism']}", f"适用条件：{item['conditions']}",
                f"边界：{item['boundaries']}", f"迁移假设：{item['transfer_hypothesis']}",
                f"下一步验证：{item['next_test']}",
                f"证据有效：{'是' if item['evidence_valid'] else '否；禁止确认'}",
                "来源：",
            ]
            for card in item.get("evidence", []):
                lines.append(f"- {card['project_id']} / {card['source_ref']} / {card['title_snapshot']} / {card['evidence_fingerprint'][:12]}")
            for event in item.get("events", []):
                lines.append(f"审核历史：{event['action']} · {event['previous_status']} → {event['new_status']} · {event['created_at']} · {event['note']}")
            self.pattern_detail.setPlainText("\n".join(lines))
        else:
            self.pattern_detail.clear()
        self._update_selection_buttons()

    def _done(self, payload: dict):
        snapshot = payload.get("snapshot", {})
        status = snapshot.get("status", {})
        self.suggestions = snapshot.get("suggestions", [])
        self.patterns = snapshot.get("patterns", [])
        self.current_suggestion_id = None
        self.current_pattern_id = None

        self.suggestion_table.setRowCount(len(self.suggestions))
        for row, item in enumerate(self.suggestions):
            values = [item["concept_label"], "本人" if item["actor_scope"] == "user" else "团队",
                      str(item["project_count"]), str(item["evidence_count"]), "、".join(item.get("project_names", []))]
            for col, value in enumerate(values):
                self.suggestion_table.setItem(row, col, QTableWidgetItem(value))

        self.pattern_table.setRowCount(len(self.patterns))
        status_labels = {"draft": "待审核", "accepted": "已确认", "rejected": "已排除", "stale": "来源失效"}
        for row, item in enumerate(self.patterns):
            values = [item["name"], item["concept_label"], "本人" if item["actor_scope"] == "user" else "团队",
                      str(len(item.get("project_ids", []))), status_labels.get(item["effective_status"], item["effective_status"])]
            for col, value in enumerate(values):
                self.pattern_table.setItem(row, col, QTableWidgetItem(value))

        self.suggestion_detail.clear()
        self.pattern_detail.clear()
        self.summary.setText(
            f"P4 数据库：{'已创建' if status.get('database_exists') else '尚未创建'}；"
            f"P3 证据库：{'存在' if status.get('evidence_database_exists') else '不存在'}；"
            f"扫描次数：{status.get('runs', 0)}；候选组：{status.get('suggestions', 0)}；"
            f"待审核模式：{status.get('draft_patterns', 0)}；已确认模式：{status.get('accepted_patterns', 0)}；"
            f"已排除模式：{status.get('rejected_patterns', 0)}；来源失效：{status.get('stale_patterns', 0)}。"
        )
        if payload.get("kind") == "scan":
            result = payload.get("scan", {})
            if result.get("status") == "blocked":
                self.status.setText(result.get("reason", "扫描被阻断"))
            else:
                counts = result.get("counts", {})
                self.status.setText(
                    f"扫描完成：读取 {counts.get('scanned', 0)} 条，符合条件 {counts.get('eligible', 0)} 条，"
                    f"发现 {result.get('suggestions_found', 0)} 个跨项目共享信号。"
                    "请检查来源后再撰写迁移假设。"
                )
        elif payload.get("kind") == "create_pattern":
            pattern = payload.get("pattern", {})
            self.status.setText(f"已保存待审核模式：{pattern.get('name', '')}。尚未进入导师上下文。")
        elif payload.get("kind") == "review_pattern":
            pattern = payload.get("pattern", {})
            self.status.setText(f"模式状态：{pattern.get('effective_status', pattern.get('status', 'unknown'))}。来源失效时不会注入导师上下文。")
        else:
            self.status.setText("已刷新。扫描候选和模式审核记录均来自本地 P3/P4 台账。")
        self._update_selection_buttons()

    def _failed(self, error: str):
        self.status.setText("操作失败；没有将模型生成或未审核内容写入个人认知：" + error)
        QMessageBox.warning(self, "跨项目学习操作失败", error)
