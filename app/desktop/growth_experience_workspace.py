"""V1.2 native Growth & Experience workspace.

All 14 pages are newly composed Qt widgets. Data is read only through the
injected loader; absent repositories produce explicit empty states.
"""
from __future__ import annotations

from app.desktop.growth_experience_native_pages import build_native_growth_page

from typing import Any, Callable

from PySide6.QtWidgets import QLabel, QWidget

from app.desktop.workspace_ui_common import GroupedWorkspace, RecordBrowser, extract_records


GROWTH_GROUPS = (
    ("总览", "成长总览", ("growth_overview",)),
    ("第一阶段 · 认识自己", "认识自己", ("personal_profile", "life_timeline", "work_experience")),
    ("第二阶段 · 提炼经验", "提炼经验", ("history_evidence", "repeated_patterns")),
    ("第三阶段 · 发现优势", "发现优势", ("strength_evidence",)),
    ("第四阶段 · 规划行动", "规划行动", ("long_term_goals", "growth_practice", "growth_experiments")),
    ("第五阶段 · 沉淀复利", "沉淀复利", ("personal_errors", "personal_reflections", "code_management", "knowledge_methods")),
)

GROWTH_PAGES = (
    {"id": "growth_overview", "title": "成长总览", "description": "以个人成长地图连接真实经历、经验、优势、目标和行动。"},
    {"id": "personal_profile", "title": "个人档案", "description": "分区管理个人背景、兴趣、价值观、能力、偏好和约束。"},
    {"id": "life_timeline", "title": "人生时间线", "description": "按真实发生时间查看人生事件、经历详情和原始来源。"},
    {"id": "work_experience", "title": "工作经历", "description": "从职业阶段、岗位职责、协作方式和成果理解工作实践。"},
    {"id": "history_evidence", "title": "历史证据", "description": "统一查看个人记录、项目事件、外部反馈和客观成果。"},
    {"id": "repeated_patterns", "title": "重复模式", "description": "从独立经历中识别重复问题、方法组合、结果稳定性和反例。"},
    {"id": "strength_evidence", "title": "优势证据", "description": "用多维证据、反例和独立验证形成优势假设。"},
    {"id": "long_term_goals", "title": "长期目标", "description": "将长期方向拆解为年度目标、关键结果和可验收里程碑。"},
    {"id": "growth_practice", "title": "成长实践", "description": "跟踪目标对应的真实行动、执行节奏、困难和结果反馈。"},
    {"id": "growth_experiments", "title": "成长实验", "description": "通过假设、设计、行动、观察和结果验证成长方向。"},
    {"id": "personal_errors", "title": "个人错题本", "description": "个人经验域的权威错误记录，保留证据、原因假设和独立验证。"},
    {"id": "personal_reflections", "title": "个人反思", "description": "按日、周、月和阶段记录事实、判断、结果与下一步调整。"},
    {"id": "code_management", "title": "CODE 人生管理", "description": "认知与知识、目标、时间、能量四个相互关联的管理维度。"},
    {"id": "knowledge_methods", "title": "知识与方法", "description": "沉淀个人实践方法、判断标准、理论和历史方法来源。"},
)

_RECORD_KEYS = {
    "personal_profile": ("profile", "personal_profile", "identity", "interests", "values", "preferences", "skills", "constraints"),
    "life_timeline": ("experiences", "life_events", "personal_timeline", "timeline"),
    "work_experience": ("work_experiences", "jobs", "roles", "work_history", "career"),
    "history_evidence": ("evidence", "sources", "references", "documents", "artifacts"),
    "repeated_patterns": ("patterns", "repeated_patterns", "behavior_patterns", "clusters"),
    "strength_evidence": ("strengths", "capabilities", "ability_hypotheses", "strength_evidence"),
    "long_term_goals": ("goals", "long_term_goals", "objectives", "milestones"),
    "growth_practice": ("practices", "actions", "practice_records", "growth_actions"),
    "growth_experiments": ("experiments", "growth_experiments", "experiment_records"),
    "personal_errors": ("personal_errors", "errors", "error_cases", "mistakes", "errorbook"),
    "personal_reflections": ("personal_reflections", "reflections", "reviews", "retrospectives"),
    "knowledge_methods": ("methods", "knowledge_methods", "personal_methods", "decision_rules"),
}


class GrowthExperienceWorkspace(GroupedWorkspace):
    """Five-stage Growth & Experience workspace with 14 page routes."""

    def __init__(self, data_provider: Callable[[], Any] | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("growthExperienceWorkspace")
        self.data_provider = data_provider
        self.payload: Any = None
        self.data_status = "尚未读取个人成长数据。点击右上角刷新来源。"
        self.current_route = "growth_overview"
        self._browsers: dict[str, list[tuple[RecordBrowser, tuple[str, ...]]]] = {}
        self._stat_values: dict[str, QLabel] = {}
        self._chat_trajectory_panel = None

        self._build_workspace(
            GROWTH_PAGES, GROWTH_GROUPS, alias="growth", status=self.data_status,
            refresh_text="刷新真实数据", refresh=self.refresh_data,
        )

    def _after_open(self, route: str) -> None:
        if route == "life_timeline" and self._chat_trajectory_panel is not None:
            self._chat_trajectory_panel.reload()

    def refresh_data(self) -> None:
        if self.data_provider is None:
            self.data_status = "个人成长数据读取接口尚未连接；当前不生成演示记录。"
            self.status_label.setText(self.data_status)
            self._refresh_all_browsers()
            return
        self.refresh_button.setEnabled(False)
        self.refresh_button.setText("正在读取…")
        try:
            self.payload = self.data_provider()
            feedback_error = self.payload.get("feedback_read_error") if isinstance(self.payload, dict) else ""
            self.data_status = (
                f"成长数据读取完成；反馈记录读取异常：{feedback_error}"
                if feedback_error else
                "已完成只读数据读取；各页面仅展示来源中实际存在的结构化记录。"
            )
        except Exception as exc:
            self.payload = None
            self.data_status = f"读取失败：{type(exc).__name__}: {exc}"
        finally:
            self.refresh_button.setEnabled(True)
            self.refresh_button.setText("刷新真实数据")
            self.status_label.setText(self.data_status)
            self._refresh_all_browsers()

    def _records(self, route: str) -> list[Any]:
        keys = _RECORD_KEYS.get(route, ())
        return extract_records(self.payload, keys)

    def _refresh_all_browsers(self) -> None:
        for route, browsers in self._browsers.items():
            for browser, keys in browsers:
                browser.set_records(extract_records(self.payload, keys))
        for key, label in self._stat_values.items():
            records = self._records(key)
            label.setText(str(len(records)) if records else "待接入")

    def _register_browser(self, route: str, browser: RecordBrowser, keys: tuple[str, ...] | None = None) -> RecordBrowser:
        keys = keys or _RECORD_KEYS.get(route, ())
        self._browsers.setdefault(route, []).append((browser, keys))
        browser.set_records(extract_records(self.payload, keys))
        return browser

    def _build_page(self, route: str) -> QWidget:
        """Build a route-specific native PySide6 page; no HTML or generic table template."""
        return build_native_growth_page(self, route)


__all__ = ["GrowthExperienceWorkspace", "GROWTH_GROUPS", "GROWTH_PAGES"]
