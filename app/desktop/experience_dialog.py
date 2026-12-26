"""Single local entry point for capture, source review and follow-up."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QInputDialog,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from app.core.paths import get_data_dir
from app.desktop.workspace_sources import engine_path
from app.desktop.project_items_dialog import registered_projects
from app.memory.project_items import ITEMS
from app.memory.experience_review import history_candidates, INITIATION
from app.memory.experience_review import STRENGTHS, TRIALS, commit_review, decide, pending, report
from app.memory.workspace_records import entries, withdraw


def choice(options):
    combo = QComboBox()
    combo.addItems(options)
    return combo


class ExperienceDialog(QDialog):
    changed = Signal()

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.root = root
        self.data = get_data_dir(root=root)
        self.path = engine_path(root)
        self.previous = self.proposal = None
        self.records = []
        self.candidates = []
        self.setWindowTitle("快速记录 · 仅保存在本机")
        self.resize(660, 610)
        outer = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        page = QWidget()
        self.tabs.addTab(page, "记录")
        form = QFormLayout(page)
        self.context_note = QLabel()
        self.context_note.setWordWrap(True)
        form.addRow(self.context_note)
        self.inputs = {}
        for key, label, hint in (
            ("title", "标题 *", "用一句话记录这件事"),
            ("occurred_at", "实际发生日期", "YYYY-MM-DD，未知时留空"),
            ("context", "场景", "例如科研、产品或团队协作"),
            ("action", "本人行动", "具体做了什么，哪些由你完成"),
            ("result", "实际结果", "成果、返工、反馈或未达到的目标"),
        ):
            field = QLineEdit()
            field.setPlaceholderText(hint)
            self.inputs[key] = field
            form.addRow(label, field)
        association = QHBoxLayout()
        self.project = QComboBox()
        self.project.addItem("仅个人", "")
        for key, title in registered_projects(root).items():
            self.project.addItem(f"{title} · {key}", key)
        self.item = QComboBox()
        self.project.currentIndexChanged.connect(self.load_items)
        association.addWidget(self.project, 1)
        association.addWidget(self.item, 1)
        self.project.setToolTip("选择后，本人记录会同时显示在本机项目页，不发送到外部项目。")
        form.addRow("项目及事项", association)
        self.inputs["evidence_ref"] = QLineEdit()
        self.inputs["evidence_ref"].setPlaceholderText(
            "可选，填写原文位置或事件 ID，同一事件请用同一编号"
        )
        evidence = QHBoxLayout()
        evidence.addWidget(self.inputs["evidence_ref"], 1)
        pick = QPushButton("选原文")
        pick.setAutoDefault(False)
        pick.clicked.connect(self.pick_evidence)
        evidence.addWidget(pick)
        form.addRow("证据定位", evidence)
        for key, label, options in (
            ("strength", "待验证优势", ["", *STRENGTHS]),
            ("evidence", "证据方向", ["", "支持", "反例"]),
            ("trial", "实践类型", TRIALS),
            ("next_day", "次日还想做吗", ["", "愿意", "不愿意"]),
        ):
            self.inputs[key] = choice(options)
            if key == "evidence":
                line = QHBoxLayout()
                line.addWidget(self.inputs[key])
                line.addWidget(QLabel("行动方式"))
                self.inputs["initiation"] = choice(INITIATION)
                line.addWidget(self.inputs["initiation"])
                form.addRow(label, line)
            else:
                form.addRow(label, self.inputs[key])
        energy = QHBoxLayout()
        for key, label in (("before", "开始前"), ("after", "结束后")):
            energy.addWidget(QLabel(label))
            self.inputs[key] = choice(["", "1", "2", "3", "4", "5"])
            energy.addWidget(self.inputs[key], 1)
        form.addRow("精力 1 低至 5 高", energy)
        buttons = QHBoxLayout()
        self.save = QPushButton("保存本人记录")
        self.save.clicked.connect(self.submit)
        buttons.addWidget(self.save)
        reset = QPushButton("清空并新建")
        reset.clicked.connect(lambda: self.edit())
        buttons.addWidget(reset)
        form.addRow(buttons)
        self.lists = []
        self.previews = []
        for index, (title, action, remove) in enumerate(
            (("待审核", "填写本人贡献", "拒绝采纳"), ("已保存", "修改或补记", "撤回"))
        ):
            tab = QWidget()
            self.tabs.addTab(tab, title)
            layout = QVBoxLayout(tab)
            items = QListWidget()
            self.lists.append(items)
            layout.addWidget(items)
            preview = QPlainTextEdit()
            preview.setReadOnly(True)
            self.previews.append(preview)
            layout.addWidget(preview)
            items.currentRowChanged.connect(lambda row, i=index: self.preview(i, row))
            actions = QHBoxLayout()
            if index == 0:
                button = QPushButton("导入本机文件")
                button.clicked.connect(self.import_file)
                actions.addWidget(button)
                self.history = QPushButton("核对历史经历")
                self.history.setCheckable(True)
                self.history.clicked.connect(self.reload)
                actions.addWidget(self.history)
            for label, fn in ((action, self.edit), (remove, self.remove)):
                button = QPushButton(label)
                button.clicked.connect(
                    lambda checked=False, i=index, callback=fn: self.selected(i, callback)
                )
                actions.addWidget(button)
            layout.addLayout(actions)
        self.analysis = QPlainTextEdit()
        self.analysis.setReadOnly(True)
        analysis_tab = QWidget()
        analysis_layout = QVBoxLayout(analysis_tab)
        analysis_layout.addWidget(self.analysis)
        course_row = QHBoxLayout()
        self.course = choice(list(STRENGTHS))
        lookup = QPushButton("查阅课程原文")
        lookup.clicked.connect(self.lookup)
        course_row.addWidget(self.course)
        course_row.addWidget(lookup)
        analysis_layout.addLayout(course_row)
        self.tabs.addTab(analysis_tab, "优势验证")
        self.status = QLabel()
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        footer = QHBoxLayout()
        self.mentor = QPushButton("打开成长导师")
        self.mentor.clicked.connect(lambda: self.done(2))
        footer.addWidget(self.mentor)
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        outer.addLayout(footer)
        self.edit()
        self.reload()

    def pick_evidence(self):
        from app.desktop.workspace_actions import browse
        from app.desktop.workspace_query import Hit
        from app.desktop.local_job import run_local
        from app.ingestion.document_index import library_rows

        text, ok = QInputDialog.getText(self, "选择原文", "检索已识别的文档、附件及 Joplin 笔记")
        if not ok or not text.strip():
            return
        path = self.path
        try:
            rows = run_local(
                self,
                "查找原文",
                lambda: library_rows(path, needle=text.strip().casefold(), limit=101),
            )
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText("读取失败 · " + str(exc))
            return
        hits = [
            Hit(
                r["title"],
                "knowledge_data.library",
                r["status"],
                r["fields"]["content"] + "\n\n" + r["source_ref"],
            )
            for r in rows[:100]
        ]
        notes = ["仅展示前 100 条，请缩小搜索范围。"] if len(rows) > 100 else []
        browse(
            self,
            "核对引用 · OCR 结果请对照原件",
            hits,
            notes,
            select=lambda i: self.inputs["evidence_ref"].setText(rows[i]["source_ref"]),
        )

    def lookup(self):
        from app.desktop.workspace_actions import browse
        from app.desktop.workspace_query import search
        from app.desktop.local_job import run_local

        query = "深度解析" + self.course.currentText()
        root = self.root
        try:
            hits, notes = run_local(self, "读取本机课程", lambda: search(root, query, limit=2000))
        except (OSError, ValueError, KeyError) as exc:
            self.status.setText("课程读取失败 · " + str(exc))
            return
        browse(self, query, [h for h in hits if h.source == "书籍原文"], notes)

    def load_items(self):
        self.item.clear()
        self.item.addItem("不关联事项", "")
        project = self.project.currentData()
        if not project:
            return
        try:
            for entry in entries(self.path, ITEMS, project_id=project):
                self.item.addItem(
                    ITEMS[entry["kind"]][0] + " · " + entry["fields"]["title"], entry["entry_id"]
                )
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText("事项读取失败 · " + str(exc))

    def history_rows(self):
        from app.desktop.gm61_page_data import load_page

        return load_page(self.root, "growth.life_timeline")["sections"]["event"]["rows"]

    def review(self, values, proposal, reject=False):
        return commit_review(
            self.data,
            self.path,
            values,
            proposal,
            reject=reject,
            history_rows=self.history_rows() if proposal.get("history") else (),
        )

    def import_file(self):
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from app.ingestion.form_batch import stage_file

        path, _ = QFileDialog.getOpenFileName(
            self, "导入本机资料", "", "聊天记录或工作台表单 (*.json *.jsonl)"
        )
        if not path:
            return
        if (
            QMessageBox.question(
                self,
                "确认导入",
                "本机会保存所选文件的解析结果，可能包含完整聊天记录。仅明确归属本人的经历进入待审核列表。继续导入？",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            from app.desktop.local_job import run_local

            data = self.data
            created, count = run_local(self, "正在校验并导入", lambda: stage_file(Path(path), data))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            QMessageBox.warning(self, "未导入", str(exc))
            return
        self.history.setChecked(False)
        self.reload()
        if not self.status.text():
            note = "已导入" if created else "相同批次已存在"
            self.status.setText(
                f"{note} · 批次共 {count} 条候选。只有确认采纳后才会保存为本人自述。"
            )

    def reload(self):
        self.records = []
        self.candidates = []
        self.status.clear()
        try:
            self.records = entries(self.path, ["experience"])
            issues = []
            if self.history.isChecked():
                self.candidates = list(history_candidates(self.history_rows(), self.path))
                self.history.setText("返回导入记录")
            else:
                self.history.setText("核对历史经历")
                self.candidates = pending(self.data, self.path, issues=issues)
            if issues:
                self.status.setText(" · ".join(issues[:3]))
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText("部分记录读取失败 · " + str(exc))
        for i, rows in enumerate((self.candidates, self.records)):
            items = self.lists[i]
            items.clear()
            for r in rows:
                prefix = "多版本 · " if "reviewed_hashes" in r else ""
                items.addItem(prefix + r["quote"][:90] if i == 0 else r["fields"]["title"])
            self.previews[i].setPlainText("" if rows else "当前没有记录")
            if rows:
                items.setCurrentRow(0)
        self.tabs.setTabText(1, f"待审核 ({len(self.candidates)})")
        self.analysis.setPlainText(report(self.records))

    def preview(self, i, row):
        if row < 0:
            return
        if i == 0:
            item = self.candidates[row]
            text = f"待本人确认 · 聊天时间不代表发生时间\n{item['source_ref']}\n\n{item['quote']}"
            if item.get("history"):
                text = f"历史候选 · {item.get('date_hint', '')} · 日期需本人核对\n{item['source_ref']}\n{item['quote']}"
            if "reviewed_hashes" in item:
                prior = item["existing"] or "尚未采纳"
                text = (
                    f"同一编号存在多个版本。当前记录为 {prior}。本次选择适用于整组。\n版本 {item['source_hash'][:12]}\n"
                    + text
                )
        else:
            item = self.records[row]
            f = item["fields"]
            text = "\n".join(
                [
                    f["title"],
                    f["occurred_at"] or "日期未知",
                    f["context"],
                    f["action"],
                    f["result"],
                    "  ".join(filter(None, (f["strength"], f["evidence"], f.get("initiation")))),
                    f["trial"],
                    f"精力 {f['before'] or '未填'} → {f['after'] or '未填'}    次日意愿 {f['next_day'] or '未填'}",
                    f"本人自述 · 版本 {item['revision']} · {item['entry_id']}",
                    " · ".join(
                        filter(
                            None, (f.get("project_id"), f.get("item_title"), f.get("evidence_ref"))
                        )
                    ),
                    f.get("source_ref", ""),
                    f.get("quote", ""),
                ]
            )
        self.previews[i].setPlainText(text)

    def selected(self, i, callback):
        pos = self.lists[i].currentRow()
        if pos >= 0:
            if i == 0 and "reviewed_hashes" in self.candidates[pos]:
                message = (
                    "只采用所选版本，保存后替换该编号的当前内容，并保留旧版。"
                    if callback == self.edit
                    else "拒绝该编号下所有待审版本，已保存记录将保留。"
                )
                if (
                    QMessageBox.question(self, "确认版本选择", message)
                    != QMessageBox.StandardButton.Yes
                ):
                    return
            callback(
                proposal=self.candidates[pos] if i == 0 else None,
                previous=self.records[pos] if i == 1 else None,
            )

    def edit(self, proposal=None, previous=None):
        self.previous, self.proposal = previous, proposal
        data = previous["fields"] if previous else {}
        self.context_note.setText("本人自述 · 只有标题必填，实践和优势信息可稍后补记。")
        if proposal:
            data = {"title": proposal["quote"][:100]}
            self.context_note.setText("请核对来源和个人贡献。保存后按本人自述展示，原件保留。")
        pid = data.get("project_id", "")
        if pid and self.project.findData(pid) < 0:
            self.project.addItem("原项目 · " + pid, pid)
        self.project.setCurrentIndex(max(0, self.project.findData(pid)))
        self.load_items()
        link = data.get("item_id", "")
        if link and self.item.findData(link) < 0:
            self.item.addItem("原事项已不可读，请重新选择", link)
        self.item.setCurrentIndex(max(0, self.item.findData(link)))
        self.save.setText(
            "确认采纳并保存" if proposal else "保存修改" if previous else "保存本人记录"
        )
        for k, field in self.inputs.items():
            value = str(data.get(k) or "")
            if isinstance(field, QLineEdit):
                field.setText(value)
            else:
                field.setCurrentIndex(max(0, field.findText(value)))
        self.tabs.setCurrentIndex(0)

    def submit(self):
        values = dict(project_id=self.project.currentData(), item_id=self.item.currentData())
        for k, field in self.inputs.items():
            value = field.text() if isinstance(field, QLineEdit) else field.currentText()
            values[k] = (int(value) if value else None) if k in ("before", "after") else value
        if self.proposal:
            self.commit(lambda: self.review(values, self.proposal))
        else:
            self.commit(lambda: decide(self.path, values, previous=self.previous))

    def remove(self, proposal=None, previous=None):
        if (
            QMessageBox.question(
                self, "确认操作", "从当前列表移除这条记录？原始资料和操作历史会保留。"
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.commit(
            lambda: withdraw(self.path, previous)
            if previous
            else self.review({}, proposal, reject=True)
        )

    def commit(self, action):
        try:
            action()
        except (OSError, ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "未保存", str(exc))
            return
        self.edit()
        self.reload()
        if not self.status.text():
            self.status.setText("已在本机更新。可在已保存和优势验证中复查。")
        self.changed.emit()
