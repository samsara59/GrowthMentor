"""Deliberate local draft authoring. No private workspace text is prefilled."""

import sqlite3
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QLabel,
    QPushButton,
    QCheckBox,
    QLineEdit,
    QFormLayout,
    QHBoxLayout,
    QVBoxLayout,
    QPlainTextEdit,
    QMessageBox,
    QFileDialog,
)

from app.desktop.workspace_sources import engine_path
from app.memory import content_drafts as posts
from app.memory.workspace_records import entries


class ContentDialog(QDialog):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.setWindowTitle("内容草稿 · 仅本机")
        self.resize(900, 590)
        self.path = engine_path(root)
        outer = QVBoxLayout(self)
        form = QFormLayout()
        outer.addLayout(form)
        self.selector = QComboBox()
        form.addRow("已保存版本", self.selector)
        self.channel = QComboBox()
        self.channel.addItems(posts.CHANNELS)
        form.addRow("渠道", self.channel)
        self.title = QLineEdit()
        self.ref = QLineEdit()
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("用空格分隔")
        self.ref.setPlaceholderText("仅填写可公开的原文出处或本人原创说明")
        form.addRow("标题", self.title)
        form.addRow("出处", self.ref)
        form.addRow("话题", self.tags)
        row = QHBoxLayout()
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("在这里撰写正文。请先去除隐私信息。")
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        row.addWidget(self.body)
        row.addWidget(self.preview)
        outer.addLayout(row)
        self.public = QCheckBox("已核对出处和使用权限，确认本版材料可公开")
        outer.addWidget(self.public)
        self.safety = QLabel()
        outer.addWidget(self.safety)
        self.note = QLabel("只生成本机文件，未连接外部发布服务。")
        self.note.setWordWrap(True)
        outer.addWidget(self.note)
        actions = QHBoxLayout()
        for title, command in [
            ("保存草稿", "save"),
            ("确认本版本", "approve"),
            ("导出 Markdown", "export"),
        ]:
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, k=command: self.execute(k))
            actions.addWidget(button)
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        outer.addLayout(actions)
        self.previous = None
        self.baseline = None
        self.selector.currentIndexChanged.connect(self.load)
        for field in [self.title, self.ref, self.tags, self.body]:
            field.textChanged.connect(self.render)
        self.channel.currentIndexChanged.connect(self.render)
        self.public.toggled.connect(self.render)
        self.reload()

    def values(self):
        return dict(
            title=self.title.text(),
            reference=self.ref.text(),
            tags=self.tags.text(),
            body=self.body.toPlainText(),
            public=self.public.isChecked(),
            channel=self.channel.currentText(),
        )

    def render(self):
        values = self.values()
        self.preview.setPlainText(posts.format_post(values))
        issues = posts.check(values)
        self.safety.setText(" · ".join(issues) or "基本检查通过，仍需人工核对隐私和版权。")

    def discard(self):
        if self.baseline is None or self.values() == self.baseline:
            return True
        return (
            QMessageBox.question(self, "放弃未保存修改", "确认放弃当前未保存内容？")
            == QMessageBox.StandardButton.Yes
        )

    def reject(self):
        if self.discard():
            super().reject()

    def reload(self, key=None):
        try:
            self.records = entries(self.path, [posts.DRAFT])
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.note.setText(str(exc))
            return
        self.baseline = None
        self.selector.blockSignals(True)
        self.selector.clear()
        self.selector.addItem("＋ 新建草稿")
        for record in self.records:
            f = record["fields"]
            self.selector.addItem(
                f"{f['channel']} · {f['title']} · v{record['revision']} · {f['status']}",
                record["entry_id"],
            )
        self.selector.setCurrentIndex(max(0, self.selector.findData(key)))
        self.selector.blockSignals(False)
        self.load(self.selector.currentIndex())

    def load(self, index):
        if not self.discard():
            self.selector.blockSignals(True)
            self.selector.setCurrentIndex(
                self.selector.findData(self.previous["entry_id"]) if self.previous else 0
            )
            self.selector.blockSignals(False)
            return
        self.previous = self.records[index - 1] if index > 0 else None
        f = (self.previous or {}).get("fields", {})
        self.title.setText(f.get("title", ""))
        self.ref.setText(f.get("reference", ""))
        self.tags.setText(f.get("tags", ""))
        self.body.setPlainText(f.get("body", ""))
        self.channel.setCurrentText(f.get("channel", posts.CHANNELS[0]))
        self.public.setChecked(f.get("public", False))
        self.baseline = self.values()
        self.render()

    def execute(self, command):
        try:
            if command == "save":
                key = posts.save(self.path, self.values(), self.previous)
                self.reload(key)
                self.note.setText("本机草稿已保存。")
                return
            if not self.previous or self.values() != self.baseline:
                raise ValueError("请先保存本版内容。")
            if command == "approve":
                if (
                    QMessageBox.question(
                        self,
                        "确认本机导出",
                        self.selector.currentText() + "\n确认已逐字核对右侧预览？",
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                self.reload(posts.approve(self.path, self.previous, confirmed=True))
                self.note.setText("已确认，修改内容或渠道后需要重新核对。")
            else:
                folder = QFileDialog.getExistingDirectory(self, "选择本机导出目录")
                if folder:
                    self.note.setText(
                        "仅导出到本机 · " + str(posts.export(self.path, self.previous, folder))
                    )
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.note.setText("操作未完成 · " + str(exc))
