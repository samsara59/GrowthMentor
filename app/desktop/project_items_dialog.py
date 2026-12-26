"""Shared editor for the five project planning views."""

import sqlite3

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from app.desktop.workspace_sources import engine_path, scan
from app.memory.workspace_records import entries, withdraw
from app.memory.project_items import ITEMS, save_item, overdue


def registered_projects(root):
    data = scan(root, display=True, kinds={"project"})
    rows = data["entities"].get("project", {}).get("rows", [])
    return {r["project_id"]: r["title"] for r in rows if r.get("project_id")}


class ProjectItemsDialog(QDialog):
    def __init__(self, root, page, pid=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("管理项目事项")
        self.resize(760, 520)
        self.path = engine_path(root)
        self.projects = registered_projects(root)
        outer = QVBoxLayout(self)
        header = QHBoxLayout()
        self.project = QComboBox()
        for key, title in self.projects.items():
            self.project.addItem(f"{title} · {key}", key)
        if pid in self.projects:
            self.project.setCurrentIndex(self.project.findData(pid))
        self.kind = QComboBox()
        for key, (title, route, _) in ITEMS.items():
            self.kind.addItem(title, key)
        self.kind.setCurrentIndex(
            next((i for i, (_, route, _) in enumerate(ITEMS.values()) if route == page), 0)
        )
        header.addWidget(self.project, 2)
        header.addWidget(self.kind, 1)
        outer.addLayout(header)
        row = QHBoxLayout()
        self.items = QListWidget()
        row.addWidget(self.items, 1)
        form = QFormLayout()
        row.addLayout(form, 2)
        outer.addLayout(row)
        self.inputs = {}
        for key, label in (
            ("title", "标题 *"),
            ("owner", "负责人"),
            ("due_date", "截止日期"),
            ("reference", "依据或位置"),
            ("status", "状态"),
            ("description", "详细说明"),
        ):
            field = (
                QPlainTextEdit()
                if key == "description"
                else QComboBox()
                if key == "status"
                else QLineEdit()
            )
            form.addRow(label, field)
            self.inputs[key] = field
        self.inputs["due_date"].setPlaceholderText("YYYY-MM-DD，可留空")
        self.links = QLabel()
        self.links.setWordWrap(True)
        outer.addWidget(self.links)
        self.note = QLabel()
        outer.addWidget(self.note)
        buttons = QHBoxLayout()
        self.save = QPushButton("保存")
        self.save.clicked.connect(self.submit)
        self.remove = QPushButton("撤回")
        self.remove.clicked.connect(self.retract)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        for button in (self.save, self.remove, close):
            buttons.addWidget(button)
        outer.addLayout(buttons)
        self.project.currentIndexChanged.connect(self.reload)
        self.kind.currentIndexChanged.connect(self.reload)
        self.items.currentRowChanged.connect(self.select)
        self.reload()

    def reload(self):
        key = self.kind.currentData()
        pid = self.project.currentData()
        self.items.clear()
        self.inputs["status"].clear()
        self.inputs["status"].addItems(ITEMS[key][2])
        self.note.setText("请先注册项目。" if not pid else "仅管理本机项目事项，不触发自动执行。")
        self.save.setEnabled(bool(pid))
        self.records = []
        self.linked = []
        try:
            self.records = entries(self.path, [key], project_id=pid) if pid else []
            self.linked = entries(self.path, ["experience"], project_id=pid) if pid else []
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.note.setText("读取失败 · " + str(exc))
            self.save.setEnabled(False)
        self.items.addItem("＋ 新建" + ITEMS[key][0])
        for r in self.records:
            f = r["fields"]
            self.items.addItem(
                ("已逾期 · " if overdue(r) else "") + f["status"] + " · " + f["title"]
            )
        self.items.setCurrentRow(0)

    def select(self, index):
        self.selected = self.records[index - 1] if index > 0 else None
        self.remove.setEnabled(bool(self.selected))
        linked = [
            r["fields"]["title"]
            for r in self.linked
            if self.selected and r["fields"].get("item_id") == self.selected["entry_id"]
        ]
        self.links.setText(("关联经历 · " + "、".join(linked[:4])) if linked else "")
        fields = (self.selected or {}).get("fields", {})
        for k, w in self.inputs.items():
            if k == "description":
                w.setPlainText(fields.get(k, ""))
            elif k == "status":
                w.setCurrentIndex(max(0, w.findText(fields.get(k, ""))))
            else:
                w.setText(fields.get(k, ""))

    def submit(self):
        values = {"project_id": self.project.currentData()}
        for k, w in self.inputs.items():
            values[k] = (
                w.toPlainText()
                if k == "description"
                else w.currentText()
                if k == "status"
                else w.text()
            )
        try:
            key = save_item(
                self.path, self.projects, self.kind.currentData(), values, self.selected
            )
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.note.setText("保存失败 · " + str(exc))
            return
        self.reload()
        self.items.setCurrentRow(
            next((i for i, r in enumerate(self.records, 1) if r["entry_id"] == key), 0)
        )
        self.note.setText("已保存到当前项目。")

    def retract(self):
        if (
            self.selected
            and QMessageBox.question(self, "撤回", "撤回所选事项并保留历史版本？")
            == QMessageBox.StandardButton.Yes
        ):
            try:
                withdraw(self.path, self.selected)
                self.reload()
            except (OSError, ValueError, sqlite3.Error) as exc:
                self.note.setText("撤回失败 · " + str(exc))
