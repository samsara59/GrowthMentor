"""Explicit local scheduling shared by the three workspaces."""

import json
import sqlite3

from PySide6.QtCore import QTimer, QDateTime
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from app.desktop.project_items_dialog import registered_projects
from app.desktop.workspace_sources import engine_path
from app.memory import skill_jobs as jobs
from app.memory.workspace_records import entries


class JobsDialog(QDialog):
    def __init__(self, root, parent=None, *, pid=None):
        super().__init__(parent)
        self.path = engine_path(root)
        self.root = root
        self.projects = registered_projects(root)
        self.resize(800, 670)
        self.setWindowTitle("本机工作流与调度")
        box = QVBoxLayout(self)
        info = QLabel(
            "仅处理手动输入的 JSON。每步填写操作、来源字段、目标字段。支持 trim、lines、unique、count、join、rename、select。"
        )
        info.setWordWrap(True)
        box.addWidget(info)
        form = QFormLayout()
        box.addLayout(form)
        self.project = QComboBox()
        for k, v in self.projects.items():
            self.project.addItem(f"{v} · {k}", k)
        if pid in self.projects:
            self.project.setCurrentIndex(self.project.findData(pid))
        form.addRow("项目", self.project)
        self.role = QLineEdit("资料整理员")
        form.addRow("本机角色", self.role)
        self.draft = QComboBox()
        self.draft.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for r in entries(self.path, ["skill"]):
            f = r["fields"]
            if not f["permissions"]:
                self.draft.addItem(f["title"] + " · " + f["version"], r)
        self.draft.setPlaceholderText("请在 Skill 工坊保存无额外权限的草稿")
        form.addRow("草稿", self.draft)

        def editor(label, text):
            widget = QPlainTextEdit(text)
            widget.setMaximumHeight(64)
            form.addRow(label, widget)
            return widget

        self.steps = editor(
            "流程步骤",
            '[["lines","text","items"],["unique","items","items"],["select","items","items"]]',
        )
        self.cases = editor(
            "验收样例", '[{"input":{"text":"甲\\n甲"},"expected":{"items":["甲"]}}]'
        )
        self.holdout = editor("独立验收", '[{"input":{"text":" 乙 "},"expected":{"items":["乙"]}}]')
        self.buttons(box, [("保存并评测", "prepare")])
        self.flow = QComboBox()
        box.addWidget(self.flow)
        self.details = QPlainTextEdit(readOnly=True)
        box.addWidget(self.details)
        self.buttons(
            box,
            [
                ("逐版审批启用", "authorize"),
                ("撤销授权", "revoke"),
                ("复测并自动回退", "monitor"),
                ("回滚或暂停", "rollback"),
            ],
        )
        self.payload = QPlainTextEdit('{"text":"整理资料\\n复盘\\n整理资料"}')
        self.payload.setMaximumHeight(55)
        box.addWidget(self.payload)
        row = QHBoxLayout()
        self.due = QDateTimeEdit(QDateTime.currentDateTime())
        self.due.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        row.addWidget(self.due)
        self.auto = QCheckBox("窗口打开期间每 5 秒执行此项目的一项到期任务")
        row.addWidget(self.auto)
        box.addLayout(row)
        self.job = QComboBox()
        box.addWidget(self.job)
        self.buttons(
            box,
            [
                ("按上方时间入队", "enqueue"),
                ("执行最早到期任务", "run"),
                ("取消所选任务", "cancel"),
            ],
        )
        self.output = QPlainTextEdit(readOnly=True)
        box.addWidget(self.output)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(
            lambda: self.act("run")
            if self.isVisible() and QApplication.activeModalWidget() in (None, self)
            else None
        )
        self.auto.toggled.connect(lambda on: self.timer.start() if on else self.timer.stop())
        self.finished.connect(lambda: self.timer.stop())
        self.project.currentIndexChanged.connect(self.reload)
        self.flow.currentIndexChanged.connect(self.show_selection)
        self.job.currentIndexChanged.connect(self.show_selection)
        self.reload()

    def buttons(self, box, items):
        row = QHBoxLayout()
        for name, cmd in items:
            btn = QPushButton(name)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda checked=False, c=cmd: self.act(c))
            row.addWidget(btn)
        box.addLayout(row)

    def reload(self, *_, key=None):
        pid = self.project.currentData()
        if _:
            self.auto.setChecked(False)
        for widget, kind in ((self.flow, jobs.FLOW), (self.job, jobs.JOB)):
            prev = (widget.currentData() or {}).get("entry_id")
            widget.clear()
            if not pid:
                continue
            for r in entries(self.path, [kind], project_id=pid):
                f = r["fields"]
                widget.addItem(f"{f['status']} · {f['title']} · {r['entry_id'][-8:]}", r)
            ids = [widget.itemData(i)["entry_id"] for i in range(widget.count())]
            selected = key if key in ids else prev
            if selected in ids:
                widget.setCurrentIndex(ids.index(selected))
        self.show_selection()

    def show_selection(self):
        for combo, area in ((self.flow, self.details), (self.job, self.output)):
            row = combo.currentData()
            if row is None:
                area.clear()
                continue
            f = row["fields"]
            if combo is self.job:
                due = (
                    QDateTime.fromSecsSinceEpoch(f["due"]).toString("yyyy-MM-dd HH:mm:ss")
                    if f["due"]
                    else "立即"
                )
                header = f"计划时间 {due} · {f['status']} · 流程 {f['flow'][-8:]}"
                detail = f.get("result", f.get("reason", f["payload"]))
            else:
                header = f"角色 {f['role']} · 项目 {f['project_id']} · 开发样例 {f['passed']} 组 · 独立验收 {len(f['holdout'])} 组"
                detail = {
                    k: f[k]
                    for k in ("steps", "cases", "holdout", "reason", "approved_at", "restored_at")
                    if k in f
                }
            area.setPlainText(header + "\n" + json.dumps(detail, ensure_ascii=False, indent=2))

    def act(self, cmd):
        pid = self.project.currentData()
        flow = self.flow.currentData()
        key = None
        try:
            if not pid or (
                cmd not in ("cancel", "revoke") and pid not in registered_projects(self.root)
            ):
                raise ValueError("项目已不可用，请重新核对项目。")
            if cmd == "prepare":
                key = jobs.prepare(
                    self.path,
                    self.projects,
                    pid,
                    self.role.text(),
                    self.draft.currentData(),
                    json.loads(self.steps.toPlainText()),
                    json.loads(self.cases.toPlainText()),
                    json.loads(self.holdout.toPlainText()),
                )
            elif cmd == "run":
                key = jobs.run_due(self.path, pid)
                if key is None:
                    return
            elif cmd == "cancel":
                if self.job.currentData():
                    jobs.cancel(self.path, self.job.currentData())
            elif not flow:
                raise ValueError("请先保存并评测流程。")
            elif cmd == "authorize":
                if (
                    QMessageBox.question(
                        self,
                        "确认启用",
                        f"启用所选版本 {self.flow.currentText()}？同角色、同项目、同草稿的旧版本将被替换。",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    == QMessageBox.Yes
                ):
                    jobs.authorize(self.path, flow, confirmed=True)
            elif cmd in ("monitor", "rollback"):
                if (
                    cmd == "monitor"
                    or QMessageBox.question(
                        self,
                        "确认回滚",
                        "回到上一个仍获授权且复测通过的版本？没有可用版本将暂停流程。",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    == QMessageBox.Yes
                ):
                    key = jobs.monitor(self.path, flow, rollback=cmd == "rollback")
            elif cmd == "revoke":
                jobs.revoke(self.path, flow)
            elif cmd == "enqueue":
                key = jobs.enqueue(
                    self.path,
                    flow,
                    json.loads(self.payload.toPlainText()),
                    due=self.due.dateTime().toSecsSinceEpoch(),
                )
            self.reload(key=key)
        except (OSError, ValueError, sqlite3.Error, RecursionError) as exc:
            self.auto.setChecked(False)
            QMessageBox.warning(self, "本机流程", str(exc))
