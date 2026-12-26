"""GrowthMentor 2.0 light desktop shell.

The existing business panels and services remain the source of behavior. This
module changes navigation, composition and presentation only; it does not add a
second Brain, data store, scheduler or model runtime.
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDockWidget,
    QMessageBox,
    QMainWindow,
    QStackedWidget,
    QMenu,
    QToolButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.desktop.desktop_v2_contract import (
    ASSET_NAVIGATION,
    FUTURE_CLIENT_INTERFACES,
    MAIN_WORKSPACES,
    ROUTE_TO_PAGE,
    SYSTEM_NAVIGATION,
    NAV_HIGHLIGHT,
    validate_navigation_contract,
)
from app.desktop.knowledge_assets_panel import (
    KnowledgeAssetsPanel, EvaluationDatasetPanel,
)
from app.desktop.feedback_workspace import FeedbackWorkspacePanel, feedback_database_path
from growthmentor.infrastructure.storage.feedback_repository import FeedbackRepository
from app.desktop.desktop_v2_widgets import (
    ModelRoutingPanel,
    PlatformInterfacePanel,
    SkillCenterPanel,
)
from app.desktop.personal_control_workspace import (
    AIAssistantSidebar, PersonalControlWorkspace, PERSONAL_CONTROL_STYLE,
)
from app.desktop.personal_control_data import build_personal_control_payload
from app.desktop.workbench_contract import project_summary
from app.desktop.data import ROOT
from app.desktop.gm61_native20_workspace import NativeWorkspaceRouter, open_mentor_dialog
from app.desktop.task_lifecycle import begin_shutdown
from app.desktop.visual_workspaces import VISUAL_THEME_STYLE
from app.desktop.project_dialog import RegistrySnapshotJob, register_project_dialog
from app.superagent.registry import register_project
from app.desktop.growth_experience_workspace import GrowthExperienceWorkspace
from app.desktop.project_lifecycle_workspace import ProjectLifecycleWorkspace
from app.desktop.documented_subpages import (
    ContextInformationPanel,
    DocumentedTablePanel,
    MetricHistoryCanvas,
    SkillBuilderPanel,
)


NAV_GLYPHS = {
    "overview": "⌂",
    "growth": "✦",
    "projects": "▦",
    "work": "◈",
    "knowledge_data": "▤",
    "skills": "◇",
    "ai_staff": "✥",
    "evolution": "↻",
    "settings": "⚙",
}

ROUTE_META = {
    item["id"]: item
    for group in (MAIN_WORKSPACES, ASSET_NAVIGATION, SYSTEM_NAVIGATION)
    for item in group
}
ROUTE_META.update({
    "knowledge": {"id": "knowledge", "label": "知识图书馆", "description": "书籍、文章、理论、人物与史料"},
    "joplin": {"id": "joplin", "label": "Joplin 导入", "description": "在数据中心中扫描和导入 Joplin Markdown"},
    "data_center": {"id": "data_center", "label": "数据中心", "description": "原始来源、导入任务、结构化数据与索引"},
    "books": {"id": "books", "label": "书籍与理论", "description": "书籍、优势定义、作者观点与证据"},
    "historical": {"id": "historical", "label": "历史人物与史料", "description": "人物档案、原始著作与历史案例"},
    "errorbook": {"id": "errorbook", "label": "反思与错题", "description": "个人经验中的反思记录与可复现错误"},
    "rsi": {"id": "rsi", "label": "RSI 进化总览", "description": "统一 RSI 的观察、候选、评测、发布和回滚"},
    "feedback": {"id": "feedback", "label": "错题与反思反馈", "description": "个人经验记录在 RSI 中的引用、归因和评测"},
    "evaluation": {"id": "evaluation", "label": "数据集与评测", "description": "开发集、验证集、外部留出和评测历史"},
    "ai_staff": {"id": "ai_staff", "label": "AI 员工", "description": "AI 员工、任务执行与授权"},
    "audit": {"id": "audit", "label": "运行审计", "description": "运行记录、模块完整性和项目注册表"},
    "model_tools": {"id": "model_tools", "label": "模型与工具", "description": "本地模型、云端 API 与工具状态"},
})

# Secondary pages are aliases inside the frozen V2.3 workspaces, never new
# first-level navigation entries.
_DOCUMENTED_ROUTE_META = {
    "profile": ("个人档案", "兴趣、价值观、偏好、技能、目标与来源可信状态"),
    "timeline": ("人生时间线", "按事件发生时间查看人生经历与原始来源"),
    "work_experience": ("工作经历", "组织、角色、职责、成果与协作工具"),
    "patterns": ("重复模式", "跨经历识别重复问题、行为序列和结果稳定性"),
    "strengths": ("优势证据", "能力假设、支持证据、反例与置信度"),
    "growth_experiments": ("成长实验", "假设、周期、行动、成功标准、结果和复盘"),
    "code_framework": ("CODE", "知识、目标、时间与能量管理框架"),
    "knowledge_methods": ("知识与方法", "知识条目、方法包、判断标准与历史导师"),
    "evidence_assets": ("证据中心", "原始来源、证据位置、可信状态与关联经历"),
    "dataset_assets": ("数据集资产", "数据集版本、来源组、哈希、分区和评测历史"),
    "project_detail": ("项目详情", "目标、范围、负责人、任务、里程碑、决策、风险和成果"),
    "project_timeline": ("项目时间线", "按真实时间排序的用户、Agent 与团队行动"),
    "project_tasks": ("任务与里程碑", "项目任务、负责人、优先级、期限和里程碑"),
    "project_evidence": ("状态与风险证据", "项目状态、风险、决策与证据来源"),
    "project_deliverables": ("成果与交付物", "报告、代码、论文、实验指标、演示和交付物"),
    "project_patterns": ("跨项目经验", "来源项目、重复方法、迁移假设与有效边界"),
    "ai_staff": ("AI 员工", "按能力与工作流查看角色、工具、权限和质量"),
    "workflows": ("工作流", "触发器、步骤、依赖、输入输出、重试与恢复点"),
    "execution_trace": ("执行轨迹", "节点输入摘要、工具调用、结果、耗时、错误和证据"),
    "quality_recovery": ("质量与恢复", "失败原因、重试策略、回滚和异常解释"),
    "deliverables": ("交付物", "生成的文档、分析、报告和可追溯来源"),
    "skill_registry": ("Skill 注册库", "Skill 名称、来源、输入输出、权限、版本和状态"),
    "skill_detail": ("Skill 详情", "查看 Skill 来源、输入输出契约、权限、质量门和版本"),
    "skill_builder": ("Skill 工坊", "从有效经验创建 Skill 规格候选"),
    "skill_runs": ("Skill 执行记录", "Skill 版本、运行输入输出、耗时、错误和证据"),
    "skill_feedback": ("Skill 错题与反思", "Skill 专属错误、复盘、经验候选和验证状态"),
    "skill_sandbox": ("沙箱与评测", "隔离执行、回归测试、独立 Holdout 与质量门"),
    "skill_versions": ("版本历史与回滚", "版本差异、评测结果、发布决策和回滚记录"),
    "feedback": ("跨域反馈引用", "个人、项目和 Skill 错题/反思的统一检索视图"),
    "evolution_history": ("进化历史", "RSI 候选、评测、发布、拒绝、监测和回滚轨迹"),
    "history_metrics": ("历史指标曲线", "个人成长、项目结果、Skill 质量与 RSI 周期历史"),
    "sync": ("同步队列", "多端变更、同步游标、失败重试与冲突状态"),
    "privacy": ("权限与隐私", "数据访问、模型路由、授权范围和隐私策略"),
    "backup": ("备份与审计", "数据库备份、文件完整性、审计事件和恢复记录"),
    "devices": ("多端设备", "微信、飞书和手表接口状态与设备授权"),
    "runtime": ("运行环境", "Python、GPU、本地模型与运行依赖状态"),
    "project_feedback": ("项目错题本与反思", "实践项目域的错误、证据、反思与修复验证"),
}
for _route, (_label, _description) in _DOCUMENTED_ROUTE_META.items():
    ROUTE_META[_route] = {"id": _route, "label": _label, "description": _description}

ROUTE_META.update({
    "growth_overview": {"id": "growth_overview", "label": "成长总览", "description": "以个人成长地图连接真实经历、经验、优势、目标和行动"},
    "personal_profile": {"id": "personal_profile", "label": "个人档案", "description": "分区管理个人背景、兴趣、价值观、能力、偏好和约束"},
    "life_timeline": {"id": "life_timeline", "label": "人生时间线", "description": "按真实发生时间查看人生事件、经历详情和原始来源"},
    "work_experience": {"id": "work_experience", "label": "工作经历", "description": "从职业阶段、岗位职责、协作方式和成果理解工作实践"},
    "history_evidence": {"id": "history_evidence", "label": "历史证据", "description": "统一查看个人记录、项目事件、外部反馈和客观成果"},
    "repeated_patterns": {"id": "repeated_patterns", "label": "重复模式", "description": "从独立经历中识别重复问题、方法组合、结果稳定性和反例"},
    "strength_evidence": {"id": "strength_evidence", "label": "优势证据", "description": "用多维证据、反例和独立验证形成优势假设"},
    "long_term_goals": {"id": "long_term_goals", "label": "长期目标", "description": "将长期方向拆解为年度目标、关键结果和可验收里程碑"},
    "growth_practice": {"id": "growth_practice", "label": "成长实践", "description": "跟踪目标对应的真实行动、执行节奏、困难和结果反馈"},
    "growth_experiments": {"id": "growth_experiments", "label": "成长实验", "description": "通过假设、设计、行动、观察和结果验证成长方向"},
    "personal_errors": {"id": "personal_errors", "label": "个人错题本", "description": "个人经验域权威错误记录，保留证据、原因假设和独立验证"},
    "personal_reflections": {"id": "personal_reflections", "label": "个人反思", "description": "按日、周、月和阶段记录事实、判断、结果与下一步调整"},
    "code_management": {"id": "code_management", "label": "CODE 人生管理", "description": "认知与知识、目标、时间、能量四个相互关联的管理维度"},
    "knowledge_methods": {"id": "knowledge_methods", "label": "知识与方法", "description": "沉淀个人实践方法、判断标准、理论和历史方法来源"},
    "project_overview": {"id": "project_overview", "label": "项目总览", "description": "项目列表、生命周期阶段、真实事件、成果、关联经历和资料权限"},
    "project_charter": {"id": "project_charter", "label": "新建与立项", "description": "从想法来源、问题机会、预期结果和可行性论证进入项目启动"},
    "project_command": {"id": "project_command", "label": "项目指挥中心", "description": "查看项目目标、范围、当前阶段、阻塞问题、决策和下一里程碑"},
    "project_decisions": {"id": "project_decisions", "label": "项目决策", "description": "记录备选方案、收益成本、风险、支持证据、选择理由和后果"},
    "project_risks": {"id": "project_risks", "label": "风险与问题", "description": "用概率与影响矩阵跟踪潜在风险、已发生问题和应对措施"},
    "project_errors": {"id": "project_errors", "label": "项目错题本", "description": "跟踪项目预期偏差、错误证据、原因假设、修复和独立验证"},
    "project_reflections": {"id": "project_reflections", "label": "项目反思", "description": "按阶段、里程碑、项目结束和价值追踪形成证据化复盘"},
    "cross_project_experience": {"id": "cross_project_experience", "label": "跨项目经验", "description": "比较多个独立项目中的重复方法、适用边界、反例和迁移验证"},
})

ROUTE_TO_PAGE.update({
    "profile": 1, "timeline": 1, "work_experience": 1, "patterns": 1,
    "strengths": 1, "growth_experiments": 1, "code_framework": 1,
    "knowledge_methods": 1, "evidence_assets": 4, "dataset_assets": 4,
    "project_detail": 2, "project_timeline": 2,
    "project_tasks": 2, "project_evidence": 2, "project_deliverables": 2,
    "project_patterns": 2, "project_feedback": 2, "ai_staff": 3, "workflows": 3,
    "execution_trace": 3, "quality_recovery": 3, "deliverables": 3,
    "skill_registry": 5, "skill_detail": 5, "skill_builder": 5, "skill_runs": 5,
    "skill_feedback": 5, "skill_sandbox": 5, "skill_versions": 5,
    "evolution_history": 6, "history_metrics": 6, "sync": 7,
    "privacy": 7, "backup": 7, "devices": 7, "runtime": 7,
})
ROUTE_TO_PAGE.update({
    "growth_overview": 1, "personal_profile": 1, "life_timeline": 1,
    "work_experience": 1, "history_evidence": 1, "repeated_patterns": 1,
    "strength_evidence": 1, "long_term_goals": 1, "growth_practice": 1,
    "growth_experiments": 1, "personal_errors": 1, "personal_reflections": 1,
    "code_management": 1, "knowledge_methods": 1,
    "project_overview": 2, "project_charter": 2, "project_command": 2, "project_timeline": 2,
    "project_tasks": 2, "project_decisions": 2, "project_risks": 2,
    "project_deliverables": 2, "project_evidence": 2, "project_errors": 2,
    "project_reflections": 2, "cross_project_experience": 2,
})

NAV_HIGHLIGHT.update({
    "profile": "growth", "timeline": "growth", "work_experience": "growth",
    "patterns": "growth", "strengths": "growth", "growth_experiments": "growth",
    "code_framework": "growth", "knowledge_methods": "growth",
    "evidence_assets": "knowledge_data", "dataset_assets": "knowledge_data",
    "project_detail": "projects", "project_timeline": "projects",
    "project_tasks": "projects", "project_evidence": "projects",
    "project_deliverables": "projects", "project_patterns": "projects",
    "workflows": "work", "execution_trace": "work", "quality_recovery": "work",
    "deliverables": "work", "skill_registry": "skills", "skill_builder": "skills",
    "skill_detail": "skills", "skill_runs": "skills", "skill_feedback": "skills", "skill_sandbox": "skills",
    "skill_versions": "skills", "evolution_history": "evolution",
    "history_metrics": "evolution", "sync": "settings", "privacy": "settings",
    "backup": "settings", "devices": "settings", "runtime": "settings",
    "project_feedback": "projects",
})

NAV_HIGHLIGHT.update({
    "growth_overview": "growth", "personal_profile": "growth", "life_timeline": "growth",
    "work_experience": "growth", "history_evidence": "growth", "repeated_patterns": "growth",
    "strength_evidence": "growth", "long_term_goals": "growth", "growth_practice": "growth",
    "growth_experiments": "growth", "personal_errors": "growth", "personal_reflections": "growth",
    "code_management": "growth", "knowledge_methods": "growth",
    "project_overview": "projects", "project_charter": "projects", "project_command": "projects", "project_timeline": "projects",
    "project_tasks": "projects", "project_decisions": "projects", "project_risks": "projects",
    "project_deliverables": "projects", "project_evidence": "projects", "project_errors": "projects",
    "project_reflections": "projects", "cross_project_experience": "projects", "project_feedback": "projects",
})


class DesktopSnapshotJob(RegistrySnapshotJob):
    """Snapshot worker used by the desktop dashboard."""


class DashboardGrowthDataJob(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, loader, db_path, project_snapshot=None, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.db_path = db_path
        self.project_snapshot = project_snapshot or {}

    def run(self):
        try:
            growth_payload = self.loader()
            payload = build_personal_control_payload(
                growth_payload, self.db_path, self.project_snapshot
            )
            self.done.emit(payload)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class LazyWorkspacePage(QWidget):
    """A workspace shell that creates its heavy content only when first opened."""

    def __init__(self, title: str, description: str, builder, parent=None):
        super().__init__(parent)
        self._builder = builder
        self._content = None
        self._loaded = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("sectionTitle")
        caption = QLabel(description)
        caption.setObjectName("mutedText")
        caption.setWordWrap(True)
        self._placeholder = QLabel("此工作区尚未加载。进入后按需创建界面；不会在主界面启动业务任务。")
        self._placeholder.setObjectName("emptyStateText")
        self._placeholder.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(caption)
        layout.addWidget(self._placeholder, 1)
        self._layout = layout

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def ensure_loaded(self):
        if self._loaded:
            return self._content
        window = self.window()
        if getattr(window, "_gm_shutting_down", False):
            return None
        content = self._builder()
        if not isinstance(content, QWidget):
            raise TypeError("Lazy workspace builder must return a QWidget")
        self._layout.removeWidget(self._placeholder)
        self._placeholder.deleteLater()
        self._layout.addWidget(content, 1)
        self._content = content
        self._loaded = True
        return content


class GrowthMentorDesktopWindow(QMainWindow):
    """Native desktop shell; no legacy page tree is constructed or inherited."""

    _gm61_native_v20 = True
    _gm61_native_v22 = True

    def __init__(self):
        validate_navigation_contract()
        super().__init__()
        self._native_router = None
        self._gm_shutting_down = False
        self.active_route = "overview"
        self.current_page = 0
        self.data: dict = {}
        self.snapshot_job: DesktopSnapshotJob | None = None
        self.dashboard_growth_job: DashboardGrowthDataJob | None = None
        self._subpage_routes = {}
        self._close_pending = False
        self.setWindowTitle("个人成长助手 2.0")
        self.resize(1440, 820)
        self.setMinimumSize(1120, 640)

        root = QWidget(self)
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_header())

        body = QWidget(root)
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.sidebar = self._build_sidebar()
        body_layout.addWidget(self.sidebar)

        center = QWidget(body)
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(8, 7, 8, 7)
        center_layout.setSpacing(6)
        self.page_header = self._build_page_heading()
        center_layout.addWidget(self.page_header)
        self.stack = QStackedWidget(center)
        self.stack.setObjectName("mainWorkspaceStack")
        center_layout.addWidget(self.stack, 1)
        body_layout.addWidget(center, 1)

        self.ai_assistant_sidebar = AIAssistantSidebar(body)
        self.ai_assistant_sidebar.mentorRequested.connect(self._open_mentor_with_prompt)
        body_layout.addWidget(self.ai_assistant_sidebar)
        root_layout.addWidget(body, 1)

        self._build_pages()
        self._apply_style()
        self.setStyleSheet(self.styleSheet() + "\n" + VISUAL_THEME_STYLE + "\n" + PERSONAL_CONTROL_STYLE)
        self.navigate("overview")
        self._build_context_dock()
        self._configure_tab_navigation()
        # BEGIN GM61_NATIVE_V20
        self._native_router = NativeWorkspaceRouter(
            self, MAIN_WORKSPACES, GrowthMentorDesktopWindow._navigate_workspace,
        )
        # END GM61_NATIVE_V20
        # Dashboard data is refreshed only after an explicit user action.
        # This keeps startup deterministic and prevents hidden background work
        # while the user is navigating or while GUI tests construct the shell.

    def _configure_tab_navigation(self) -> None:
        """Keep long documented sub-navigation usable without clipping labels."""
        for tabs in self.findChildren(QTabWidget):
            bar = tabs.tabBar()
            bar.setUsesScrollButtons(True)
            bar.setExpanding(False)
            bar.setElideMode(Qt.TextElideMode.ElideNone)
            bar.setMinimumHeight(38)
            tabs.setDocumentMode(True)

    # ------------------------------------------------------------------
    # Native shell composition.
    # ------------------------------------------------------------------
    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(194)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(10, 12, 9, 10)
        layout.setSpacing(5)
        self.nav_buttons: list[QPushButton] = []
        self.nav_routes: list[str] = []

        def add_item(item: dict, main: bool = False):
            route = item["id"]
            glyph = NAV_GLYPHS.get(route, "·")
            button = QPushButton(f"{glyph}   {item['label']}")
            button.setObjectName("navButtonMain" if main else "navButton")
            button.setCheckable(True)
            button.setMinimumHeight(39 if main else 36)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(item["description"])
            button.clicked.connect(lambda checked=False, target=route: self.navigate(target))
            self.nav_buttons.append(button)
            self.nav_routes.append(route)
            layout.addWidget(button)

        for item in MAIN_WORKSPACES:
            add_item(item, main=True)
        divider = QFrame()
        divider.setObjectName("sidebarDivider")
        divider.setFixedHeight(1)
        layout.addSpacing(7)
        layout.addWidget(divider)
        group_label = QLabel("系统资产")
        group_label.setObjectName("navGroupLabel")
        layout.addWidget(group_label)
        screenshot_asset_items = (
            {**ASSET_NAVIGATION[0], "label": "知识与方法"},
            {**ASSET_NAVIGATION[1], "label": "Skill 工坊"},
            {**ASSET_NAVIGATION[2], "label": "RSI 进化中心"},
            {**SYSTEM_NAVIGATION[0], "label": "数据与设置"},
        )
        for item in screenshot_asset_items:
            add_item(item, main=False)
        layout.addStretch(1)
        return sidebar

    def _build_header(self):
        header = QFrame()
        header.setObjectName("appTopBar")
        header.setFixedHeight(54)
        row = QHBoxLayout(header)
        row.setContentsMargins(12, 5, 12, 5)
        row.setSpacing(9)

        brand = QHBoxLayout()
        brand.setSpacing(7)
        mark = QLabel("❧")
        mark.setObjectName("topBarBrandMark")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_copy = QVBoxLayout()
        brand_copy.setSpacing(0)
        brand_name = QLabel("个人成长助手 2.0")
        brand_name.setObjectName("topBarBrandName")
        brand_sub = QLabel("GrowthMentor")
        brand_sub.setObjectName("topBarBrandSub")
        brand_copy.addWidget(brand_name)
        brand_copy.addWidget(brand_sub)
        brand.addWidget(mark)
        brand.addLayout(brand_copy)
        brand_host = QWidget()
        brand_host.setLayout(brand)
        brand_host.setFixedWidth(194)
        row.addWidget(brand_host)

        self.global_search = QLineEdit()
        self.global_search.setObjectName("globalSearch")
        self.global_search.setMinimumWidth(180)
        self.global_search.setMaximumWidth(520)
        self.global_search.setPlaceholderText("搜索经历、知识、项目、方法、人物…     Ctrl + K")
        self.global_search.returnPressed.connect(self._dispatch_search)
        row.addWidget(self.global_search, 1)

        self.quick_capture_button = QPushButton("✎  快速记录")
        self.quick_capture_button.setObjectName("primaryButton")
        self.quick_capture_button.setMinimumWidth(104)
        self.quick_capture_button.clicked.connect(self._quick_capture)
        row.addWidget(self.quick_capture_button)

        self.notifications_button = QToolButton()
        self.notifications_button.setObjectName("headerToolButton")
        self.notifications_button.setText("♧")
        self.notifications_button.setToolTip("通知")
        self.notifications_menu = QMenu(self)
        from app.desktop.workspace_actions import fill_notifications
        self.notifications_menu.aboutToShow.connect(lambda: fill_notifications(self, ROOT))
        self.notifications_button.setMenu(self.notifications_menu)
        self.notifications_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.notifications_button)

        self.sync_status = QLabel("● 本地就绪")
        self.sync_status.setObjectName("syncStatus")
        self.sync_status.setToolTip("数据读取自本机；当前没有宣称外部多端同步已完成。")
        row.addWidget(self.sync_status)

        self.context_toggle_button = QToolButton()
        self.context_toggle_button.setObjectName("headerToolButton")
        self.context_toggle_button.setText("☷")
        self.context_toggle_button.setToolTip("AI 上下文")
        self.context_toggle_button.setCheckable(True)
        row.addWidget(self.context_toggle_button)

        self.runtime_status = QLabel("等待读取")
        self.runtime_status.setObjectName("runtimeStatus")
        self.runtime_status.setMinimumWidth(72)
        self.runtime_status.setMaximumWidth(150)
        row.addWidget(self.runtime_status)

        self.refresh_button = QToolButton()
        self.refresh_button.setObjectName("headerToolButton")
        self.refresh_button.setText("↻")
        self.refresh_button.setToolTip("刷新本地只读状态")
        self.refresh_button.clicked.connect(self.refresh)
        row.addWidget(self.refresh_button)

        self.user_menu_button = QToolButton()
        self.user_menu_button.setObjectName("userAvatarButton")
        self.user_menu_button.setText("我")
        self.user_menu = QMenu(self)
        self.user_menu.addAction("系统设置", lambda: self.navigate("settings"))
        self.user_menu.addAction("关于个人成长助手", self._show_about)
        self.user_menu_button.setMenu(self.user_menu)
        self.user_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.user_menu_button)

        shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        shortcut.activated.connect(self.global_search.setFocus)
        self._search_shortcut = shortcut
        return header

    def _build_page_heading(self) -> QWidget:
        host = QWidget()
        host.setObjectName("pageHeadingHost")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(4, 0, 4, 2)
        layout.setSpacing(2)
        self.page_breadcrumb = QLabel("工作空间 / 个人总控")
        self.page_breadcrumb.setObjectName("pageBreadcrumb")
        self.page_title = QLabel("个人总控")
        self.page_title.setObjectName("pageTitle")
        self.page_description = QLabel("个人成长驾驶舱与今日重点")
        self.page_description.setObjectName("pageDescription")
        self.page_description.setWordWrap(True)
        layout.addWidget(self.page_breadcrumb)
        layout.addWidget(self.page_title)
        layout.addWidget(self.page_description)
        return host

    def _build_pages(self) -> None:
        """Build only the dashboard and the two lightweight primary workspaces.

        Work, knowledge, Skill, RSI and system panels are constructed on first
        navigation. Legacy hidden pages are not created or retained.
        """
        self._subpage_routes = {}
        self.feedback_repository = self._create_feedback_repository()

        self.overview_page = self._build_overview_page()

        self.growth_workspace = GrowthExperienceWorkspace(
            data_provider=self._load_growth_data,
        )
        self.growth_page = self.growth_workspace

        self.project_workspace = ProjectLifecycleWorkspace(
            projects_provider=lambda: self.data.get("projects", []),
            on_create_project=self._register_project_dialog,
            on_select_project=None,
            feedback_provider=self._load_project_feedback,
        )
        self.projects_page = self.project_workspace

        self.work_page = LazyWorkspacePage(
            "自主工作",
            "任务中心、AI 员工、工作流、执行轨迹、质量与恢复及交付物。进入后按需创建唯一执行工作台。",
            self._build_work_content,
        )
        self.knowledge_page = LazyWorkspacePage(
            "知识与数据",
            "知识图书馆、统一数据中心、Joplin/Markdown 来源与证据索引。未进入时不扫描、不同步。",
            self._build_knowledge_content,
        )
        self.skills_page = LazyWorkspacePage(
            "Skill 能力",
            "Skill 注册、构建、运行、错题反思、沙箱评测、版本与回滚。按需加载。",
            self._build_skills_content,
        )
        self.evolution_page = LazyWorkspacePage(
            "进化与评测",
            "统一 RSI、跨域错题与反思引用、评测集、候选发布历史和真实指标曲线。",
            self._build_evolution_content,
        )
        self.system_page = LazyWorkspacePage(
            "系统设置",
            "运行环境、模型与工具、多端设备、同步、权限隐私、备份和审计。",
            self._build_system_content,
        )

        pages = (
            self.overview_page,
            self.growth_page,
            self.projects_page,
            self.work_page,
            self.knowledge_page,
            self.skills_page,
            self.evolution_page,
            self.system_page,
        )
        for page in pages:
            self.stack.addWidget(page)

        self._lazy_pages = {
            3: self.work_page,
            4: self.knowledge_page,
            5: self.skills_page,
            6: self.evolution_page,
            7: self.system_page,
        }

    def _build_work_content(self) -> QWidget:
        from app.desktop.autonomy_panel import AutonomyWorkspace

        self.execution = AutonomyWorkspace(self)
        self.work_tabs = QTabWidget()
        self.work_tabs.setObjectName("workspaceTabs")
        self.work_tabs.addTab(self.execution, "任务中心")

        from app.desktop.native_agent_organization import NativeAgentOrganizationWorkspace
        self.ai_staff_panel = NativeAgentOrganizationWorkspace()
        self.ai_staff_panel.skill_requested.connect(lambda: self.navigate("skills"))
        self.work_tabs.addTab(self.ai_staff_panel, "AI 员工")
        self.workflow_panel = DocumentedTablePanel(
            "工作流",
            "工作流由触发器、步骤、依赖、输入输出、重试、超时和恢复点组成。",
            ("工作流", "触发器", "步骤", "依赖", "失败策略", "状态"),
            source_status="工作流目录聚合待接入",
        )
        self.work_tabs.addTab(self.workflow_panel, "工作流")
        self.execution_trace_panel = DocumentedTablePanel(
            "执行轨迹",
            "记录节点输入摘要、工具调用、结果、耗时、错误、证据和 trace_id。",
            ("时间", "任务", "节点", "工具", "耗时", "结果 / trace_id"),
            source_status="执行轨迹统一查询待接入",
        )
        self.work_tabs.addTab(self.execution_trace_panel, "执行轨迹")
        self.quality_recovery_panel = DocumentedTablePanel(
            "质量与恢复",
            "展示失败原因、重试策略、回滚动作、异常解释和恢复点；不会在 UI 中直接授予额外权限。",
            ("任务", "失败原因", "恢复策略", "重试", "回滚状态", "证据"),
            source_status="质量恢复聚合待接入",
        )
        self.work_tabs.addTab(self.quality_recovery_panel, "质量与恢复")
        self.deliverables_panel = DocumentedTablePanel(
            "交付物",
            "统一查看生成的文档、分析、报告和来源材料；交付物必须关联任务与执行记录。",
            ("交付物", "类型", "任务", "版本", "来源", "生成时间"),
            source_status="交付物索引待接入",
        )
        self.work_tabs.addTab(self.deliverables_panel, "交付物")
        self.execution.autonomy.snapshot_changed.connect(self.update_attention)
        self._subpage_routes.update({
            "ai_staff": (self.work_tabs, 1, None, 0),
            "workflows": (self.work_tabs, 2, None, 0),
            "execution_trace": (self.work_tabs, 3, None, 0),
            "quality_recovery": (self.work_tabs, 4, None, 0),
            "deliverables": (self.work_tabs, 5, None, 0),
            "work": (self.work_tabs, 0, None, 0),
        })
        return self.work_tabs

    def _build_knowledge_content(self) -> QWidget:
        from app.desktop.data_center_panel import DataCenterPanel
        from app.desktop.historical_mentor_panel import HistoricalMentorPanel
        from app.desktop.mao_rsi_panel import MaoRSIPanel

        self.historical_tabs = QTabWidget()
        self.historical_mentors = HistoricalMentorPanel()
        self.mao_rsi_panel = MaoRSIPanel()
        self.historical_tabs.addTab(self.historical_mentors, "人物档案与成长轨迹")
        self.historical_tabs.addTab(self.mao_rsi_panel, "毛泽东与《毛选》")

        self.data_center = DataCenterPanel(ROOT)
        self.knowledge_assets = KnowledgeAssetsPanel(self.historical_tabs, self.data_center)
        self.evidence_assets_panel = DocumentedTablePanel(
            "证据中心",
            "统一检索原始来源、段落/页码/时间位置、可信状态，以及与个人经历、项目和 Skill 的关联。",
            ("来源 ID", "来源类型", "证据位置", "关联对象", "可信状态", "哈希"),
            source_status="证据索引聚合待接入",
        )
        self.dataset_assets_panel = DocumentedTablePanel(
            "数据集资产",
            "登记数据集版本、来源组、哈希、分区、样本来源和评测运行；数据集资产与知识内容分开管理。",
            ("数据集", "版本", "来源组", "分区", "样本数", "哈希"),
            source_status="数据集资产索引待接入",
        )
        self.knowledge_assets.tabs.addTab(self.evidence_assets_panel, "证据中心")
        self.knowledge_assets.tabs.addTab(self.dataset_assets_panel, "数据集资产")
        self._subpage_routes.update({
            "knowledge_data": (self.knowledge_assets.tabs, 0, None, 0),
            "evidence_assets": (self.knowledge_assets.tabs, 2, None, 0),
            "dataset_assets": (self.knowledge_assets.tabs, 3, None, 0),
            "knowledge": (self.knowledge_assets.tabs, 0, self.knowledge_assets.library_tabs, 0),
            "books": (self.knowledge_assets.tabs, 0, self.knowledge_assets.library_tabs, 1),
            "historical": (self.knowledge_assets.tabs, 0, self.knowledge_assets.library_tabs, 2),
            "data_center": (self.knowledge_assets.tabs, 1, self.knowledge_assets.data_tabs, 0),
            "joplin": (self.knowledge_assets.tabs, 1, self.knowledge_assets.data_tabs, 1),
        })
        return self.knowledge_assets

    def _build_skills_content(self) -> QWidget:
        self.skill_tabs = QTabWidget()
        self.skill_tabs.setObjectName("visualTabs")
        self.skill_overview_panel = SkillCenterPanel()
        self.skill_tabs.addTab(self.skill_overview_panel, "能力概览")
        self.skill_overview_panel.open_builder.connect(lambda: self.skill_tabs.setCurrentIndex(3))
        self.skill_registry_panel = DocumentedTablePanel(
            "Skill 注册库",
            "展示名称、来源、输入输出契约、权限、版本、测试状态和发布状态。",
            ("Skill", "来源", "输入契约", "输出契约", "权限", "当前版本"),
            source_status="持久化 Skill Registry 待接入",
        )
        self.skill_tabs.addTab(self.skill_registry_panel, "Skill 注册库")
        self.skill_detail_panel = DocumentedTablePanel(
            "Skill 详情",
            "查看选中 Skill 的来源经验、输入输出契约、最小权限、质量标准、运行统计和当前版本。",
            ("字段", "内容", "来源引用", "验证状态"),
            source_status="Skill 详情查询待接入",
        )
        self.skill_tabs.addTab(self.skill_detail_panel, "Skill 详情")
        self.skill_builder_panel = SkillBuilderPanel()
        self.skill_tabs.addTab(self.skill_builder_panel, "Skill 工坊")
        self.skill_runs_panel = DocumentedTablePanel(
            "Skill 执行记录",
            "每次运行关联 skill_id、skill_version、task_id、run_id、输入输出、耗时、成本和证据。",
            ("时间", "Skill", "版本", "任务 / run_id", "耗时", "结果"),
            source_status="Skill 运行账本待接入",
        )
        self.skill_tabs.addTab(self.skill_runs_panel, "执行记录")
        self.skill_feedback_panel = FeedbackWorkspacePanel("skill")
        self.skill_tabs.addTab(self.skill_feedback_panel, "Skill 错题本与反思")
        self.skill_sandbox_panel = DocumentedTablePanel(
            "沙箱与独立评测",
            "候选 Skill 必须通过静态扫描、权限测试、固定回归集和独立 Holdout。",
            ("候选版本", "回归集", "Holdout", "安全检查", "质量变化", "决策"),
            source_status="Skill 沙箱与独立评测待接入",
        )
        self.skill_tabs.addTab(self.skill_sandbox_panel, "沙箱与评测")
        self.skill_versions_panel = DocumentedTablePanel(
            "版本历史与回滚",
            "保留版本差异、修改理由、关联错题、评测报告、发布/拒绝和回滚记录。",
            ("版本", "父版本", "修改理由", "评测结果", "发布时间", "状态"),
            source_status="Skill 版本 Registry 待接入",
        )
        self.skill_tabs.addTab(self.skill_versions_panel, "版本与回滚")
        self._subpage_routes.update({
            "skills": (self.skill_tabs, 0, None, 0),
            "skill_registry": (self.skill_tabs, 1, None, 0),
            "skill_detail": (self.skill_tabs, 2, None, 0),
            "skill_builder": (self.skill_tabs, 3, None, 0),
            "skill_runs": (self.skill_tabs, 4, None, 0),
            "skill_feedback": (self.skill_tabs, 5, None, 0),
            "skill_sandbox": (self.skill_tabs, 6, None, 0),
            "skill_versions": (self.skill_tabs, 7, None, 0),
        })
        return self.skill_tabs

    def _build_evolution_content(self) -> QWidget:
        self.evolution_tabs = QTabWidget()
        self.evolution_tabs.setObjectName("visualTabs")
        from app.desktop.unified_rsi_panel import UnifiedRSIPanel
        self.unified_rsi = UnifiedRSIPanel(ROOT)
        self.evolution_tabs.addTab(self.unified_rsi, "统一 RSI")
        self.evolution_feedback_panel = FeedbackWorkspacePanel(None)
        self.evolution_tabs.addTab(self.evolution_feedback_panel, "跨域错题与反思引用")
        self.evaluation_dataset_panel = EvaluationDatasetPanel()
        self.evolution_tabs.addTab(self.evaluation_dataset_panel, "评测集管理")
        self.evolution_history_panel = DocumentedTablePanel(
            "进化历史",
            "展示 RSI 候选、独立评测、发布/拒绝、监测和回滚；每条轨迹保留 cycle_id 与来源引用。",
            ("时间", "cycle_id", "候选", "评测", "决策", "版本"),
            source_status="RSI 历史查询待接入",
        )
        self.evolution_tabs.addTab(self.evolution_history_panel, "候选与发布历史")
        self._subpage_routes.update({
            "evolution": (self.evolution_tabs, 0, None, 0),
            "rsi": (self.evolution_tabs, 0, None, 0),
            "feedback": (self.evolution_tabs, 1, None, 0),
            "evaluation": (self.evolution_tabs, 2, None, 0),
            "evolution_history": (self.evolution_tabs, 3, None, 0),
            "history_metrics": (self.evolution_tabs, 0, self.unified_rsi.tabs, 0),
        })
        return self.evolution_tabs

    def _build_system_content(self) -> QWidget:
        self.system_tabs = QTabWidget()
        self.system_tabs.setObjectName("workspaceTabs")
        runtime = DocumentedTablePanel(
            "运行环境",
            "显示 Python、GPU、本地模型和运行依赖的真实状态；点击刷新后才读取。",
            ("组件", "版本 / 状态", "来源", "检查时间"),
            source_status="尚未读取",
        )
        overview = DocumentedTablePanel(
            "系统概览",
            "系统配置和运行状态的只读总览。",
            ("项目", "当前值", "来源", "状态"),
            source_status="尚未读取",
        )
        audit = DocumentedTablePanel(
            "运行审计",
            "模块完整性、运行记录和项目注册表审计。",
            ("时间", "对象", "操作", "结果", "校验", "来源"),
            source_status="审计聚合待接入",
        )
        self.system_tabs.addTab(runtime, "运行环境")
        self.system_tabs.addTab(overview, "系统概览")
        self.system_tabs.addTab(audit, "运行审计")
        self.system_tabs.addTab(ModelRoutingPanel(), "模型与工具")
        self.system_tabs.addTab(PlatformInterfacePanel(FUTURE_CLIENT_INTERFACES), "多端设备")
        self.system_tabs.addTab(DocumentedTablePanel(
            "同步队列",
            "查看多端变更、同步游标、失败重试和冲突；未接入同步服务前不展示虚构队列。",
            ("时间", "设备", "变更类型", "状态", "重试次数", "冲突"),
            source_status="同步服务待接入",
        ), "同步队列")
        self.system_tabs.addTab(DocumentedTablePanel(
            "权限与隐私",
            "展示数据访问范围、模型路由、外部服务授权和隐私策略。权限变更必须经过现有授权服务。",
            ("主体", "资源", "权限", "授权来源", "有效期", "状态"),
            source_status="权限审计聚合待接入",
        ), "权限与隐私")
        self.system_tabs.addTab(DocumentedTablePanel(
            "备份与审计",
            "查看数据库备份、文件完整性、审计事件和恢复记录；本页面不自动删除或覆盖任何数据。",
            ("时间", "对象", "操作", "结果", "校验", "来源"),
            source_status="备份审计聚合待接入",
        ), "备份与审计")
        self._subpage_routes.update({
            "settings": (self.system_tabs, 0, None, 0),
            "runtime": (self.system_tabs, 0, None, 0),
            "audit": (self.system_tabs, 2, None, 0),
            "model_tools": (self.system_tabs, 3, None, 0),
            "devices": (self.system_tabs, 4, None, 0),
            "sync": (self.system_tabs, 5, None, 0),
            "privacy": (self.system_tabs, 6, None, 0),
            "backup": (self.system_tabs, 7, None, 0),
        })
        return self.system_tabs

    def _build_overview_page(self) -> QWidget:
        page = PersonalControlWorkspace(self)
        page.navigateRequested.connect(self.navigate)
        page.mentorRequested.connect(self._open_mentor_with_prompt)
        page.refreshRequested.connect(self.refresh)
        self.personal_control_workspace = page
        return page

    # ------------------------------------------------------------------
    # Navigation and dashboard actions.
    # ------------------------------------------------------------------
    def navigate(self, route_or_index) -> None:
        if self._native_router is None:
            return self._navigate_workspace(route_or_index)
        return self._native_router.navigate(route_or_index)

    def _navigate_workspace(self, route_or_index) -> None:
        if isinstance(route_or_index, int):
            index = max(0, min(route_or_index, len(MAIN_WORKSPACES) - 1))
            route = MAIN_WORKSPACES[index]["id"]
        else:
            route = str(route_or_index)
        if route not in ROUTE_TO_PAGE:
            return

        self.active_route = route
        self.current_page = ROUTE_TO_PAGE[route]
        page = self.stack.widget(self.current_page)
        if isinstance(page, LazyWorkspacePage):
            page.ensure_loaded()
            self._configure_tab_navigation()
        self.stack.setCurrentIndex(self.current_page)
        is_overview = route == "overview"
        self.page_header.setVisible(not is_overview)
        self.ai_assistant_sidebar.setVisible(is_overview)

        growth_aliases = {
            "growth": "growth_overview", "profile": "personal_profile",
            "timeline": "life_timeline", "work_experience": "work_experience",
            "patterns": "repeated_patterns", "strengths": "strength_evidence",
            "growth_experiments": "growth_experiments", "code_framework": "code_management",
            "knowledge_methods": "knowledge_methods", "errorbook": "personal_errors",
        }
        project_aliases = {
            "projects": "project_overview", "project_detail": "project_command",
            "project_timeline": "project_timeline", "project_tasks": "project_tasks",
            "project_evidence": "project_evidence", "project_deliverables": "project_deliverables",
            "project_patterns": "cross_project_experience", "project_feedback": "project_errors",
        }
        if route in growth_aliases:
            self.growth_workspace.open_page(growth_aliases[route])
        elif route in self.growth_workspace.routes:
            self.growth_workspace.open_page(route)
        elif route in project_aliases:
            self.project_workspace.open_page(project_aliases[route])
        elif route in self.project_workspace.routes:
            self.project_workspace.open_page(route)
        else:
            target = self._subpage_routes.get(route)
            if target:
                outer_tabs, outer_index, inner_tabs, inner_index = target
                outer_tabs.setCurrentIndex(outer_index)
                if inner_tabs is not None:
                    inner_tabs.setCurrentIndex(inner_index)

        if route in {"audit", "model_tools", "devices", "sync", "privacy", "backup", "runtime", "settings"}:
            if hasattr(self, "system_tabs"):
                self.system_tabs.setCurrentIndex({
                    "settings": 0, "runtime": 0, "audit": 2, "model_tools": 3,
                    "devices": 4, "sync": 5, "privacy": 6, "backup": 7,
                }[route])

        meta = ROUTE_META.get(route, ROUTE_META.get(NAV_HIGHLIGHT.get(route, "overview")))
        self.page_title.setText(meta["label"])
        self.page_description.setText(meta["description"])
        if route in {item["id"] for item in MAIN_WORKSPACES}:
            group = "工作空间"
        elif route in {item["id"] for item in ASSET_NAVIGATION} or route in {
            "knowledge", "joplin", "data_center", "books", "historical",
            "evidence_assets", "dataset_assets", "ai_staff", "skill_registry", "skill_detail",
            "skill_builder", "skill_runs", "skill_feedback",
            "skill_sandbox", "skill_versions", "feedback", "evaluation",
            "evolution_history", "history_metrics",
        }:
            group = "我的资产"
        else:
            group = "系统管理" if route in {
                "settings", "audit", "model_tools", "devices", "sync", "privacy", "backup", "runtime"
            } else "工作空间"
        self.page_breadcrumb.setText(f"{group} / {meta['label']}")
        highlighted = route if route in self.nav_routes else NAV_HIGHLIGHT.get(route, route)
        for button, button_route in zip(self.nav_buttons, self.nav_routes):
            button.setChecked(button_route == highlighted)

    def refresh(self) -> None:
        """Refresh existing project/runtime and cognition records in read-only workers."""
        if self._gm_shutting_down:
            return
        content = getattr(self, "_gm22_native_content", None)
        if content is not None and self.stack.currentWidget() is content:
            content.refresh_current()
        if self.snapshot_job is not None and self.snapshot_job.isRunning():
            return
        self.refresh_button.setEnabled(False)
        self.runtime_status.setText("正在读取本地状态…")
        self.snapshot_job = DesktopSnapshotJob(self)
        self.snapshot_job.setObjectName("personalControlSnapshotJob")
        self.snapshot_job.done.connect(self._snapshot_done)
        self.snapshot_job.failed.connect(self._snapshot_failed)
        self.snapshot_job.finished.connect(
            lambda: self.refresh_button.setEnabled(not self._gm_shutting_down)
        )
        self.snapshot_job.start()


    def _start_dashboard_growth_job(self, project_snapshot: dict | None = None) -> None:
        if self._gm_shutting_down:
            return
        if self.dashboard_growth_job is not None and self.dashboard_growth_job.isRunning():
            self._pending_dashboard_snapshot = project_snapshot or self.data
            if not getattr(self, "_growth_finished_hooked", False):
                self._growth_finished_hooked = True
                self.dashboard_growth_job.finished.connect(self._run_pending_dashboard_growth)
            return
        self.dashboard_growth_job = DashboardGrowthDataJob(
            self._load_growth_data,
            self.feedback_repository.db_path,
            project_snapshot or self.data,
            self,
        )
        self.dashboard_growth_job.setObjectName("personalControlGrowthDataJob")
        self.dashboard_growth_job.done.connect(self._growth_dashboard_done)
        self.dashboard_growth_job.failed.connect(self._growth_dashboard_failed)
        self.dashboard_growth_job.start()

    def _run_pending_dashboard_growth(self) -> None:
        self._growth_finished_hooked = False
        pending = getattr(self, "_pending_dashboard_snapshot", None)
        self._pending_dashboard_snapshot = None
        if pending is not None and not self._gm_shutting_down:
            self._start_dashboard_growth_job(pending)

    def _snapshot_failed(self, error: str) -> None:
        """Report background refresh failures inline; never open a modal dialog.

        This callback runs on the GUI thread after a worker emits ``failed``.
        A modal QMessageBox here blocks the event loop and can deadlock offscreen
        tests or unattended desktop startup. The user can inspect the tooltip
        and retry through the existing refresh button.
        """
        if self._gm_shutting_down:
            return
        detail = str(error or "未知错误")
        self.runtime_status.setText("读取失败 · 可重试")
        self.runtime_status.setToolTip("本机状态读取失败。点击顶部刷新按钮重试。\n" + detail)
        if hasattr(self, "personal_control_workspace"):
            self.personal_control_workspace.set_error(
                "本机项目状态读取失败；没有使用演示数据填充界面。" + detail[:180]
            )
        # Growth records are an independent read-only source. Continue loading
        # them even when the project/runtime snapshot is unavailable.
        self._start_dashboard_growth_job(self.data)

    def update_attention(self, data: dict) -> None:
        if self._gm_shutting_down:
            return
        if hasattr(self, "personal_control_workspace"):
            self.personal_control_workspace.set_autonomy_snapshot(data or {})

    def _growth_dashboard_done(self, payload: dict) -> None:
        if self._gm_shutting_down:
            return
        if hasattr(self, "personal_control_workspace"):
            self.personal_control_workspace.set_dashboard_payload(payload)

    def _growth_dashboard_failed(self, error: str) -> None:
        if self._gm_shutting_down:
            return
        if hasattr(self, "personal_control_workspace"):
            self.personal_control_workspace.set_error(
                "成长数据读取失败；没有使用演示数据填充界面。" + str(error)[:180]
            )

    def _open_mentor_with_prompt(self, prompt: str) -> None:
        self._open_mentor()
        if hasattr(self, "mentor_chat"):
            self.mentor_chat.message.setPlainText(str(prompt or ""))
            self.mentor_chat.message.setFocus()

    def _register_project_dialog(self) -> None:
        register_project_dialog(self, register_project)

    def closeEvent(self, event):  # noqa: N802
        """Close without blocking the GUI thread while read-only workers finish."""
        begin_shutdown(self)
        threads = self.findChildren(QThread)

        # Connect before checking isRunning() so a worker cannot finish in the
        # small gap between the state check and signal registration.
        if not self._close_pending:
            self._close_pending = True
            for thread in threads:
                try:
                    thread.finished.connect(self._retry_close_after_workers)
                except RuntimeError:
                    continue

        running = []
        for thread in threads:
            try:
                if thread.isRunning():
                    running.append(thread)
            except RuntimeError:
                continue

        if running:
            self.runtime_status.setText("后台读取正在安全结束…")
            self.runtime_status.setToolTip(
                "窗口将在后台只读任务结束后自动关闭；不会强制终止工作线程。"
            )
            event.ignore()
            return

        event.accept()

    def _retry_close_after_workers(self) -> None:
        if self._gm_shutting_down:
            QTimer.singleShot(0, self.close)

    def _snapshot_done(self, data: dict) -> None:
        if self._gm_shutting_down:
            return
        self.data = data
        projects = data.get("projects") or []
        summary = project_summary(projects)
        hardware = data.get("hardware") or {}
        loaded = hardware.get("ollama_loaded_models") or []
        self.runtime_status.setText(
            f"项目 {summary['total']} · Python {hardware.get('python') or '未知'}"
        )
        self.runtime_status.setToolTip(
            "本机状态：" + ("Ollama 可用" if hardware.get("ollama_status") == "available" else "Ollama 未连接")
            + "；已加载模型：" + (", ".join(x.get("name", "?") for x in loaded) or "无")
        )
        if hasattr(self, "personal_control_workspace"):
            self.personal_control_workspace.set_project_snapshot(data)
        self.project_workspace.refresh_projects(projects)
        self.project_workspace.refresh_feedback()
        self._start_dashboard_growth_job(data)

    @staticmethod
    def _create_feedback_repository():
        return FeedbackRepository(feedback_database_path())

    def _load_growth_data(self):
        """Read the existing my_growth session; this function never writes data."""
        from app.desktop.cognition_bridge import load_growth_session
        from app.desktop.data import load_cognition

        session_id = "my_growth"
        personal_repo = self.feedback_repository
        personal_errors = []
        personal_reflections = []
        feedback_read_error = ""
        if personal_repo.db_path.exists():
            try:
                personal_errors = personal_repo.list_errors("personal")
                personal_reflections = personal_repo.list_reflections("personal")
            except Exception as exc:
                feedback_read_error = f"{type(exc).__name__}: {exc}"
        growth_payload = {}
        cognition_payload = {}
        growth_read_error = ""
        cognition_read_error = ""
        try:
            growth_payload = load_growth_session(session_id)
        except Exception as exc:
            growth_read_error = f"{type(exc).__name__}: {exc}"
        try:
            cognition_payload = load_cognition(session_id)
        except Exception as exc:
            cognition_read_error = f"{type(exc).__name__}: {exc}"
        return {
            "session_id": session_id,
            "growth": growth_payload,
            "cognition": cognition_payload,
            "personal_errors": personal_errors,
            "personal_reflections": personal_reflections,
            "feedback_read_error": feedback_read_error,
            "growth_read_error": growth_read_error,
            "cognition_read_error": cognition_read_error,
        }

    def _load_project_feedback(self):
        repo = self.feedback_repository
        if not repo.db_path.exists():
            return {"errors": [], "reflections": []}
        try:
            return {
                "errors": repo.list_errors("project"),
                "reflections": repo.list_reflections("project"),
            }
        except Exception as exc:
            return {"errors": [], "reflections": [], "read_error": f"{type(exc).__name__}: {exc}"}

    def _open_growth_tab(self, outer_index: int, inner_index: int | None = None):
        # Dashboard shortcuts now target the V1.2 workspace pages.
        route = "long_term_goals" if inner_index == 1 else "growth_overview"
        self.navigate(route)

    def _open_mentor(self):
        self.navigate("growth")
        open_mentor_dialog(self)

    def _build_context_dock(self):
        self.context_dock = QDockWidget("AI 上下文", self)
        self.context_dock.setObjectName("aiContextDock")
        self.context_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.context_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.context_dock.setWidget(ContextInformationPanel())
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.context_dock)
        self.context_dock.hide()
        self.context_toggle_button.toggled.connect(self.context_dock.setVisible)
        self.context_dock.visibilityChanged.connect(self.context_toggle_button.setChecked)

    def _show_about(self):
        QMessageBox.information(
            self,
            "关于个人成长助手",
            "个人成长助手 2.0\n电脑端深度工作台\n"
            "主工作空间、资产中心和系统管理按 V2.3 产品架构组织。",
        )

    def _quick_capture(self, checked=False, *, tab=0):
        from app.desktop.experience_dialog import ExperienceDialog

        dialog = ExperienceDialog(ROOT, self)
        dialog.tabs.setCurrentIndex(tab)
        dialog.changed.connect(self._records_changed)
        result = dialog.exec()
        dialog.deleteLater()
        if result == 2:
            self._open_mentor()

    def _records_changed(self):
        content = getattr(self, "_gm22_native_content", None)
        if content is not None and self.stack.currentWidget() is content:
            content.refresh_current()
        self._start_dashboard_growth_job()

    def _dispatch_search(self):
        query = self.global_search.text().strip()
        if not query:
            return
        from app.desktop.workspace_actions import find_records

        find_records(self, ROOT, query)
        self.global_search.clear()

    def _apply_style(self) -> None:
        self.setStyleSheet(r"""
            QWidget {
                background: #F5F8F5;
                color: #19392D;
                font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif;
                font-size: 13px;
            }
            QMainWindow { background: #F5F8F5; }
            QFrame#sidebar {
                background: #FFFFFF;
                border: 1px solid #E8EEE9;
                border-radius: 16px;
            }
            QLabel#brandMark {
                background: #087B50;
                color: #FFFFFF;
                border-radius: 12px;
                min-width: 42px; max-width: 42px;
                min-height: 42px; max-height: 42px;
                font-size: 22px; font-weight: 800;
            }
            QLabel#brandName { color: #173A2D; font-size: 16px; font-weight: 750; }
            QLabel#brandSub { color: #83958B; font-size: 10px; }
            QLabel#navGroupLabel {
                color: #91A198; font-size: 10px; font-weight: 700;
                padding: 7px 9px 2px 9px;
            }
            QPushButton#navButtonMain, QPushButton#navButton {
                text-align: left; color: #4E6258; background: transparent;
                border: 1px solid transparent; border-radius: 9px;
                padding: 8px 11px; font-size: 13px;
            }
            QPushButton#navButtonMain { font-weight: 650; }
            QPushButton#navButtonMain:hover, QPushButton#navButton:hover {
                background: #F1F7F3; color: #126B49;
            }
            QPushButton#navButtonMain:checked, QPushButton#navButton:checked {
                background: #E5F4EB; color: #087B50; border: 1px solid #CDE8D8;
                font-weight: 750;
            }
            QFrame#sidebarLocalBox { background: #F2F8F4; border: 1px solid #E2EEE6; border-radius: 10px; }
            QLabel#sidebarLocalTitle { color: #176B49; font-size: 11px; font-weight: 700; }
            QLabel#sidebarLocalDetail { color: #809087; font-size: 10px; }
            QLabel#profileAvatar {
                background: #E2F2E8; color: #087B50; border-radius: 18px;
                min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px;
                font-weight: 750;
            }
            QLabel#profileName { color: #29483B; font-size: 12px; font-weight: 700; }
            QLabel#profileTier { color: #92A198; font-size: 10px; }
            QLabel#pageTitle { color: #183D2E; font-size: 18px; font-weight: 750; }
            QLabel#pageDescription { color: #819187; font-size: 10px; }
            QLabel#pageBreadcrumb { color: #9AA89F; font-size: 9px; }
            QLabel#syncStatus { color: #6E8578; font-size: 9px; padding: 4px 7px; background: #EEF6F0; border-radius: 7px; }
            QToolButton#headerToolButton { background: #FFFFFF; color: #315344; border: 1px solid #E1EAE3; border-radius: 8px; padding: 7px 9px; }
            QToolButton#headerToolButton:hover, QToolButton#headerToolButton:checked { background: #EAF5EE; color: #087B50; }
            QDockWidget#aiContextDock { background: #FFFFFF; color: #214B38; }
            QDockWidget#aiContextDock::title { background: #EFF6F1; padding: 8px; font-weight: 700; }
            QFrame#documentedPageIntro { background: #F1F8F3; border: 1px solid #DFECE3; border-radius: 12px; }
            QLabel#documentedSourceStatus { color: #8A7B3C; font-size: 10px; }
            QLabel#documentedEmptyState { color: #93A198; background: #FAFCFA; border: 1px dashed #DDE8E0; border-radius: 8px; }
            QLabel#runtimeStatus { color: #688174; font-size: 10px; }
            QLineEdit#globalSearch {
                background: #FFFFFF; border: 1px solid #E2EAE4; border-radius: 11px;
                padding: 10px 14px; color: #244536; selection-background-color: #B7E3C9;
            }
            QLineEdit#globalSearch:focus { border: 1px solid #8AC5A2; }
            QPushButton#primaryButton {
                background: #087B50; color: #FFFFFF; border: 1px solid #087B50;
                border-radius: 9px; padding: 9px 15px; font-weight: 700;
            }
            QPushButton#primaryButton:hover { background: #096A47; }
            QPushButton#secondaryButton {
                background: #FFFFFF; color: #315344; border: 1px solid #E1EAE3;
                border-radius: 9px; padding: 8px 13px;
            }
            QPushButton#secondaryButton:hover { background: #F0F7F2; }
            QPushButton#textButton {
                color: #087B50; background: transparent; border: 0;
                text-align: left; padding: 5px 0; font-weight: 700;
            }
            QPushButton#textButton:hover { color: #075D3D; }
            QFrame#dashboardCard, QFrame#statusCard, QFrame#sectionCard {
                background: #FFFFFF; border: 1px solid #E8EEE9; border-radius: 14px;
            }
            QLabel#dashboardCardTitle { color: #234638; font-size: 14px; font-weight: 750; }
            QLabel#dashboardCardSubtitle { color: #8A9A91; font-size: 10px; }
            QLabel#summaryValue { color: #214C39; font-size: 15px; font-weight: 750; }
            QLabel#dashboardBodyText { color: #61766B; font-size: 12px; line-height: 1.4; }
            QLabel#emptyStateText { color: #9AA9A0; font-size: 11px; }
            QLabel#feedbackEmptyState {
                color: #74877C; background: #F8FBF9; border: 1px dashed #D9E7DD;
                border-radius: 10px; padding: 24px; font-size: 12px;
            }
            QLabel#documentedEmptyState {
                color: #74877C; background: #F8FBF9; border: 1px dashed #D9E7DD;
                border-radius: 10px; padding: 20px; font-size: 12px;
            }
            QLabel#dashboardFootnote { color: #92A198; font-size: 10px; padding: 2px 5px; }
            QLabel#cardTitle { color: #82938A; font-size: 10px; }
            QLabel#cardValue { color: #1B4B37; font-size: 24px; font-weight: 800; }
            QLabel#cardDetail { color: #92A198; font-size: 9px; }
            QFrame#heroBanner { border: 1px solid #DDEDE3; border-radius: 18px; }
            QLabel#heroEyebrow { color: #397A5B; font-size: 10px; font-weight: 750; }
            QLabel#heroTitle { color: #16442F; font-size: 22px; font-weight: 800; }
            QLabel#heroSubtitle { color: #527965; font-size: 12px; }
            QFrame#heroDateBox { background: rgba(255,255,255,190); border: 1px solid #E3EEE6; border-radius: 11px; }
            QLabel#heroDateTitle { color: #789084; font-size: 10px; }
            QLabel#heroDateValue { color: #315745; font-size: 11px; font-weight: 700; }
            QFrame#noticePanel { background: #EFF8F2; border: 1px solid #DCEDE2; border-radius: 13px; }
            QLabel#sectionTitle { color: #214B38; font-size: 17px; font-weight: 750; }
            QLabel#mutedText { color: #73867B; }
            QLabel#foundationTitle { color: #284A3B; font-size: 11px; font-weight: 700; }
            QLabel#foundationDetail { color: #70847A; font-size: 10px; }
            QFrame#statusLine { background: #F8FBF9; border: 1px solid #ECF1ED; border-radius: 9px; }
            QLabel#statusLineTitle { color: #315342; font-size: 11px; font-weight: 700; }
            QLabel#statusLineDetail { color: #84958B; font-size: 9px; }
            QLabel#statusPill_success {
                background: #E3F4E9; color: #14764C; border-radius: 9px;
                padding: 4px 8px; font-size: 9px; font-weight: 700;
            }
            QLabel#statusPill_pending {
                background: #F4F3E9; color: #8A7B3C; border-radius: 9px;
                padding: 4px 8px; font-size: 9px; font-weight: 700;
            }
            QTabWidget::pane { background: #FFFFFF; border: 1px solid #E6ECE7; border-radius: 11px; top: -1px; }
            QTabBar::tab {
                background: #F1F6F2; color: #71847A; border: 1px solid #E6ECE7;
                padding: 8px 10px; margin-right: 3px; font-size: 11px;
                border-top-left-radius: 8px; border-top-right-radius: 8px;
            }
            QTabBar::tab:selected { background: #FFFFFF; color: #087B50; font-weight: 750; border-bottom-color: #FFFFFF; }
            QTabBar::tab:hover { color: #087B50; }
            QLineEdit, QPlainTextEdit, QTextEdit, QTableWidget, QComboBox, QSpinBox {
                background: #FFFFFF; color: #284638; border: 1px solid #DFE8E1;
                border-radius: 7px; padding: 7px; selection-background-color: #B9E3C8;
            }
            QHeaderView::section { background: #F0F6F1; color: #526B5D; border: 0; padding: 8px; font-weight: 700; }
            QTableWidget { gridline-color: #EDF2EE; alternate-background-color: #FAFCFA; }
            QPushButton {
                background: #F4F8F5; color: #315343; border: 1px solid #E1EAE3;
                border-radius: 7px; padding: 7px 10px;
            }
            QPushButton:hover { background: #EAF5EE; }
            QPushButton:disabled { color: #A8B4AC; background: #F5F7F5; }
            QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
            QScrollBar::handle:vertical { background: #CFDDD3; border-radius: 4px; min-height: 28px; }
            QScrollBar::handle:vertical:hover { background: #AFC8B8; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
            QScrollBar::handle:horizontal { background: #CFDDD3; border-radius: 4px; min-width: 28px; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            QFrame#gmPanel, QFrame#gmStatCard { background: #FFFFFF; border: 1px solid #E7EEE8; border-radius: 13px; }
            QLabel#gmPanelTitle { color: #234638; font-size: 12px; font-weight: 750; }
            QLabel#gmPageHeading { color: #183D2E; font-size: 17px; font-weight: 750; }
            QLabel#gmMuted, QLabel#gmSourceStatus { color: #829188; font-size: 10px; }
            QFrame#gmEmptyState { background: #FAFCFA; border: 1px dashed #DCE8DF; border-radius: 10px; }
            QLabel#gmEmptyTitle { color: #61786B; font-size: 11px; font-weight: 650; }
            QLabel#gmStatValue { color: #1B6F49; font-size: 20px; font-weight: 800; }
            QToolButton#gmWorkspaceGroupButton { background: #F0F5F1; color: #71847A; border: 1px solid #E4ECE5; border-radius: 16px; padding: 7px 11px; font-size: 10px; }
            QToolButton#gmWorkspaceGroupButton:checked { background: #087B50; color: #FFFFFF; border-color: #087B50; font-weight: 750; }
            QToolButton#gmWorkspacePageButton { background: transparent; color: #71847A; border: 0; border-radius: 14px; padding: 6px 10px; font-size: 10px; }
            QToolButton#gmWorkspacePageButton:checked { background: #E5F4EB; color: #087B50; font-weight: 750; }
            QLabel#gmStage { background: #F0F4F0; color: #849187; border-radius: 7px; padding: 5px; font-size: 9px; }
            QLabel#gmStageDone { background: #E4F3E8; color: #22774D; border-radius: 7px; padding: 5px; font-size: 9px; }
            QLabel#gmStageCurrent { background: #0B8055; color: #FFFFFF; border-radius: 7px; padding: 5px; font-size: 9px; font-weight: 700; }
            QLabel#gmBadge_green { background: #E3F4E9; color: #14764C; border-radius: 8px; font-size: 9px; }
            QLabel#gmBadge_gold { background: #FFF4E0; color: #9B752F; border-radius: 8px; font-size: 9px; }
            QLabel#gmBadge_red { background: #F9EAE8; color: #A95753; border-radius: 8px; font-size: 9px; }
            QListWidget#gmProjectList, QListWidget#gmRecordList { background: #FFFFFF; border: 1px solid #E7EEE8; border-radius: 8px; padding: 5px; }
            QListWidget#gmProjectList::item, QListWidget#gmRecordList::item { padding: 8px; border-bottom: 1px solid #EEF2EE; }
            QListWidget#gmProjectList::item:selected, QListWidget#gmRecordList::item:selected { background: #E7F4EB; color: #0A744B; border-radius: 6px; }
            QPlainTextEdit#gmRecordDetail { background: #FBFCFB; border: 1px solid #E7EEE8; border-radius: 8px; }
            QTableWidget#gmRecordTable { background: #FFFFFF; border: 1px solid #E7EEE8; border-radius: 8px; }
        """)


__all__ = ["GrowthMentorDesktopWindow"]
