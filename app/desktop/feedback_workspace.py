"""Three-domain feedback UI. UI delegates all persistence to FeedbackRepository."""
from __future__ import annotations
from app.desktop.workspace_sources import engine_path as feedback_database_path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView, QInputDialog, QMessageBox)
from growthmentor.domain.feedback import ErrorRecord, ReflectionRecord
from growthmentor.infrastructure.storage.feedback_repository import FeedbackRepository

DOMAIN_LABELS = {"personal": "个人成长", "project": "实践项目", "skill": "Skill 能力"}


class FeedbackWorkspacePanel(QWidget):
    def __init__(self, domain_type: str | None = None, parent=None, *, domain_id=None):
        super().__init__(parent)
        if domain_type is not None and domain_type not in DOMAIN_LABELS:
            raise ValueError("invalid domain_type")
        self.domain_type = domain_type
        self.domain_id = domain_id
        self.repo = FeedbackRepository(feedback_database_path())
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)
        self.heading = QLabel((DOMAIN_LABELS.get(domain_type, "跨域") + " · 错题与反思") if domain_type else "跨域错题与反思")
        if domain_id:
            self.heading.setText(self.heading.text() + " · " + domain_id)
        self.heading.setObjectName("pageTitle")
        root.addWidget(self.heading)
        self.notice = QLabel("错误和反思保留业务域归属；RSI 与其他页面通过 ID 引用，不复制记录。模型生成的根因和经验均保持候选状态，直到有独立证据验证。")
        self.notice.setWordWrap(True)
        self.notice.setObjectName("mutedText")
        root.addWidget(self.notice)
        actions = QHBoxLayout()
        self.add_error_button = QPushButton("＋ 记录错题")
        self.add_reflection_button = QPushButton("＋ 新建反思")
        self.refresh_button = QPushButton("刷新")
        self.add_error_button.clicked.connect(self.add_error)
        self.add_reflection_button.clicked.connect(self.add_reflection)
        self.refresh_button.clicked.connect(self.refresh)
        actions.addWidget(self.add_error_button)
        actions.addWidget(self.add_reflection_button)
        actions.addStretch(1)
        actions.addWidget(self.refresh_button)
        root.addLayout(actions)
        self.tabs = QTabWidget()
        self.errors = self._table(["记录 ID", "领域", "对象 ID", "标题", "类别", "严重性", "状态", "时间"])
        self.reflections = self._table(["记录 ID", "领域", "对象 ID", "标题", "类型", "经验候选", "下一步", "时间"])

        self.errors_page, self.error_empty = self._page(
            self.errors,
            "当前业务域还没有错题记录。\n"
            "可以先记录一次真实偏差；后续自动采集接入后，Agent 和 Skill 的失败轨迹也会进入对应错题本。",
        )
        self.reflections_page, self.reflection_empty = self._page(
            self.reflections,
            "当前业务域还没有反思记录。\n"
            "新建反思时请区分观察事实、原因假设、经验候选和下一步行动。",
        )
        self.tabs.addTab(self.errors_page, "错题本")
        self.tabs.addTab(self.reflections_page, "反思中心")
        root.addWidget(self.tabs, 1)
        self.refresh()

    @staticmethod
    def _page(table, text):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        empty = QLabel(text)
        empty.setObjectName("feedbackEmptyState")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setWordWrap(True)
        layout.addWidget(empty, 1)
        layout.addWidget(table, 1)
        table.hide()
        return page, empty

    @staticmethod
    def _table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _domain(self):
        if self.domain_type:
            return self.domain_type
        label, ok = QInputDialog.getItem(self, "选择业务域", "这条记录属于：", list(DOMAIN_LABELS.values()), 0, False)
        if not ok:
            return None
        return next(k for k, v in DOMAIN_LABELS.items() if v == label)

    def _subject(self, caption, title_label):
        domain = self._domain()
        if not domain:
            return
        domain_id = self.domain_id
        if domain_id is None:
            domain_id, ok = QInputDialog.getText(self, caption, "对象 ID（个人填 user；项目填项目 ID；Skill 填 skill_id）：")
            if not ok or not domain_id.strip():
                return
        title, ok = QInputDialog.getText(self, caption, title_label)
        if ok and title.strip():
            return domain, domain_id.strip(), title.strip()

    def _save(self, record):
        try:
            if self.domain_id is not None and (record.domain_type, record.domain_id) != (self.domain_type, self.domain_id):
                raise ValueError("记录归属与当前筛选不一致，请重新选择项目。")
            if not self.repo.db_path.is_file():
                raise FileNotFoundError("主数据库不存在，请先核对数据目录。")
            self.repo.ensure_schema()
            if isinstance(record, ErrorRecord):
                record_id, label = self.repo.add_error(record), "错题记录"
            else:
                record_id, label = self.repo.add_reflection(record), "反思记录"
            QMessageBox.information(self, "已保存", f"{label}已保存：{record_id}")
            self.refresh()
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"{type(exc).__name__}: {exc}")

    def add_error(self):
        subject = self._subject("记录错题", "错误标题：")
        if not subject:
            return
        category, ok = QInputDialog.getItem(self, "错误分类", "错误类别：", ["execution", "planning", "tool", "evidence", "quality", "permission", "format", "timeout", "regression", "other"], 0, False)
        if not ok:
            return
        detail, ok = QInputDialog.getMultiLineText(self, "错误证据", "实际情况 / 错误描述：")
        if ok:
            self._save(ErrorRecord(*subject, error_category=category, error_description=detail))

    def add_reflection(self):
        subject = self._subject("新建反思", "反思标题：")
        if not subject:
            return
        answers = {}
        for field, caption, prompt in (
            ("observation", "观察事实", "发生了什么？请先记录可观察事实："),
            ("why_hypothesis", "原因假设", "可能原因（候选，不代表已验证事实）："),
            ("lessons_candidate", "经验候选", "得到什么经验？"),
            ("next_actions", "下一步行动", "下一步行动："),
        ):
            answer, ok = QInputDialog.getMultiLineText(self, caption, prompt)
            if not ok:
                return
            answers[field] = answer
        self._save(ReflectionRecord(*subject, **answers))

    @staticmethod
    def _populate(table, empty, rows, columns):
        table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            for col, key in enumerate(columns):
                value = DOMAIN_LABELS[item[key]] if key == "domain_type" else item[key]
                table.setItem(row, col, QTableWidgetItem(str(value or "")))
        table.setVisible(bool(rows))
        empty.setVisible(not rows)

    def _display(self, errors=(), reflections=()):
        self._populate(self.errors, self.error_empty, errors, (
            "error_id", "domain_type", "domain_id", "title", "error_category", "severity", "status", "created_at",
        ))
        self._populate(self.reflections, self.reflection_empty, reflections, (
            "reflection_id", "domain_type", "domain_id", "title", "reflection_type", "lessons_candidate", "next_actions", "created_at",
        ))

    def refresh(self):
        try:
            if not self.repo.db_path.exists():
                self.notice.setText(f"主数据库不存在：{self.repo.db_path}。当前只显示空状态，不创建第二个数据库。")
                self._display()
                return
            errors = self.repo.list_errors(self.domain_type, domain_id=self.domain_id)
            reflections = self.repo.list_reflections(self.domain_type, domain_id=self.domain_id)
            self._display(errors, reflections)
            self.notice.setText(f"当前显示 {len(errors)} 条错题、{len(reflections)} 条反思。记录按业务域归属，底层共用主数据库中的统一记录表。")
        except Exception as exc:
            self.notice.setText(f"读取失败：{type(exc).__name__}: {exc}")
            self._display()
