"""V1.2 native Project Lifecycle workspace.

The project registry is populated from the existing read-only application
snapshot. Event, task, decision, risk, deliverable and feedback views remain
explicitly empty until their authoritative repositories are injected.
"""
from __future__ import annotations
from app.core.paths import get_data_dir

import sqlite3
from typing import Any, Callable, Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout, QWidget,
)

from app.desktop.workspace_ui_common import (
    GroupedWorkspace, EmptyState, PanelCard, RecordBrowser, RiskMatrixWidget, StageStrip,
    muted_label, scroll_page, stat_card,
)
from app.desktop.native_project_visuals import (
    ProjectTimelineWorkspace, ProjectGanttWorkspace, ProjectDeliverableWorkspace,
)
from app.desktop.project_event_readonly import read_project_events
from app.desktop.data import ROOT


PROJECT_TYPE_LABELS = {
    "research": "科研",
    "engineering": "工程",
    "learning": "学习",
    "work": "工作",
    "business": "创业",
    "personal": "个人事务",
    "general": "综合",
}


PROJECT_STAGES = (
    "机会发现", "初步调查", "立项论证", "项目规划",
    "执行开发", "测试验证", "成果交付", "复盘追踪",
)

PROJECT_GROUPS = (
    ("项目组合", "项目组合", ("project_overview",)),
    ("项目起源", "项目起源", ("project_charter",)),
    ("项目执行", "项目执行", ("project_command", "project_timeline", "project_tasks", "project_decisions", "project_risks")),
    ("项目交付与复盘", "项目交付与复盘", ("project_deliverables", "project_evidence", "project_errors", "project_reflections", "cross_project_experience")),
)

PROJECT_PAGES = (
    {"id": "project_overview", "title": "项目总览", "description": "项目列表、生命周期阶段、真实事件、成果、关联经历和资料权限。"},
    {"id": "project_charter", "title": "新建与立项", "description": "从想法来源、问题机会、预期结果和可行性论证进入项目启动。"},
    {"id": "project_command", "title": "项目指挥中心", "description": "查看项目目标、范围、当前阶段、阻塞问题、决策和下一里程碑。"},
    {"id": "project_timeline", "title": "项目时间线", "description": "生命周期阶段轴与真实事件流分层展示，区分事件主体和时间。"},
    {"id": "project_tasks", "title": "任务与里程碑", "description": "按阶段、里程碑、任务三级结构管理负责人、依赖和验收。"},
    {"id": "project_decisions", "title": "项目决策", "description": "记录备选方案、收益成本、风险、支持证据、选择理由和后果。"},
    {"id": "project_risks", "title": "风险与问题", "description": "用概率与影响矩阵跟踪潜在风险、已发生问题和应对措施。"},
    {"id": "project_deliverables", "title": "成果与交付", "description": "管理论文、数据、模型、代码、系统、报告和业务成果版本。"},
    {"id": "project_evidence", "title": "项目资料与证据", "description": "引用统一知识与数据中心，保留来源定位、版本和关联关系。"},
    {"id": "project_errors", "title": "项目错题本", "description": "跟踪项目预期偏差、错误证据、原因假设、修复和独立验证。"},
    {"id": "project_reflections", "title": "项目反思", "description": "按阶段、里程碑、项目结束和价值追踪形成证据化复盘。"},
    {"id": "cross_project_experience", "title": "跨项目经验", "description": "比较多个独立项目中的重复方法、适用边界、反例和迁移验证。"},
)


class ProjectLifecycleWorkspace(GroupedWorkspace):
    """Project workspace with 12 page routes and real project registry data."""

    project_selected = Signal(str)

    def __init__(
        self,
        projects_provider: Callable[[], Iterable[dict[str, Any]]] | None = None,
        on_create_project: Callable[[], None] | None = None,
        on_select_project: Callable[[str], None] | None = None,
        feedback_provider: Callable[[], dict[str, Any]] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("projectLifecycleWorkspace")
        self.projects_provider = projects_provider
        self.on_create_project = on_create_project
        self.on_select_project = on_select_project
        self.feedback_provider = feedback_provider
        self.feedback_payload: dict[str, Any] = {"errors": [], "reflections": []}
        self._feedback_browsers: dict[str, list[RecordBrowser]] = {"errors": [], "reflections": []}
        self.projects: list[dict[str, Any]] = []
        self.project_by_id: dict[str, dict[str, Any]] = {}
        self.selected_project_id = ""
        self.current_route = "project_overview"
        self._detail_labels: dict[str, QLabel] = {}
        self._project_list: QListWidget | None = None
        self._project_search: QLineEdit | None = None
        self._project_empty: EmptyState | None = None
        self._selected_project_summaries: list[QLabel] = []
        self._native_views: dict[str, QWidget] = {}
        self._project_task_records: dict[str, list[dict[str, Any]]] = {}
        self._project_delivery_records: dict[str, list[dict[str, Any]]] = {}

        self._build_workspace(
            PROJECT_PAGES, PROJECT_GROUPS, alias="projects", status="项目注册表尚未读取。",
            refresh_text="刷新项目数据", refresh=self.refresh_all, create=self._create_project,
        )

    def _after_open(self, route: str) -> None:
        self._refresh_selected_project_details()
        if route == "project_timeline":
            self._load_selected_events()

    def _empty_panel(self, title: str, detail: str) -> PanelCard:
        card = PanelCard(title)
        card.add_widget(EmptyState(title, detail), 1)
        return card

    def _build_page(self, route: str) -> QWidget:
        page, layout = self._content_page(route)

        if route == "project_overview":
            metrics = QGridLayout()
            metrics.setHorizontalSpacing(9)
            metrics.setVerticalSpacing(9)
            self._detail_labels["total"] = self._add_metric(metrics, 0, "项目总数")
            self._detail_labels["active"] = self._add_metric(metrics, 1, "进行中")
            self._detail_labels["risk"] = self._add_metric(metrics, 2, "当前风险")
            self._detail_labels["milestone"] = self._add_metric(metrics, 3, "近期里程碑")
            layout.addLayout(metrics)
            layout.addWidget(StageStrip(PROJECT_STAGES, None))
            grid = QGridLayout()
            left = PanelCard("项目列表", "从现有项目注册表读取，不生成示例项目")
            self._project_list = QListWidget()
            self._project_list.setObjectName("gmProjectList")
            self._project_list.currentItemChanged.connect(self._on_project_item_changed)
            left.add_widget(self._project_list, 1)
            add = QPushButton("＋ 新建项目")
            add.setObjectName("secondaryButton")
            add.clicked.connect(self._create_project)
            left.add_widget(add)

            middle = PanelCard("项目真实事件时间线", "生命周期阶段轴与真实发生事件分开显示")
            middle.add_widget(EmptyState(
                "项目事件数据源待接入",
                "当前已接入项目注册表元数据；事件 Repository 尚未由本模块调用。不会将阶段计划伪装成真实事件。",
            ), 1)

            right = QVBoxLayout()
            summary = PanelCard("选中项目", "显示注册表中的真实项目元数据")
            selected_summary = muted_label("请选择一个项目。")
            self._selected_project_summaries.append(selected_summary)
            summary.add_widget(selected_summary, 1)
            deliverables = self._empty_panel("项目成果", "成果版本与验收数据源待接入。")
            links = self._empty_panel("关联经历", "仅在经历关联 Repository 提供来源引用后展示。")
            materials = self._empty_panel("资料与权限", "资料引用统一知识与数据中心；成员权限和审计数据源待接入。")
            right.addWidget(summary, 1)
            right.addWidget(deliverables, 1)
            right.addWidget(links, 1)
            right.addWidget(materials, 1)

            grid.addWidget(left, 0, 0)
            grid.addWidget(middle, 0, 1)
            grid.addLayout(right, 0, 2)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 2)
            grid.setColumnStretch(2, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_charter":
            card = PanelCard("项目立项五步流程", "先保留来源与论证，再决定是否启动项目")
            card.add_widget(StageStrip(("想法来源", "问题与机会", "预期结果", "可行性与约束", "项目启动")))
            card.add_widget(EmptyState(
                "立项草案 Repository 待接入",
                "当前项目注册表只支持项目 ID、名称、类型和目录登记。完整的想法来源、问题证据、目标、成功标准、资源与风险尚未持久化；不会假装已保存。",
            ), 1)
            create = QPushButton("打开现有项目登记流程")
            create.setObjectName("primaryButton")
            create.clicked.connect(self._create_project)
            card.add_widget(create)
            layout.addWidget(card, 1)
            return scroll_page(page)

        if route == "project_command":
            grid = QGridLayout()
            selected = PanelCard("项目当前状态", "项目名称、类型、角色、目录和可访问状态")
            selected_summary = muted_label("请选择一个项目。")
            self._selected_project_summaries.append(selected_summary)
            selected.add_widget(selected_summary, 1)
            focus = self._empty_panel("当前重点与阻塞问题", "任务、风险和决策 Repository 待接入。")
            milestone = self._empty_panel("下一里程碑", "里程碑与验收标准 Repository 待接入。")
            result = self._empty_panel("最新成果", "成果版本和验收 Repository 待接入。")
            grid.addWidget(selected, 0, 0)
            grid.addWidget(focus, 0, 1)
            grid.addWidget(milestone, 1, 0)
            grid.addWidget(result, 1, 1)
            grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_timeline":
            view = ProjectTimelineWorkspace()
            self._native_views[route] = view
            layout.addWidget(view, 1)
            return page

        if route == "project_tasks":
            view = ProjectGanttWorkspace()
            self._native_views[route] = view
            layout.addWidget(view, 1)
            return page

        if route == "project_decisions":
            grid = QGridLayout()
            decisions = self._empty_panel("项目决策列表", "决策 Repository 待接入。")
            alternatives = self._empty_panel("备选方案对比", "收益、成本、风险、约束和最终选择待接入。")
            evidence = self._empty_panel("支持证据与决策后果", "支持/反方证据、选择理由和后续结果待接入。")
            grid.addWidget(decisions, 1, 0); grid.addWidget(alternatives, 1, 1); grid.addWidget(evidence, 1, 2)
            for i in range(3): grid.setColumnStretch(i, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_risks":
            grid = QGridLayout()
            matrix = PanelCard("概率 × 影响矩阵", "矩阵仅提供分区，不显示未经记录的风险点")
            matrix.add_widget(RiskMatrixWidget(), 1)
            risks = self._empty_panel("风险与问题清单", "潜在风险与已发生问题分开管理；风险 Repository 待接入。")
            response = self._empty_panel("应对措施", "触发条件、预防措施、应急方案、负责人和状态待接入。")
            grid.addWidget(matrix, 1, 0); grid.addWidget(risks, 1, 1); grid.addWidget(response, 1, 2)
            for i in range(3): grid.setColumnStretch(i, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_deliverables":
            view = ProjectDeliverableWorkspace()
            self._native_views[route] = view
            layout.addWidget(view, 1)
            return page

        if route == "project_evidence":
            grid = QGridLayout()
            sources = self._empty_panel("项目资料分类", "立项、过程、决策、风险、成果和交付资料。")
            records = self._empty_panel("项目资料与证据", "引用统一知识与数据中心；项目证据查询接口待接入。")
            detail = self._empty_panel("来源定位与权限", "来源系统、来源 ID、URL、版本、同步时间和访问审计待接入。")
            grid.addWidget(sources, 1, 0); grid.addWidget(records, 1, 1); grid.addWidget(detail, 1, 2)
            for i in range(3): grid.setColumnStretch(i, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_errors":
            grid = QGridLayout()
            errors = PanelCard("项目错题本", "读取项目域权威反馈记录；个人错题通过 error_id 引用")
            error_browser = RecordBrowser("尚无项目错题", "当前项目域没有可展示的错题记录。")
            self._feedback_browsers["errors"].append(error_browser)
            errors.add_widget(error_browser, 1)
            repair = self._empty_panel("修复与独立验证", "原因假设、反例、修复措施和验证结果；未记录的内容保持空白。")
            link = self._empty_panel("个人错题关联", "通过 error_id 引用个人经验域权威记录，不复制正文。")
            grid.addWidget(errors, 2, 0); grid.addWidget(repair, 1, 1); grid.addWidget(link, 1, 2)
            grid.setColumnStretch(0, 2); grid.setColumnStretch(1, 1); grid.setColumnStretch(2, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "project_reflections":
            grid = QGridLayout()
            reviews = PanelCard("项目反思时间线", "读取项目域权威反思记录；个人反思通过 reflection_id 引用")
            reflection_browser = RecordBrowser("尚无项目反思", "当前项目域没有可展示的反思记录。")
            self._feedback_browsers["reflections"].append(reflection_browser)
            reviews.add_widget(reflection_browser, 1)
            detail = self._empty_panel("复盘报告详情", "目标、实际、差异、关键决策、有效方法、失败教训和下一步。")
            links = self._empty_panel("个人反思与经验候选", "通过 reflection_id 引用个人经验域权威记录，不复制正文。")
            grid.addWidget(reviews, 2, 0); grid.addWidget(detail, 1, 1); grid.addWidget(links, 1, 2)
            grid.setColumnStretch(0, 2); grid.setColumnStretch(1, 1); grid.setColumnStretch(2, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        if route == "cross_project_experience":
            grid = QGridLayout()
            candidates = self._empty_panel("跨项目经验候选", "需要多个独立来源项目和可追溯证据；单项目个例不得泛化。")
            network = self._empty_panel("跨项目关系网络", "项目事件、方法、结果和来源项目关系待接入。")
            validation = self._empty_panel("适用条件与迁移验证", "保留反例、适用边界和新项目中的独立验证结果。")
            grid.addWidget(candidates, 1, 0); grid.addWidget(network, 1, 1); grid.addWidget(validation, 1, 2)
            for i in range(3): grid.setColumnStretch(i, 1)
            layout.addLayout(grid, 1)
            return scroll_page(page)

        layout.addWidget(EmptyState("页面未配置", "请检查实践项目页面清单。"))
        return page

    def _add_metric(self, grid: QGridLayout, index: int, title: str) -> QLabel:
        card = stat_card(title, "待接入", "来自真实项目数据")
        value = card.findChild(QLabel, "gmStatValue")
        grid.addWidget(card, 0, index)
        return value

    def set_project_records(
        self, project_id: str, *,
        tasks: Iterable[dict[str, Any]] | None = None,
        deliverables: Iterable[dict[str, Any]] | None = None,
    ) -> None:
        """External authoritative providers may supply project-scoped records.

        A missing repository must not be represented as an actual empty result
        for a different project; records are stored separately by project ID.
        """
        if not project_id:
            raise ValueError("project_id required")
        def verified(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
            result = []
            for row in rows:
                if not isinstance(row, dict):
                    raise TypeError("project record must be a dict")
                record_project = row.get("project_id")
                if record_project is not None and str(record_project) != project_id:
                    raise ValueError("project record belongs to a different project")
                result.append(dict(row))
            return result

        if tasks is not None:
            self._project_task_records[project_id] = verified(tasks)
        if deliverables is not None:
            self._project_delivery_records[project_id] = verified(deliverables)
        if project_id == self.selected_project_id:
            self._update_native_project_context()

    def _load_selected_events(self) -> None:
        view = self._native_views.get("project_timeline")
        if view is None:
            return
        try:
            records = read_project_events(get_data_dir(root=ROOT) / "superagent_engine.db", self.selected_project_id)
            view.set_events(records)
        except (OSError, ValueError, sqlite3.Error) as exc:
            view.set_events([])
            self.status_label.setText(f"项目事件只读查询失败：{type(exc).__name__}: {str(exc)[:150]}")

    def _update_native_project_context(self) -> None:
        project = self.project_by_id.get(self.selected_project_id, {})
        name = str(project.get("name") or self.selected_project_id or "未选择项目")
        for route in ("project_timeline", "project_tasks"):
            view = self._native_views.get(route)
            if view is not None:
                view.set_project(self.selected_project_id, name)
        tasks = self._native_views.get("project_tasks")
        if tasks is not None:
            tasks.set_tasks(self._project_task_records.get(self.selected_project_id, []))
        delivery = self._native_views.get("project_deliverables")
        if delivery is not None:
            delivery.set_deliverables(self._project_delivery_records.get(self.selected_project_id, []))
        timeline = self._native_views.get("project_timeline")
        if timeline is not None:
            timeline.set_events([])

    def _create_project(self) -> None:
        if self.on_create_project is not None:
            self.on_create_project()
        else:
            self.status_label.setText("项目登记操作尚未连接到现有项目注册表。")

    def refresh_projects(self, projects: Iterable[dict[str, Any]] | None = None) -> None:
        try:
            rows = list(projects if projects is not None else (self.projects_provider() if self.projects_provider else []))
            self.projects = [row for row in rows if isinstance(row, dict)]
            self.project_by_id = {str(row.get("id", "")): row for row in self.projects if row.get("id")}
            self.status_label.setText(f"项目注册表：已读取 {len(self.projects)} 个真实项目；事件、任务和成果数据仍按各自来源状态展示。")
        except Exception as exc:
            self.projects = []
            self.project_by_id = {}
            self.status_label.setText(f"项目注册表读取失败：{type(exc).__name__}: {exc}")
        if self._project_list is not None:
            current_id = self.selected_project_id
            self._project_list.blockSignals(True)
            self._project_list.clear()
            for project in self.projects:
                project_id = str(project.get("id", ""))
                name = str(project.get("name") or project_id or "未命名项目")
                project_type = self._project_type_label(project.get("project_type"))
                availability = "可访问" if project.get("exists") else "不可访问" if project.get("exists") is False else "状态待核验"
                item = QListWidgetItem(f"{name}\n{project_type} · {availability}")
                item.setData(Qt.ItemDataRole.UserRole, project_id)
                self._project_list.addItem(item)
                if project_id == current_id:
                    self._project_list.setCurrentItem(item)
            if self._project_list.count() and self._project_list.currentRow() < 0:
                self._project_list.setCurrentRow(0)
            self._project_list.blockSignals(False)
            if self._project_empty is not None:
                self._project_empty.setVisible(not bool(self.projects))
            self._filter_project_list(self._project_search.text() if self._project_search else "")
            if self._project_list.currentItem() is not None:
                self._set_selected_project(str(self._project_list.currentItem().data(Qt.ItemDataRole.UserRole) or ""))
            else:
                self.selected_project_id = ""
                self._refresh_selected_project_details()
        if "total" in self._detail_labels:
            self._detail_labels["total"].setText(str(len(self.projects)) if self.projects else "0")
            if self.projects and any("status" in p for p in self.projects):
                active = sum(1 for p in self.projects if str(p.get("status", "")).lower() in {"active", "in_progress", "running"})
                self._detail_labels["active"].setText(str(active))
            else:
                self._detail_labels["active"].setText("待接入")
            self._detail_labels["risk"].setText("待接入")
            self._detail_labels["milestone"].setText("待接入")

    def refresh_all(self) -> None:
        self.refresh_projects()
        self.refresh_feedback()

    def refresh_feedback(self) -> None:
        if self.feedback_provider is None:
            self.feedback_payload = {"errors": [], "reflections": []}
        else:
            try:
                payload = self.feedback_provider() or {}
                self.feedback_payload = {
                    "errors": list(payload.get("errors", []) or []),
                    "reflections": list(payload.get("reflections", []) or []),
                }
                if payload.get("read_error"):
                    self.status_label.setText(f"项目反馈读取异常：{payload['read_error']}")
            except Exception as exc:
                self.feedback_payload = {"errors": [], "reflections": []}
                self.status_label.setText(f"项目反馈读取失败：{type(exc).__name__}: {exc}")
        for browser in self._feedback_browsers["errors"]:
            browser.set_records(self.feedback_payload["errors"])
        for browser in self._feedback_browsers["reflections"]:
            browser.set_records(self.feedback_payload["reflections"])

    def _filter_project_list(self, query: str) -> None:
        if self._project_list is None:
            return
        token = (query or "").strip().casefold()
        visible = 0
        for row in range(self._project_list.count()):
            item = self._project_list.item(row)
            hidden = bool(token and token not in item.text().casefold())
            item.setHidden(hidden)
            if not hidden:
                visible += 1
        if self._project_empty is not None:
            if not self.projects:
                self._project_empty.set_content("尚无登记项目", "通过新建项目登记一个真实项目；不会填充演示项目。")
                self._project_empty.show()
            elif token and visible == 0:
                self._project_empty.set_content("没有匹配项目", "调整搜索关键词后重试。")
                self._project_empty.show()
            else:
                self._project_empty.hide()

    def _on_project_item_changed(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if current is None:
            return
        self._set_selected_project(str(current.data(Qt.ItemDataRole.UserRole) or ""))

    def _set_selected_project(self, project_id: str) -> None:
        self.selected_project_id = project_id
        self.project_selected.emit(project_id)
        if self.on_select_project is not None:
            self.on_select_project(project_id)
        self._refresh_selected_project_details()

    @staticmethod
    def _project_type_label(value: Any) -> str:
        raw = str(value or "general").strip().lower()
        return PROJECT_TYPE_LABELS.get(raw, "其他类型")

    def _refresh_selected_project_details(self) -> None:
        project = self.project_by_id.get(self.selected_project_id)
        if project is None:
            text = "请选择一个项目。\n没有项目时，项目列表保持空状态。"
        else:
            fields = (
                ("项目名称", project.get("name", "")),
                ("项目 ID", project.get("id", "")),
                ("项目类型", self._project_type_label(project.get("project_type"))),
                ("项目角色", "认知核心" if project.get("role") == "cognition" else "实践项目"),
                ("目录状态", "可访问" if project.get("exists") else "不可访问" if project.get("exists") is False else "待核验"),
                ("Git 版本", project.get("revision") or "未获取"),
                ("项目路径", project.get("path", "")),
            )
            text = "\n".join(f"{label}：{value}" for label, value in fields)
        for widget in self._selected_project_summaries:
            widget.setText(text)
        self._update_native_project_context()
        if self.current_route == "project_timeline":
            self._load_selected_events()


__all__ = ["ProjectLifecycleWorkspace", "PROJECT_GROUPS", "PROJECT_PAGES", "PROJECT_STAGES"]
