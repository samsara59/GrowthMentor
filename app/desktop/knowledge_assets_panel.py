"""Knowledge assets workspace, including read-only Joplin export preview."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QAbstractItemView,
)

from app.desktop.desktop_v2_widgets import SectionCard, StatusLine
from app.desktop.visual_workspaces import CodeModelDiagram, status_pill
from app.desktop.joplin_preview import human_size, read_markdown_preview, scan_markdown_tree


class JoplinScanJob(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, root: str, parent=None):
        super().__init__(parent)
        self.root = root

    def run(self):
        try:
            self.completed.emit(scan_markdown_tree(self.root))
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class JoplinImportPanel(QWidget):
    """Read-only scan followed by a separate, explicit local import."""

    DISPLAY_LIMIT = 1500

    def __init__(self, parent=None):
        super().__init__(parent)
        self.report = None
        self.records = []
        self.scan_job = None

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)

        intro = QFrame()
        intro.setObjectName("noticePanel")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(16, 13, 16, 13)
        title = QLabel("Joplin 导入中心")
        title.setObjectName("sectionTitle")
        detail = QLabel(
            "选择 Joplin 导出的 Markdown 文件夹。扫描阶段只读取文件系统元数据；"
            "不会一次性读取整个目录，不连接 Joplin 数据库，也不会写入 GrowthMentor 数据库。"
        )
        detail.setObjectName("mutedText")
        detail.setWordWrap(True)
        intro_layout.addWidget(title)
        intro_layout.addWidget(detail)
        root.addWidget(intro)

        source_row = QHBoxLayout()
        self.folder_path = QLineEdit()
        self.folder_path.setObjectName("joplinFolderPath")
        self.folder_path.setPlaceholderText("选择 Joplin 导出的 Markdown 文件夹")
        self.folder_path.setReadOnly(True)
        self.choose_button = QPushButton("选择文件夹")
        self.choose_button.setObjectName("secondaryButton")
        self.choose_button.clicked.connect(self.choose_folder)
        self.scan_button = QPushButton("只读扫描 / Dry-run")
        self.scan_button.setObjectName("primaryButton")
        self.scan_button.clicked.connect(self.scan_folder)
        source_row.addWidget(self.folder_path, 1)
        source_row.addWidget(self.choose_button)
        source_row.addWidget(self.scan_button)
        root.addLayout(source_row)

        self.scan_status = QLabel("尚未扫描。建议选择 Joplin 导出的 Markdown 文件夹，而不是直接选择 Joplin 数据库文件。")
        self.scan_status.setObjectName("dashboardFootnote")
        self.scan_status.setWordWrap(True)
        root.addWidget(self.scan_status)

        self.summary_card = SectionCard("扫描摘要", "Dry-run 只盘点，不导入")
        summary_grid = QGridLayout()
        summary_grid.setHorizontalSpacing(10)
        summary_grid.setVerticalSpacing(8)
        self.summary_markdown = QLabel("—")
        self.summary_other = QLabel("—")
        self.summary_size = QLabel("—")
        self.summary_duplicates = QLabel("未运行")
        for label in (self.summary_markdown, self.summary_other, self.summary_size, self.summary_duplicates):
            label.setObjectName("summaryValue")
        for index, (name, value) in enumerate((
            ("Markdown 笔记", self.summary_markdown),
            ("其他文件 / 附件候选", self.summary_other),
            ("扫描文件总大小", self.summary_size),
            ("重复检测", self.summary_duplicates),
        )):
            cell = QVBoxLayout()
            name_label = QLabel(name)
            name_label.setObjectName("dashboardCardSubtitle")
            cell.addWidget(name_label)
            cell.addWidget(value)
            summary_grid.addLayout(cell, 0, index)
            summary_grid.setColumnStretch(index, 1)
        self.summary_card.add_layout(summary_grid)
        root.addWidget(self.summary_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        self.file_table = QTableWidget(0, 4)
        self.file_table.setHorizontalHeaderLabels(["笔记标题", "相对路径", "大小", "修改时间"])
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.file_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.file_table.setAlternatingRowColors(True)
        self.file_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.file_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.file_table.itemSelectionChanged.connect(self.preview_selected)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("选择一条笔记后，右侧显示有大小上限的 Markdown 预览。")
        splitter.addWidget(self.file_table)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 4)
        root.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.processing_status = QLabel(
            "确认后增量导入 Markdown 与资源目录附件。相同内容只保存一份。"
        )
        self.processing_status.setObjectName("mutedText")
        self.processing_status.setWordWrap(True)
        self.import_button = QPushButton("增量导入到本机")
        self.import_button.setEnabled(False)
        self.import_button.setToolTip("笔记上限 8 MiB，资源附件上限 32 MiB。原件不变。")
        self.import_button.clicked.connect(self.import_notes)
        footer.addWidget(self.processing_status, 1)
        footer.addWidget(self.import_button)
        root.addLayout(footer)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择 Joplin Markdown 导出目录")
        if folder:
            self.report=None
            self.import_button.setEnabled(False)
            self.folder_path.setText(folder)
            self.scan_status.setText("已选择目录。点击“只读扫描 / Dry-run”查看笔记清单。")

    def scan_folder(self):
        folder = self.folder_path.text().strip()
        if not folder:
            self.scan_status.setText("请先选择 Joplin 导出目录。")
            return
        if self.scan_job is not None and self.scan_job.isRunning():
            return
        self.import_button.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.choose_button.setEnabled(False)
        self.scan_status.setText("正在后台扫描文件元数据；界面保持可响应，不会读取全部笔记正文…")
        self.scan_job = JoplinScanJob(folder, self)
        self.scan_job.completed.connect(self._show_scan_report)
        self.scan_job.failed.connect(self._scan_failed)
        self.scan_job.finished.connect(self._scan_finished)
        self.scan_job.start()

    def _scan_failed(self, message: str):
        self.report = None
        self.records = []
        self.file_table.setRowCount(0)
        self.scan_status.setText("扫描失败：" + message)

    def _scan_finished(self):
        job = self.scan_job
        self.scan_job = None
        self.scan_button.setEnabled(True)
        self.choose_button.setEnabled(True)
        if job is not None:
            job.deleteLater()

    def _show_scan_report(self, report):
        self.report = report
        self.import_button.setEnabled(bool(report.markdown_count) and not report.truncated)
        self.records = list(report.markdown_files)
        visible = self.records[: self.DISPLAY_LIMIT]
        self.file_table.setRowCount(len(visible))
        for row, record in enumerate(visible):
            values = (
                record.title,
                record.relative_path,
                human_size(record.size_bytes),
                record.modified_at.strftime("%Y-%m-%d %H:%M"),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                self.file_table.setItem(row, column, item)

        self.summary_markdown.setText(f"{report.markdown_count:,}")
        self.summary_other.setText(f"{report.other_file_count:,}")
        self.summary_size.setText(human_size(report.total_bytes))
        self.summary_duplicates.setText("待内容哈希")
        note = (
            f"Dry-run 完成：共扫描 {report.total_file_count:,} 个文件，"
            f"发现 {report.markdown_count:,} 个 Markdown 笔记、"
            f"{report.other_file_count:,} 个其他文件。"
        )
        if report.truncated:
            note += " 已达到扫描上限，清单为部分结果；可按目录分批扫描。"
        if report.markdown_count > self.DISPLAY_LIMIT:
            note += f" 表格仅展示最新的 {self.DISPLAY_LIMIT:,} 条，完整清单保留在当前会话内存中。"
        note += " 源文件未修改，数据库未写入。"
        self.scan_status.setText(note)
        self.preview.clear()
        if visible:
            self.file_table.selectRow(0)

    def import_notes(self):
        import sqlite3
        from PySide6.QtWidgets import QMessageBox
        from app.ingestion.joplin_library import import_export
        from app.desktop.local_job import run_local
        from app.desktop.workspace_sources import engine_path

        report=self.report
        if report is None or report.truncated:
            return
        if QMessageBox.question(self,"确认本机导入",
            f"导入 {report.markdown_count} 条笔记及 {len(report.attachments)} 个资源附件？同目录缺失的笔记保留历史，退出当前检索。")!=QMessageBox.StandardButton.Yes:
            return
        try:
            result=run_local(self,"增量导入笔记",lambda:import_export(engine_path(),report))
        except (OSError,sqlite3.Error,ValueError) as exc:
            self.processing_status.setText("未导入 · "+str(exc))
            return
        self.summary_duplicates.setText(str(result["duplicates"]))
        self.processing_status.setText("新增 {added} · 更新 {changed} · 未变 {unchanged} · 缺失 {missing} · 附件 {attachments}".format(**result)
            +f" · 失败 {len(result['failed'])}")
        if result["failed"]:
            self.preview.setPlainText("未导入的文件\n"+"\n".join(result["failed"]))

    def preview_selected(self):
        row = self.file_table.currentRow()
        if row < 0 or row >= min(len(self.records), self.DISPLAY_LIMIT):
            return
        record = self.records[row]
        try:
            content, truncated = read_markdown_preview(record.path)
            suffix = "\n\n[预览已截断；原始文件未修改]" if truncated else ""
            self.preview.setPlainText(
                f"文件：{record.relative_path}\n"
                f"大小：{human_size(record.size_bytes)}\n"
                "─" * 42 + "\n\n" + content + suffix
            )
        except Exception as exc:
            self.preview.setPlainText(f"预览失败：{type(exc).__name__}: {exc}")


class BooksAndTheoryPanel(QWidget):
    """UI contract for authored books, concepts and advantage definitions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)
        root.addWidget(StatusLine(
            "书籍与文章解析",
            "现有工程包含 PDF / DOCX 读取、清洗、来源溯源和知识校验模块；统一桌面资产浏览尚未接入。",
            "解析能力已有",
            "success",
        ))
        root.addWidget(StatusLine(
            "理论与优势定义库",
            "记录概念定义、作者观点、教材原文、行为表现、边界条件、反例和核验状态。",
            "待接入",
            "pending",
        ))
        root.addWidget(StatusLine(
            "个人观点归属",
            "书籍作者的观点、模型抽取的主张和用户本人认同的观点必须分开存储。",
            "规则冻结",
            "success",
        ))
        table_card = SectionCard("理论与优势定义目录", "未导入前不展示虚构概念或来源")
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels(["概念", "定义", "作者 / 来源", "行为表现", "边界与反例", "核验状态"])
        table.horizontalHeader().setStretchLastSection(True)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setMinimumHeight(190)
        self.books_table = table
        self.books_empty = QLabel(
            "尚无已核验的书籍、理论或优势定义记录。\n"
            "导入来源并完成作者观点、证据位置和边界条件核验后，记录会显示在这里。"
        )
        self.books_empty.setObjectName("documentedEmptyState")
        self.books_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.books_empty.setWordWrap(True)
        self.books_empty.setMinimumHeight(110)
        table.hide()
        table_card.add_widget(self.books_empty, 1)
        table_card.add_widget(table, 1)
        root.addWidget(table_card, 1)


class ReflectionErrorbookPanel(QWidget):
    """Transparent status for reflection and errorbook capabilities."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)
        intro = QLabel(
            "反思与错题的主归属是个人经验：保存真实经历、预期与实际结果、证据、原因假设、反例和下一步行动。"
            "同一条记录可被复盘/纠错 Skill 与 RSI 引用，不建立三份重复记录；根因未经验证时只能标记为假设。"
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        root.addWidget(intro)
        root.addWidget(StatusLine(
            "实践反思",
            "现有实践计划和实践反馈面板已包含反思输入与结果复盘字段。",
            "已有入口",
            "success",
        ))
        root.addWidget(StatusLine(
            "独立错题本",
            "统一 ErrorBook Repository、自动分类复测和长期错误趋势仍待接入；当前不伪造已持久化的错题数量。",
            "待接入",
            "pending",
        ))
        root.addWidget(StatusLine(
            "已验证规则",
            "规则必须关联来源、错误案例、独立复测结果和适用范围，才能进入可复用规则库。",
            "待评测闭环",
            "pending",
        ))
        detail = SectionCard("错误与反思的统一记录结构", "后续接入现有实践反馈与 RSI，不另建平行记忆")
        for label, description in (
            ("错误案例", "预期行为、实际行为、错误类别、证据来源"),
            ("原因假设", "可能原因、置信度、反例和待验证条件"),
            ("修复与复测", "修复动作、复测数据、回归结果和规则版本"),
            ("反思记录", "观察、原因假设、经验教训、下一步行动"),
        ):
            detail.add_widget(StatusLine(label, description, "数据契约", "success"))
        root.addWidget(detail, 1)


class EvaluationDatasetPanel(QWidget):
    """Dataset management placeholder with explicit split and lineage semantics."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)
        intro = QLabel(
            "评测集与微调数据必须分开管理。样本保留来源、source_group、哈希和标注来源；"
            "开发集、验证集与外部留出集按来源组隔离，避免泄漏。"
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        root.addWidget(intro)
        grid = QGridLayout()
        for index, (name, detail) in enumerate((
            ("开发集", "规则开发与错误分析"),
            ("验证集", "候选方案选择与参数验证"),
            ("外部留出", "最终独立泛化评价"),
        )):
            card = SectionCard(name, detail)
            card.add_widget(StatusLine("数据集状态", "尚未冻结版本", "待建立", "pending"))
            grid.addWidget(card, 0, index)
        root.addLayout(grid)
        table_card = SectionCard("评测集版本", "来源组、数据集哈希、标注来源、运行记录和错误案例")
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels(["样本组", "分区", "样本数", "数据集版本", "来源完整性", "最近评价"])
        table.horizontalHeader().setStretchLastSection(True)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setMinimumHeight(190)
        self.dataset_table = table
        self.dataset_empty = QLabel(
            "尚未建立可评测的数据集版本。\n"
            "创建开发集、验证集和外部留出集时，必须保留来源组、哈希、标注来源及分区隔离信息。"
        )
        self.dataset_empty.setObjectName("documentedEmptyState")
        self.dataset_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dataset_empty.setWordWrap(True)
        self.dataset_empty.setMinimumHeight(110)
        table.hide()
        table_card.add_widget(self.dataset_empty, 1)
        table_card.add_widget(table, 1)
        root.addWidget(table_card, 1)


class KnowledgeAssetsPanel(QWidget):
    """One Knowledge & Data center: library and data ingestion are grouped here."""

    def __init__(self, historical_tabs: QTabWidget, data_center: QWidget, parent=None):
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(12)

        # Persistent CODE navigation rail. It is a conceptual knowledge map,
        # not a claim that all four repositories are already populated.
        self.code_rail = QFrame(self)
        self.code_rail.setObjectName("visualCard")
        self.code_rail.setMinimumWidth(310)
        self.code_rail.setMaximumWidth(390)
        rail = QVBoxLayout(self.code_rail)
        rail.setContentsMargins(13, 13, 13, 13)
        rail.setSpacing(9)
        code_title = QLabel("CODE 个人知识模型")
        code_title.setObjectName("visualTitle")
        code_subtitle = QLabel("以个人知识资产为中心，连接捕获、组织、提炼与表达。")
        code_subtitle.setObjectName("visualSubtitle")
        code_subtitle.setWordWrap(True)
        rail.addWidget(code_title)
        rail.addWidget(code_subtitle)
        rail.addWidget(CodeModelDiagram(), 1)
        source_title = QLabel("资产入口")
        source_title.setObjectName("visualEyebrow")
        rail.addWidget(source_title)
        self.asset_nav_buttons = []
        for label, index in (("知识图书馆", 0), ("数据中心与 Joplin", 1),
                             ("证据中心", 2), ("数据集资产", 3)):
            button = QPushButton(label)
            button.setObjectName("visualSecondaryButton")
            button.setMinimumHeight(34)
            button.clicked.connect(lambda checked=False, i=index: self._select_asset_tab(i))
            rail.addWidget(button)
            self.asset_nav_buttons.append(button)
        rail.addWidget(status_pill("原始来源只读 · 证据可追溯", "good"))
        root.addWidget(self.code_rail, 0)

        right = QWidget(self)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("visualTabs")
        right_layout.addWidget(self.tabs, 1)
        timeline = QFrame()
        timeline.setObjectName("visualInsetCard")
        timeline_layout = QHBoxLayout(timeline)
        timeline_layout.setContentsMargins(12, 8, 12, 8)
        timeline_title = QLabel("知识资产时间线")
        timeline_title.setStyleSheet("font-weight:700;color:#315A43;")
        self.timeline_hint = QLabel("选择已登记来源后，显示真实导入、核验与更新记录。")
        self.timeline_hint.setObjectName("visualSubtitle")
        self.timeline_hint.setWordWrap(True)
        timeline_layout.addWidget(timeline_title)
        timeline_layout.addWidget(self.timeline_hint, 1)
        right_layout.addWidget(timeline)
        root.addWidget(right, 1)

        # Knowledge library: authored sources and reference knowledge.
        library_page = QWidget()
        library_layout = QVBoxLayout(library_page)
        library_layout.setContentsMargins(8, 8, 8, 8)
        library_layout.setSpacing(8)
        self.library_tabs = QTabWidget()
        self.library_tabs.setObjectName("visualTabs")

        overview = QWidget()
        overview_layout = QVBoxLayout(overview)
        overview_layout.setContentsMargins(12, 12, 12, 12)
        overview_layout.setSpacing(12)
        intro = QLabel(
            "知识图书馆保存可引用、可检索的内容资产：书籍、文章、公众号作品、"
            "历史人物与事件、理论定义、方法论和知识卡片。"
            "每条内容保留作者、原始来源、观点归属、证据位置和核验状态。"
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        overview_layout.addWidget(intro)
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, (name, detail, state, kind) in enumerate((
            ("书籍与文章", "原文、作者观点、章节定位与摘要", "来源待接入", "pending"),
            ("优势理论与方法", "概念定义、行为表现、边界和反例", "来源待核验", "pending"),
            ("历史人物与事件", "人物档案、原始著作与历史案例", "现有专题复用", "success"),
            ("个人知识卡片", "观点卡、方法卡、概念卡和案例卡", "统一结构待接入", "pending"),
        )):
            line = StatusLine(name, detail, state, kind)
            grid.addWidget(line, index // 2, index % 2)
        overview_layout.addLayout(grid)
        overview_layout.addWidget(StatusLine(
            "来源与归属规则",
            "外部作者观点、模型抽取结果、用户本人认同的观点和亲历事实必须分开记录；"
            "上传一本书不代表用户认同作者观点。",
            "必须保留",
            "success",
        ))
        self.books_panel = BooksAndTheoryPanel()
        self.library_tabs.addTab(overview, "知识总览")
        self.library_tabs.addTab(self.books_panel, "书籍与理论")
        self.library_tabs.addTab(historical_tabs, "历史人物与史料")
        library_layout.addWidget(self.library_tabs, 1)
        self.tabs.addTab(library_page, "知识图书馆")

        # Data center: source ingestion, Joplin and structured data.
        data_page = QWidget()
        data_layout = QVBoxLayout(data_page)
        data_layout.setContentsMargins(8, 8, 8, 8)
        data_layout.setSpacing(8)
        data_intro = QLabel(
            "数据中心负责原始来源登记、导入、解析、附件关联、去重、结构化、索引和同步。"
            "Joplin 是数据来源之一；原始 Markdown 与附件保持只读，不直接覆盖原文件。"
        )
        data_intro.setObjectName("mutedText")
        data_intro.setWordWrap(True)
        data_layout.addWidget(data_intro)
        self.data_tabs = QTabWidget()
        self.data_tabs.setObjectName("visualTabs")
        self.data_tabs.addTab(data_center, "数据目录")
        self.joplin_panel = JoplinImportPanel()
        self.data_tabs.addTab(self.joplin_panel, "Joplin / Markdown 导入")
        data_layout.addWidget(self.data_tabs, 1)
        self.tabs.addTab(data_page, "数据中心")

        # The tab container is already hosted in the right-hand workspace.


    def _select_asset_tab(self, index: int) -> None:
        if 0 <= index < self.tabs.count():
            self.tabs.setCurrentIndex(index)
        else:
            self.timeline_hint.setText("该资产入口尚未注册到当前工作区；不会伪造数据或跳转。")

__all__ = [
    "KnowledgeAssetsPanel",
    "JoplinImportPanel",
    "BooksAndTheoryPanel",
    "ReflectionErrorbookPanel",
    "EvaluationDatasetPanel",
]
