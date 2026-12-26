"""P3 evidence inbox: source review and attribution, not strength diagnosis."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.desktop.data import ROOT
from app.desktop.gateway_jobs import GatewayQThread
from app.desktop.gateway_protocol import invoke_gateway

MARKER = "GM_EVIDENCE_BRIDGE_JSON:"
ACTOR_LABELS = {
    "unknown": "未知",
    "user": "本人",
    "team": "团队",
    "agent": "Agent/自动化",
}
STATUS_LABELS = {"pending": "待审核", "accepted": "已确认来源/归属", "rejected": "已排除"}
SOURCE_LABELS = {
    "practice_ab": "A/B 实践",
    "experience_record": "原始经历",
    "project_event": "项目事件",
    "practice_project_metadata": "ScholarRSI 项目元数据（需本人补充参与说明）",
}


def _invoke(payload: dict, timeout: int = 180) -> dict:
    return invoke_gateway(
        "app.desktop.evidence_gateway", MARKER, payload,
        timeout=timeout, error_limit=1200,
        missing="证据工作进程没有返回结构化结果", failure="证据操作失败",
    )


class EvidenceJob(GatewayQThread):
    error_limit = 600

    def __init__(self, operation: str, payload: dict, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.payload = payload

    def execute(self):
        response = {"kind": self.operation}
        if self.operation != "refresh":
            timeout = 600 if self.operation == "sync" else 180
            response["result"] = _invoke(self.payload, timeout=timeout)
        response["status"] = _invoke({"operation": "status"})
        listing = _invoke({"operation": "list", "session_id": self.payload.get("session_id")})
        response["cards"] = listing.get("cards", [])
        return response


class EvidenceBridgePanel(QWidget):
    """Review source evidence and actor attribution before cognition can reuse it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: EvidenceJob | None = None
        self.cards: list[dict] = []
        self.current_id: str | None = None
        self._busy = False

        root = QVBoxLayout(self)
        intro = QLabel(
            "将原始经历、完成的 A/B 实践、项目事件和 ScholarRSI 项目元数据汇入独立证据台账。"
            "ScholarRSI 仅读取 projects 表的项目 ID/名称/状态/时间；不读取论文正文、私人批注、文献内容或模型输出。"
            "元数据卡必须由本人补充实际参与说明并确认，不能单独证明能力。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        controls = QHBoxLayout()
        self.session_id = QLineEdit("my_growth")
        self.session_id.setMaxLength(64)
        self.session_id.setPlaceholderText("GrowthMentor 会话 ID")
        self.sync_button = QPushButton("同步当前会话、项目事件与 ScholarRSI 项目元数据")
        self.refresh_button = QPushButton("刷新证据")
        self.sync_button.clicked.connect(self.sync)
        self.refresh_button.clicked.connect(self.refresh)
        controls.addWidget(QLabel("会话 ID"))
        controls.addWidget(self.session_id, 1)
        controls.addWidget(self.sync_button)
        controls.addWidget(self.refresh_button)
        root.addLayout(controls)

        self.summary = QLabel("证据台账尚未初始化。点击同步后才会创建独立证据数据库。")
        root.addWidget(self.summary)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["来源", "项目", "证据记录", "行为归属", "审核状态", "来源时间"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.show_selected)
        root.addWidget(self.table, 2)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一条证据，查看原始来源定位、摘要、验证边界与审核历史。")
        root.addWidget(self.detail, 2)

        review = QGridLayout()
        self.actor = QComboBox()
        for key, label in ACTOR_LABELS.items():
            self.actor.addItem(label, key)
        self.project = QComboBox()
        self.project.addItem("不关联具体项目", None)
        self._load_projects()
        self.note = QLineEdit()
        self.note.setMaxLength(1000)
        self.note.setPlaceholderText("ScholarRSI 元数据卡需写明本人/团队实际参与的工作（至少 20 字）；其他卡可补充归属依据")
        self.accept_button = QPushButton("确认来源与行为归属")
        self.reject_button = QPushButton("排除此证据")
        self.reopen_button = QPushButton("重新打开审核")
        self.accept_button.clicked.connect(lambda: self.review("accept"))
        self.reject_button.clicked.connect(lambda: self.review("reject"))
        self.reopen_button.clicked.connect(lambda: self.review("reopen"))
        review.addWidget(QLabel("行为归属"), 0, 0)
        review.addWidget(self.actor, 0, 1)
        review.addWidget(QLabel("关联项目"), 0, 2)
        review.addWidget(self.project, 0, 3)
        review.addWidget(self.note, 1, 0, 1, 4)
        review.addWidget(self.accept_button, 2, 1)
        review.addWidget(self.reject_button, 2, 2)
        review.addWidget(self.reopen_button, 2, 3)
        root.addLayout(review)

        self.status = QLabel("提示：只有已确认的经历证据会按问题相关性进入导师上下文；项目事件必须明确提及项目。")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.buttons = [self.sync_button, self.refresh_button, self.accept_button,
                        self.reject_button, self.reopen_button]
        self._set_busy(False)
        self.refresh()

    def _load_projects(self):
        selected = self.project.currentData() if self.project.count() else None
        self.project.clear()
        self.project.addItem("不关联具体项目", None)
        try:
            data = _invoke({"operation": "projects"})
            options = data.get("projects", [])
        except Exception:
            try:
                data = json.loads((ROOT / "config" / "superagent_projects.json").read_text(encoding="utf-8-sig"))
                options = data.get("projects", [])
            except (OSError, ValueError, TypeError):
                options = []
        for item in options:
            if isinstance(item, dict) and item.get("id"):
                self.project.addItem(str(item.get("name", item["id"])), str(item["id"]))
        index = self.project.findData(selected)
        if index >= 0:
            self.project.setCurrentIndex(index)

    def _set_busy(self, busy: bool):
        self._busy = busy
        for button in self.buttons:
            button.setEnabled(not busy)
        self.session_id.setReadOnly(busy)
        self.actor.setEnabled(not busy)
        self.project.setEnabled(not busy)
        self.note.setReadOnly(busy)
        if busy:
            self.status.setText("正在读取或同步证据；原始用户数据库和外部项目保持只读。")
        elif hasattr(self, "table") and self.table.currentRow() >= 0:
            self.show_selected()
        else:
            self.accept_button.setEnabled(False)
            self.reject_button.setEnabled(False)
            self.reopen_button.setEnabled(False)

    def _start(self, operation: str, payload: dict):
        if self.job is not None and self.job.isRunning():
            return
        self._set_busy(True)
        self.job = EvidenceJob(operation, payload, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(lambda: self._set_busy(False))
        self.job.start()

    def refresh(self):
        self._start("refresh", {"session_id": self.session_id.text().strip() or None})

    def sync(self):
        sid = self.session_id.text().strip()
        if not sid:
            QMessageBox.warning(self, "证据同步", "请填写 GrowthMentor 会话 ID。")
            return
        self._start("sync", {"operation": "sync", "session_id": sid})

    def review(self, action: str):
        card = self.selected_card()
        if card is None:
            QMessageBox.information(self, "证据审核", "请先选择一条证据。")
            return
        project_id = self.project.currentData()
        payload = {
            "operation": "review",
            "action": action,
            "evidence_id": card["evidence_id"],
            "expected_fingerprint": card["source_fingerprint"],
            "actor": self.actor.currentData(),
            "related_project_id": project_id,
            "note": self.note.text().strip(),
        }
        self._start("review", payload)

    def selected_card(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        evidence_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        return next((card for card in self.cards if card.get("evidence_id") == evidence_id), None)

    def show_selected(self):
        card = self.selected_card()
        if card is None:
            return
        self.current_id = card["evidence_id"]
        actor = card.get("actor_attribution", "unknown")
        self.actor.setCurrentIndex(max(0, self.actor.findData(actor)))
        project_id = card.get("related_project_id")
        self.project.setCurrentIndex(max(0, self.project.findData(project_id)))
        lines = [
            f"证据 ID：{card['evidence_id']}",
            f"来源类型：{SOURCE_LABELS.get(card['source_type'], card['source_type'])}",
            f"来源系统：{card['source_system']}",
            f"来源定位：{card['source_ref']}",
            f"来源指纹：{card['source_fingerprint']}",
            f"来源报告者：{card['reporter']}",
            f"来源验证状态：{card['verification_status']}",
            f"当前行为归属：{ACTOR_LABELS.get(actor, actor)}（依据：{card['attribution_basis']}）",
            f"审核状态：{STATUS_LABELS.get(card['review_status'], card['review_status'])}",
            "",
            card["title"],
            card["summary"],
            "",
            "边界：审核只确认来源记录和行为归属，不证明个人能力、天赋、贡献量或因果关系。",
        ]
        if card.get("versions"):
            lines.extend(["", "【来源版本】"])
            for version in card["versions"]:
                lines.append(f"{version.get('captured_at', '')} · {version.get('source_fingerprint', '')[:16]}")
        if card.get("review_history"):
            lines.extend(["", "【审核历史】"])
            for event in card["review_history"]:
                lines.append(
                    f"{event.get('created_at', '')} · {event.get('action', '')} · "
                    f"{event.get('previous_status', '')} → {event.get('new_status', '')} · "
                    f"{event.get('previous_actor', '')} → {event.get('new_actor', '')} · "
                    f"{event.get('note', '')}"
                )
        self.detail.setPlainText("\n".join(lines))
        self.accept_button.setEnabled(not self._busy and card["review_status"] != "accepted")
        self.reject_button.setEnabled(not self._busy and card["review_status"] != "rejected")
        self.reopen_button.setEnabled(not self._busy and card["review_status"] != "pending")

    def _done(self, result: dict):
        if result.get("kind") == "sync":
            self._load_projects()
        self.cards = result.get("cards", [])
        status = result.get("status", {})
        self.table.setRowCount(len(self.cards))
        for row, card in enumerate(self.cards):
            project_id = card.get("related_project_id") or "未关联"
            values = [
                SOURCE_LABELS.get(card.get("source_type"), card.get("source_type", "")),
                project_id,
                card.get("title", ""),
                ACTOR_LABELS.get(card.get("actor_attribution"), "未知"),
                STATUS_LABELS.get(card.get("review_status"), card.get("review_status", "")),
                card.get("source_timestamp") or "未知",
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, card.get("evidence_id"))
                self.table.setItem(row, col, cell)
        self.table.resizeColumnsToContents()
        last = status.get("last_sync") or {}
        self.summary.setText(
            f"证据 {status.get('total', 0)} 条 · 待审核 {status.get('pending', 0)} · "
            f"已确认 {status.get('accepted', 0)} · 已排除 {status.get('rejected', 0)} · "
            f"最近同步：{last.get('created_at', '尚未同步')}"
        )
        if result.get("kind") == "sync":
            sync_result = result.get("result", {})
            counts = sync_result.get("counts", {})
            self.status.setText(
                f"同步完成：读取 {counts.get('seen', 0)} 条，新建 {counts.get('inserted', 0)} 条，"
                f"更新 {counts.get('updated', 0)} 条，未变化 {counts.get('unchanged', 0)} 条。"
                f"来源状态：{sync_result.get('sources', {})}。"
            )
        elif result.get("kind") == "review":
            self.status.setText("审核记录已保存。证据来源数据库没有被修改。")
        else:
            self.status.setText("证据台账已刷新。待审核记录不会自动进入导师的个人认知上下文。")
        if self.cards:
            self.table.selectRow(0)
        else:
            self.current_id = None
            self.detail.clear()

    def _failed(self, error: str):
        self.status.setText("证据操作失败；请刷新后重试。")
        QMessageBox.warning(self, "证据桥接", error)
