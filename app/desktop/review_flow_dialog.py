"""Local project review entry point shared by Projects, Skills, Autonomy and RSI."""

import sqlite3

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QVBoxLayout,
    QComboBox,
    QLineEdit,
    QCheckBox,
    QPushButton,
    QLabel,
    QPlainTextEdit,
    QMessageBox,
    QInputDialog,
)
from app.desktop.project_items_dialog import registered_projects
from app.desktop.workspace_sources import engine_path
from app.memory import review_flow as flow
from app.memory.workspace_records import entries


class ReviewDialog(QDialog):
    def __init__(self, root, parent=None, *, pid=None):
        super().__init__(parent)
        self.resize(760, 540)
        self.setWindowTitle("项目复盘 · 本机只读流程")
        self.path = engine_path(root)
        self.projects = registered_projects(root)
        outer = QVBoxLayout(self)
        note = QLabel(
            "读取指定项目的事项，整理成带来源的复盘草稿。仅使用内置规则，不运行外部代码或调用模型。"
        )
        note.setWordWrap(True)
        outer.addWidget(note)
        form = QFormLayout()
        outer.addLayout(form)
        self.project = QComboBox()
        for key, name in self.projects.items():
            self.project.addItem(f"{name} · {key}", key)
        if pid in self.projects:
            self.project.setCurrentIndex(self.project.findData(pid))
        form.addRow("项目", self.project)
        self.name = QLineEdit("项目复盘员")
        form.addRow("本机角色", self.name)
        row = QHBoxLayout()
        self.allowed = {}
        for kind in flow.SOURCES:
            box = QCheckBox(flow.ITEMS[kind][0])
            box.setChecked(True)
            row.addWidget(box)
            self.allowed[kind] = box
        create = QPushButton("保存并离线评测")
        create.clicked.connect(lambda: self.execute("evaluate"))
        row.addWidget(create)
        form.addRow("读取范围", row)
        self.versions = QComboBox()
        form.addRow("已评测版本", self.versions)
        buttons = QHBoxLayout()
        for label, action in [
            ("授权所选版本", "enable"),
            ("撤销授权", "disable"),
            ("生成复盘", "run"),
        ]:
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, k=action: self.execute(k))
            buttons.addWidget(button)
        form.addRow(buttons)
        self.runs = QComboBox()
        form.addRow("项目复盘记录", self.runs)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        outer.addWidget(self.preview)
        self.status = QLabel()
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        actions = QHBoxLayout()
        for label, action in [("验收并存入交付物", "accept"), ("退回", "reject")]:
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, k=action: self.execute(k))
            actions.addWidget(button)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        outer.addLayout(actions)
        self.project.currentIndexChanged.connect(lambda: self.reload())
        self.runs.currentIndexChanged.connect(self.render)
        self.versions.currentIndexChanged.connect(self.render)
        self.reload()

    def reload(self, key=None, rid=None):
        self.records = {}
        self.runs.clear()
        self.versions.clear()
        pid = self.project.currentData()
        if not pid:
            self.status.setText("请先注册项目。")
            return
        try:
            records = entries(
                self.path,
                ["workflow", "agent_skill_grant", "workflow_run", "evaluation"],
                project_id=pid,
            )
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText(str(exc))
            return
        self.records = {r["entry_id"]: r["fields"] for r in records}
        for entry, f in self.records.items():
            if entry.startswith("flow:"):
                grant = self.records.get("grant:" + f["agent_id"], {})
                live = grant.get("allowed") and grant.get("flow") == entry
                desc = "、".join(flow.ITEMS[k][0] for k in f["kinds"])
                self.versions.addItem(
                    f"{'已授权' if live else '未授权'} · {f['operator']} · {desc} · {entry[-8:]}",
                    entry,
                )
            if entry.startswith("review:"):
                self.runs.addItem(f"{f['status']} · {f['title']} · {entry[-8:]}", entry)
        for widget, target in [(self.versions, key), (self.runs, rid)]:
            if target and widget.findData(target) >= 0:
                widget.setCurrentIndex(widget.findData(target))
        self.render()

    def render(self):
        key = self.versions.currentData()
        r = self.records.get(self.runs.currentData(), {})
        lines = []
        if key:
            result = self.records.get("evaluation:" + key, {})
            gate = result.get("gate", {})
            lines.append(
                f"版本 {key[-8:]} · 离线评测 {result.get('status', '缺失')} · 用例 {gate.get('sample_count', 0)} 个"
            )
        if r:
            lines.extend(
                [
                    "",
                    f"复盘所用版本 {r['flow'][-8:]} · {r['status']}",
                    " → ".join(r["trace"]),
                    r["description"],
                    r.get("feedback", ""),
                ]
            )
        self.preview.setPlainText("\n".join(lines))

    def execute(self, action):
        key = self.versions.currentData()
        rid = self.runs.currentData()
        try:
            message = "操作完成"
            if action == "evaluate":
                key = flow.evaluate(
                    self.path,
                    self.projects,
                    self.project.currentData(),
                    self.name.text(),
                    [k for k, box in self.allowed.items() if box.isChecked()],
                )
                message = "已保存该读取范围，评测结果见下方。"
            elif action in {"enable", "disable"}:
                if not key:
                    raise ValueError("请选择已评测版本。")
                text = (
                    "授权此版本并替换该角色的原授权" if action == "enable" else "撤销所选版本的授权"
                )
                if (
                    QMessageBox.question(
                        self,
                        "确认授权变更",
                        f"{text}？\n{self.project.currentText()}\n{self.versions.currentText()}",
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                flow.authorize(self.path, key, action == "enable", confirmed=True)
            elif action == "run":
                rid = flow.run(self.path, key)
                message = "已读取复盘结果，同一来源版本复用已有记录。"
            else:
                if not rid:
                    raise ValueError("请先选择复盘记录。")
                comment, ok = QInputDialog.getText(self, "验收意见", self.runs.currentText())
                if not ok:
                    return
                flow.review(self.path, rid, action == "accept", comment)
            self.reload(key, rid)
            self.status.setText(message)
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText("操作未完成 · " + str(exc))
