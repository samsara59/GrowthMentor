"""GrowthMentor 2.0 P1: unified desktop workbench.



The desktop composes the existing cognition/runtime, bounded RSI orchestration,

provenance-aware historical mentor matching, and registered practice projects.

It does not create a second Brain, user-memory store, or authorization model.

"""

from __future__ import annotations



import json

import sys

import time



from PySide6.QtCore import QThread, QTimer, Qt

from PySide6.QtWidgets import (

    QAbstractItemView,

    QApplication,

    QFrame,

    QFileDialog,

    QGridLayout,

    QHBoxLayout,

    QLabel,

    QLineEdit,

    QMainWindow,

    QMessageBox,

    QInputDialog,

    QPlainTextEdit,

    QPushButton,

    QStackedWidget,

    QTabWidget,

    QTableWidget,

    QTableWidgetItem,

    QVBoxLayout,

    QWidget,

)



from app.desktop.autonomy_panel import AutonomyWorkspace

from app.desktop.cognition_bridge import format_growth_view, load_growth_session

from app.desktop.data import ROOT, load_cognition
from app.desktop.data_center_panel import DataCenterPanel
from app.desktop.unified_rsi_panel import UnifiedRSIPanel

from app.desktop.experience_panel import ExperiencePanel

from app.desktop.evidence_panel import EvidenceBridgePanel

from app.desktop.experience_learning_panel import CrossProjectLearningPanel





from app.desktop.historical_mentor_panel import HistoricalMentorPanel

from app.desktop.mao_rsi_panel import MaoRSIPanel

from app.desktop.goal_panel import GoalPlannerPanel

from app.desktop.mentor_chat import MentorChatPanel

from app.desktop.practice_panel import PracticePanel

from app.desktop.project_event_panel import ProjectEventPanel

from app.desktop.semantic_panel import ProjectSemanticPanel

from app.desktop.workbench_widgets import StatusCard
from app.desktop.workbench_contract import NAVIGATION, project_summary


from app.desktop.project_dialog import RegistrySnapshotJob, register_project_dialog
from app.superagent.registry import register_project, update_project, remove_project
from app.desktop.task_lifecycle import begin_shutdown





class SnapshotJob(RegistrySnapshotJob):
    """Snapshot worker used by the original workbench."""





class MainWindow(QMainWindow):

    """Single entry point for cognition, practice projects, work and evolution."""



    def __init__(self):

        super().__init__()

        self.setWindowTitle("GrowthMentor 2.0 | Personal Superagent")

        self.resize(1420, 900)

        self.setMinimumSize(1120, 700)

        self.data: dict = {}

        self.snapshot_job: SnapshotJob | None = None

        self.current_page = 0



        root = QWidget(self)

        self.setCentralWidget(root)

        outer = QHBoxLayout(root)

        outer.setContentsMargins(12, 12, 12, 12)

        outer.setSpacing(12)



        self.sidebar = self._build_sidebar()

        outer.addWidget(self.sidebar)



        center = QWidget()

        center_layout = QVBoxLayout(center)

        center_layout.setContentsMargins(4, 2, 4, 2)

        center_layout.setSpacing(10)

        outer.addWidget(center, 1)



        center_layout.addLayout(self._build_header())


        self.stack = QStackedWidget()

        center_layout.addWidget(self.stack, 1)

        self._build_pages()

        self._apply_style()

        self.navigate(0)



        # Existing project watchers update existing task/goal views; no new permission is granted.

        self.project_events.scan_finished.connect(self.execution.autonomy.reload)

        self.project_events.scan_finished.connect(self.project_semantics.scan)

        self.project_events.scan_finished.connect(self.goals.refresh)

        self.execution.autonomy.snapshot_changed.connect(self.update_attention)

        self.refresh()



    def _build_header(self):
        """Default header hook; the V2 desktop subclass supplies its own header."""
        header = QHBoxLayout()
        title_stack = QVBoxLayout()
        self.page_title = QLabel("个人总控")
        self.page_title.setObjectName("pageTitle")
        self.page_description = QLabel("个人认知是核心，其他项目提供实践与验证证据。")
        self.page_description.setObjectName("pageDescription")
        title_stack.addWidget(self.page_title)
        title_stack.addWidget(self.page_description)
        header.addLayout(title_stack)
        header.addStretch(1)
        self.runtime_status = QLabel("正在读取本机状态…")
        self.runtime_status.setObjectName("runtimeStatus")
        header.addWidget(self.runtime_status)
        self.refresh_button = QPushButton("刷新状态")
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        return header


    def _build_sidebar(self) -> QWidget:

        sidebar = QFrame()

        sidebar.setObjectName("sidebar")

        sidebar.setFixedWidth(218)

        layout = QVBoxLayout(sidebar)

        layout.setContentsMargins(14, 18, 14, 14)

        layout.setSpacing(8)



        brand = QLabel("GrowthMentor")

        brand.setObjectName("brand")

        version = QLabel("PERSONAL SUPERAGENT  ·  2.0")

        version.setObjectName("brandSub")

        layout.addWidget(brand)

        layout.addWidget(version)

        divider = QFrame()

        divider.setFrameShape(QFrame.Shape.HLine)

        divider.setObjectName("sidebarDivider")

        layout.addWidget(divider)

        layout.addSpacing(8)



        self.nav_buttons: list[QPushButton] = []

        for index, item in enumerate(NAVIGATION):

            button = QPushButton(item["label"])

            button.setObjectName("navButton")

            button.setCheckable(True)

            button.setMinimumHeight(42)

            button.setToolTip(item["description"])

            button.clicked.connect(lambda checked=False, i=index: self.navigate(i))

            self.nav_buttons.append(button)

            layout.addWidget(button)



        layout.addStretch(1)

        principle = QLabel(

            "工作原则\n"

            "• 默认记录，不擅自执行\n"

            "• 授权范围内自动处理\n"

            "• 关键决策最小审批\n"

            "• 结果可追溯、可回滚"

        )

        principle.setObjectName("principles")

        principle.setWordWrap(True)

        layout.addWidget(principle)

        footer = QLabel("P3 · 实践到认知证据桥接")

        footer.setObjectName("sidebarFooter")

        layout.addWidget(footer)

        return sidebar



    def _build_pages(self) -> None:

        self._build_cognition_components()

        self._build_project_components()

        self.execution = AutonomyWorkspace()

        self.historical_mentors = HistoricalMentorPanel()
        self.mao_rsi_panel = MaoRSIPanel()
        self.historical_tabs = QTabWidget()
        self.historical_tabs.addTab(self.historical_mentors, "人物档案与成长轨迹")
        self.historical_tabs.addTab(self.mao_rsi_panel, "毛泽东与《毛选》")

        self.overview_page = self._build_overview_page()

        self.cognition_page = self._build_cognition_page()

        self.historical_page = self._page(

            "历史人物与史料",

            "人物档案、原始著作与历史史料统一归入此模块。《毛选》作为毛泽东人物档案的专题资料；"
            "原文检索、方法假设和实践反馈保留独立证据链。",

            self.historical_tabs,

        )

        self.projects_page = self._build_projects_page()

        self.execution_page = self._page(

            "自主执行",

            "统一查看授权任务、审计事件和独立核验；不增加新的执行权限。",

            self.execution,

        )

        self.evolution_page = self._build_evolution_page()

        self.system_page = self._build_system_page()



        for page in (

            self.overview_page,

            self.cognition_page,

            self.historical_page,

            self.projects_page,

            self.execution_page,

            self.evolution_page,

            self.system_page,

        ):

            self.stack.addWidget(page)



    def _build_cognition_components(self) -> None:

        self.mentor_chat = MentorChatPanel()

        self.goals = GoalPlannerPanel()

        self.practice_panel = PracticePanel()

        self.experience_panel = ExperiencePanel()

        self.evidence_bridge = EvidenceBridgePanel()

        self.cross_project_learning = CrossProjectLearningPanel()

        self.practice_panel.set_mentor_panel(self.mentor_chat, None)



        history_page = QWidget()

        history_layout = QVBoxLayout(history_page)

        history_row = QHBoxLayout()

        self.history_session_id = QLineEdit("my_growth")

        self.history_session_id.setPlaceholderText("输入已存在的会话 ID")

        history_row.addWidget(QLabel("会话 ID"))

        history_row.addWidget(self.history_session_id, 1)

        load_button = QPushButton("读取历史证据")

        load_button.clicked.connect(self.load_session)

        history_row.addWidget(load_button)

        history_layout.addLayout(history_row)

        self.history_view = QPlainTextEdit()

        self.history_view.setReadOnly(True)

        self.history_view.setPlainText(

            "此处读取原有 SQLite 中已保存的经历、成长笔记和实践计划。\n"

            "不会把模型候选或合成测试数据提升为已确认的个人事实。"

        )

        history_layout.addWidget(self.history_view, 1)

        self.cognition_tabs = QTabWidget()

        self.cognition_tabs.addTab(self.mentor_chat, "成长导师")

        self.cognition_tabs.addTab(self.goals, "长期目标")

        self.cognition_tabs.addTab(self.practice_panel, "实践计划")

        self.cognition_tabs.addTab(self.experience_panel, "经历与验证")

        self.cognition_tabs.addTab(history_page, "历史证据")

        self.cognition_tabs.addTab(self.evidence_bridge, "证据桥接")

        self.cognition_tabs.addTab(self.cross_project_learning, "跨项目学习")

        self.practice_panel.mentor_tabs = self.cognition_tabs



    def _build_project_components(self) -> None:

        self.project_events = ProjectEventPanel()

        self.project_semantics = ProjectSemanticPanel()

        self.project_table = QTableWidget(0, 6)

        self.project_table.setHorizontalHeaderLabels(

            ["项目", "项目类型", "角色", "目录状态", "Git 版本", "路径"]

        )

        self.project_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        self.project_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.project_table.horizontalHeader().setStretchLastSection(True)



    def _build_overview_page(self) -> QWidget:

        page = QWidget()

        layout = QVBoxLayout(page)

        layout.setSpacing(14)



        cards = QGridLayout()

        cards.setSpacing(10)

        self.card_projects = StatusCard("已登记项目", "—", "GrowthMentor 是认知核心")

        self.card_available = StatusCard("可访问项目", "—", "以注册表的实际路径检查为准")

        self.card_attention = StatusCard("需要你处理", "读取中", "只显示需要决策或人工介入的事项")

        self.card_runtime = StatusCard("本地模型服务", "读取中", "来自本机 Ollama 状态接口")

        for index, card in enumerate((self.card_projects, self.card_available,

                                      self.card_attention, self.card_runtime)):

            cards.addWidget(card, 0, index)

        layout.addLayout(cards)



        attention = QFrame()

        attention.setObjectName("sectionCard")

        attention_layout = QVBoxLayout(attention)

        attention_layout.addWidget(QLabel("注意力队列"))

        self.attention_text = QLabel(

            "没有读取到任务状态。刷新后显示真实待处理事项；不展示虚构进度。"

        )

        self.attention_text.setWordWrap(True)

        attention_layout.addWidget(self.attention_text)

        open_execution = QPushButton("查看任务与审批")

        open_execution.clicked.connect(lambda: self.navigate(4))

        attention_layout.addWidget(open_execution, 0, Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(attention)



        quick = QFrame()

        quick.setObjectName("sectionCard")

        quick_layout = QVBoxLayout(quick)

        quick_layout.addWidget(QLabel("继续上次工作"))

        quick_buttons = QHBoxLayout()

        for label, target in (

            ("打开成长导师", 1),

            ("历史人物导师", 2),

            ("查看实践项目", 3),

            ("处理已授权任务", 4),

            ("查看 RSI 路线", 5),

        ):

            button = QPushButton(label)

            button.clicked.connect(lambda checked=False, index=target: self.navigate(index))

            quick_buttons.addWidget(button)

        quick_layout.addLayout(quick_buttons)

        layout.addWidget(quick)



        principle = QLabel(

            "系统定位：GrowthMentor 管理个人认知与长期目标；ScholarRSI-Agent 提供只读实践状态与证据来源；"

            "跨项目经验必须保留来源、行为归属和验证状态。"

        )

        principle.setObjectName("mutedText")

        principle.setWordWrap(True)

        layout.addWidget(principle)

        layout.addStretch(1)

        return self._page("个人总控", "个人认知是核心，其他项目提供实践与验证证据。", page)



    def _build_cognition_page(self) -> QWidget:

        return self._page(

            "个人认知",

            "目标、兴趣、能力假设和成长决策以你的真实经历为基础；候选分析必须保留不确定性。",

            self.cognition_tabs,

        )



    def _selected_project_id(self) -> str:
        row = self.project_table.currentRow()
        if row < 0:
            return ""
        item = self.project_table.item(row, 0)
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _register_project_dialog(self) -> None:
        register_project_dialog(self, register_project, multiline=True)

    def _update_selected_project_dialog(self) -> None:
        project_id = self._selected_project_id()
        if not project_id:
            QMessageBox.information(self, "编辑项目", "请先选择一个实践项目。")
            return
        current = next(
            (item for item in self.data.get("projects", []) if item.get("id") == project_id),
            None,
        )
        if current is None:
            QMessageBox.warning(self, "编辑项目", "项目状态已过期，请先刷新。")
            return
        if current.get("role") == "cognition":
            QMessageBox.information(self, "编辑项目", "认知核心项目的身份和角色不可通过此入口修改。")
            return
        name, ok = QInputDialog.getText(
            self, "编辑项目", "项目名称：", text=current.get("name", "")
        )
        if not ok:
            return
        project_type, ok = QInputDialog.getText(
            self, "编辑项目", "项目类型：", text=current.get("project_type", "general")
        )
        if not ok:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "选择项目目录", current.get("path", "")
        )
        if not folder:
            return
        try:
            update_project(project_id, {
                "name": name.strip(),
                "project_type": project_type.strip() or "general",
                "path": folder,
                "path_env": None,
            })
            QMessageBox.information(self, "项目已更新", "注册表元数据已更新；外部项目目录未被修改。")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "更新失败", f"{type(exc).__name__}: {exc}")

    def _remove_selected_project(self) -> None:
        project_id = self._selected_project_id()
        if not project_id:
            QMessageBox.information(self, "移除项目", "请先选择一个实践项目。")
            return
        answer = QMessageBox.question(
            self, "移除项目注册",
            f"从 GrowthMentor 注册表中移除 {project_id}？\n"
            "这只删除注册记录，不会删除项目目录、代码或数据库。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_project(project_id)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "移除失败", f"{type(exc).__name__}: {exc}")

    def _build_projects_page(self) -> QWidget:

        tabs = QTabWidget()

        registry_page = QWidget()

        registry_layout = QVBoxLayout(registry_page)

        registry_layout.addWidget(QLabel(

            "项目是个人认知的实践环境。项目名单不固定，可按需登记科研、工程、学习或其他实践项目；"
            "注册只保存元数据，不代表项目质量或写入授权。"

        ))

        project_actions = QHBoxLayout()
        self.project_add_button = QPushButton("新增项目")
        self.project_edit_button = QPushButton("编辑选中项目")
        self.project_remove_button = QPushButton("移除注册")
        self.project_add_button.clicked.connect(self._register_project_dialog)
        self.project_edit_button.clicked.connect(self._update_selected_project_dialog)
        self.project_remove_button.clicked.connect(self._remove_selected_project)
        project_actions.addWidget(self.project_add_button)
        project_actions.addWidget(self.project_edit_button)
        project_actions.addWidget(self.project_remove_button)
        project_actions.addStretch(1)
        registry_layout.addLayout(project_actions)

        registry_layout.addWidget(self.project_table, 1)

        tabs.addTab(registry_page, "项目注册表")

        tabs.addTab(self.project_events, "项目事件")

        tabs.addTab(self.project_semantics, "项目状态证据")

        return self._page(

            "实践项目",

            "统一管理项目入口；外部项目默认只读，写入必须遵循各项目自己的授权。",

            tabs,

        )



    def _build_evolution_page(self) -> QWidget:
        """Single RSI entry point; detailed controls are grouped inside UnifiedRSIPanel."""
        self.unified_rsi = UnifiedRSIPanel(ROOT)
        return self._page(
            "RSI 进化",
            "统一入口：自动观察、质量评价、候选实验、低风险发布与回滚；"
            "P6/P7 高风险能力保留隔离控制面。",
            self.unified_rsi,
        )

    def _build_system_page(self) -> QWidget:

        tabs = QTabWidget()
        self.system_tabs = tabs

        self.data_center = DataCenterPanel(ROOT)
        tabs.addTab(self.data_center, "统一数据中心")

        runtime_page = QWidget()

        runtime_layout = QVBoxLayout(runtime_page)

        self.hardware_view = QPlainTextEdit()

        self.hardware_view.setReadOnly(True)

        self.hardware_view.setPlainText("尚未读取本机运行环境。")

        runtime_layout.addWidget(self.hardware_view)

        tabs.addTab(runtime_page, "运行环境与模型")



        modules_page = QWidget()

        modules_layout = QVBoxLayout(modules_page)

        self.modules_view = QPlainTextEdit()

        self.modules_view.setReadOnly(True)

        modules_layout.addWidget(self.modules_view)

        tabs.addTab(modules_page, "模块完整性")



        registry_page = QWidget()

        registry_layout = QVBoxLayout(registry_page)

        self.registry_view = QPlainTextEdit()

        self.registry_view.setReadOnly(True)

        registry_layout.addWidget(self.registry_view)

        tabs.addTab(registry_page, "项目注册表与审计")

        return self._page(

            "系统状态",

            "展示 P0 系统基线、Python、GPU、Ollama 和项目注册表的真实状态。",

            tabs,

        )



    @staticmethod

    def _page(title: str, description: str, content: QWidget) -> QWidget:

        page = QWidget()

        layout = QVBoxLayout(page)

        layout.setContentsMargins(4, 4, 4, 4)

        layout.setSpacing(10)

        heading = QLabel(title)

        heading.setObjectName("sectionTitle")

        caption = QLabel(description)

        caption.setObjectName("mutedText")

        caption.setWordWrap(True)

        layout.addWidget(heading)

        layout.addWidget(caption)

        layout.addWidget(content, 1)

        return page



    def navigate(self, index: int) -> None:

        if not 0 <= index < len(NAVIGATION):

            return

        self.current_page = index

        self.stack.setCurrentIndex(index)

        for current, button in enumerate(self.nav_buttons):

            button.setChecked(current == index)

        item = NAVIGATION[index]

        self.page_title.setText(item["label"])

        self.page_description.setText(item["description"])



    def refresh(self) -> None:

        if getattr(self, "_gm_shutting_down", False):
            return
        if self.snapshot_job is not None and self.snapshot_job.isRunning():

            return

        self.refresh_button.setEnabled(False)

        self.runtime_status.setText("正在读取注册表、GPU 与 Ollama…")

        self.snapshot_job = SnapshotJob(self)

        self.snapshot_job.done.connect(self._snapshot_done)

        self.snapshot_job.failed.connect(self._snapshot_failed)

        self.snapshot_job.finished.connect(lambda: self.refresh_button.setEnabled(True))

        self.snapshot_job.start()

        self.execution.reload()



    def _snapshot_done(self, data: dict) -> None:

        self.data = data

        projects = data.get("projects", [])

        summary = project_summary(projects)

        self.card_projects.set_value(summary["total"], "GrowthMentor 为认知核心；其他为实践项目")

        self.card_available.set_value(summary["available"],

                                      f"不可访问 {summary['unavailable']} 个；以实际目录检查为准")



        self.project_table.setRowCount(len(projects))

        for row, project in enumerate(projects):

            values = (

                project.get("name", project.get("id", "")),

                project.get("project_type", "general"),

                "认知核心" if project.get("role") == "cognition" else "实践项目",

                "可访问" if project.get("exists") else "不可访问",

                project.get("revision") or "未获取",

                project.get("path", ""),

            )

            for col, value in enumerate(values):

                item = QTableWidgetItem(str(value))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, project.get("id", ""))
                self.project_table.setItem(row, col, item)

        self.project_table.resizeColumnsToContents()



        hardware = data.get("hardware", {})

        ollama = hardware.get("ollama_status", "unknown")

        loaded = hardware.get("ollama_loaded_models") or []

        self.card_runtime.set_value(

            "可用" if ollama == "available" else "未连接",

            "已加载：" + (", ".join(x.get("name", "?") for x in loaded) or "无模型")

        )

        self.hardware_view.setPlainText(json.dumps({

            "python": hardware.get("python"),

            "gpu": hardware.get("gpu"),

            "ollama_status": ollama,

            "ollama_loaded_models": loaded,

            "host": data.get("host"),

            "root": data.get("root"),

        }, ensure_ascii=False, indent=2))

        self.modules_view.setPlainText(json.dumps(

            data.get("existing_modules", {}), ensure_ascii=False, indent=2

        ))

        self.registry_view.setPlainText(json.dumps({

            "projects": projects,

            "registry_role_policy": "one cognition core + practice projects",

            "data_policy": "read-only snapshot; no database content loaded",

        }, ensure_ascii=False, indent=2))

        self.runtime_status.setText(

            f"本机状态已更新 · 项目 {summary['total']} 个 · Python {hardware.get('python') or '未知'}"

        )



    def _snapshot_failed(self, error: str) -> None:

        self.runtime_status.setText("状态读取失败")

        QMessageBox.warning(self, "刷新失败", error)



    def update_attention(self, data: dict) -> None:

        attention = data.get("attention_required", [])

        mandates = data.get("mandates", [])

        tickets = data.get("work", {}).get("tickets", [])

        import time

        now = time.time()

        active = sum(

            item.get("status") == "active"

            and item.get("expires_at", 0) > now

            and item.get("uses", 0) < item.get("max_uses", 0)

            for item in mandates

        )

        ready = sum(item.get("state") == "ready" for item in tickets)

        self.card_attention.set_value(

            len(attention), f"有效持续授权 {active} 份 · 已完成/就绪工单 {ready} 项"

        )

        if attention:

            self.attention_text.setText(

                f"当前有 {len(attention)} 项需要人工处理。成功任务不会打断你；"

                "只有未授权请求、无法恢复的异常或明确决策才进入注意力队列。"

            )

        else:

            self.attention_text.setText(

                f"目前没有待人工处理事项。有效持续授权 {active} 份；"

                f"已有 {ready} 项工单处于就绪/完成记录。"

            )



    def load_session(self) -> None:

        session_id = self.history_session_id.text().strip()

        try:

            result = load_cognition(session_id)

            growth = load_growth_session(session_id)

            self.history_view.setPlainText(

                format_growth_view(growth)

                + "\n\n【原经历分析与证据｜候选，不等于确认事实】\n"

                + json.dumps(result, ensure_ascii=False, indent=2)

            )

        except Exception as exc:

            QMessageBox.warning(self, "读取历史证据失败", str(exc))



    def _apply_style(self) -> None:

        self.setStyleSheet("""

            QWidget { background: #111827; color: #e5e7eb; font-size: 13px; }

            QFrame#sidebar { background: #0b1220; border: 1px solid #263449; border-radius: 12px; }

            QLabel#brand { font-size: 23px; font-weight: 750; color: #f8fafc; }

            QLabel#brandSub, QLabel#sidebarFooter { color: #94a3b8; font-size: 10px; }

            QFrame#sidebarDivider { color: #334155; }

            QPushButton#navButton { background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 11px; text-align: left; color: #cbd5e1; }

            QPushButton#navButton:hover { background: #1e293b; }

            QPushButton#navButton:checked { background: #243b53; border: 1px solid #45627f; color: #ffffff; font-weight: 650; }

            QLabel#principles { background: #172235; border: 1px solid #293b52; border-radius: 8px; padding: 10px; color: #cbd5e1; }

            QLabel#pageTitle { font-size: 23px; font-weight: 700; color: #f8fafc; }

            QLabel#pageDescription, QLabel#mutedText { color: #94a3b8; }

            QLabel#runtimeStatus { color: #94a3b8; }

            QLabel#sectionTitle { font-size: 17px; font-weight: 650; color: #f1f5f9; }

            QFrame#statusCard, QFrame#sectionCard { background: #1b2738; border: 1px solid #34465d; border-radius: 10px; }

            QLabel#cardTitle { color: #94a3b8; font-size: 12px; }

            QLabel#cardValue { color: #f8fafc; font-size: 25px; font-weight: 700; }

            QLabel#cardDetail { color: #94a3b8; font-size: 11px; }

            QLabel#plannedStatus { color: #fbbf24; font-weight: 600; }

            QPushButton { background: #243246; border: 1px solid #3b4b60; border-radius: 7px; padding: 8px 11px; }

            QPushButton:hover { background: #334a64; }

            QPushButton:disabled { color: #64748b; background: #1e293b; }

            QLineEdit, QPlainTextEdit, QTableWidget, QComboBox, QSpinBox { background: #1b2738; border: 1px solid #3b4b60; border-radius: 7px; padding: 7px; selection-background-color: #365a7e; }

            QHeaderView::section { background: #26364b; color: #e2e8f0; border: 0; padding: 8px; }

            QTabWidget::pane { border: 1px solid #34465d; border-radius: 8px; top: -1px; }

            QTabBar::tab { background: #1b2738; color: #cbd5e1; border: 1px solid #34465d; padding: 9px 13px; margin-right: 3px; border-top-left-radius: 6px; border-top-right-radius: 6px; }

            QTabBar::tab:selected { background: #30465f; color: #ffffff; }

        """)





    def closeEvent(self, event):  # noqa: N802

        """

        Unified Qt shutdown:

        stop timers, wait for every descendant QThread,

        and never destroy a running thread.

        """
        begin_shutdown(self)



        # Stop all periodic refresh timers first.

        for timer in self.findChildren(QTimer):

            try:

                timer.stop()

            except RuntimeError:

                pass



        # Recursively discover every QThread owned by this window.

        def running_threads():

            return [

                thread

                for thread in self.findChildren(QThread)

                if thread.isRunning()

            ]



        running = running_threads()



        # Allow workers to finish naturally.

        # Total waiting time is capped at 20 seconds.

        if running:

            deadline = time.monotonic() + 20.0



            for thread in running:

                remaining_ms = int(

                    (deadline - time.monotonic()) * 1000

                )



                if remaining_ms <= 0:

                    break



                try:

                    thread.wait(remaining_ms)

                except RuntimeError:

                    continue



            # Check again instead of trusting the original list.

            running = running_threads()



        # Never close while a QThread is still executing.

        if running:

            labels = []



            for thread in running:

                try:

                    labels.append(

                        thread.objectName()

                        or type(thread).__name__

                    )

                except RuntimeError:

                    labels.append("未知后台线程")



            event.ignore()



            QMessageBox.warning(

                self,

                "后台任务仍在运行",

                "窗口关闭已暂缓。以下后台线程仍在运行：\n\n"

                + "\n".join(labels)

                + "\n\n"

                "定时刷新已经停止。请等待任务完成后再次关闭窗口。"

                "\n不会强制终止任何线程。"

            )

            return



        # All workers have finished. It is now safe to close.

        super().closeEvent(event)





def main() -> None:
    """Launch the V2 desktop shell while preserving this historical entry point."""
    from app.desktop.desktop_v2 import GrowthMentorDesktopWindow

    app = QApplication(sys.argv)
    window = GrowthMentorDesktopWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":

    main()
