"""Unified RSI workspace with lazy, user-triggered capability panels."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton, QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.superagent.unified_rsi_controller import UnifiedRSIController
from app.desktop.visual_workspaces import visual_card, WorkflowPipelineWidget, status_pill


class _LazyTabHost(QWidget):
    """Small tab host; its builder runs once when the user opens that tab."""

    def __init__(self, builder, parent=None):
        super().__init__(parent)
        self._builder = builder
        self._content = None
        self._layout = QVBoxLayout(self)
        self._placeholder = QLabel("此功能尚未加载。打开此页时才创建模块，不在构造主界面时运行任务。")
        self._placeholder.setWordWrap(True)
        self._layout.addWidget(self._placeholder, 1)

    def ensure_loaded(self):
        if self._content is not None:
            return self._content
        content = self._builder()
        if not isinstance(content, QWidget):
            raise TypeError("RSI tab builder must return QWidget")
        self._layout.removeWidget(self._placeholder)
        self._placeholder.deleteLater()
        self._layout.addWidget(content, 1)
        self._content = content
        return content


def _add_lazy_tabs(tabs, hosts, entries):
    """Construct a panel only on first selection, including the initial tab."""
    def load(index):
        if 0 <= index < len(hosts):
            hosts[index].ensure_loaded()

    tabs.currentChanged.connect(load)
    for title, builder in entries:
        host = _LazyTabHost(builder, tabs)
        hosts.append(host)
        tabs.addTab(host, title)
    load(tabs.currentIndex())


class UnifiedRSIPanel(QWidget):
    """One RSI entry point; supporting capability panels are loaded on demand."""

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.root = root
        self.controller = UnifiedRSIController(root)
        self._tab_hosts = []
        self._advanced_hosts = []

        layout = QVBoxLayout(self)
        intro = QLabel(
            "唯一 RSI 入口。自动周期只由既有策略与用户授权控制；"
            "P5、P6、P7 和 P10 能力按需加载。打开页面不会自动运行实验、训练或发布。"
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("visualTabs")
        layout.addWidget(self.tabs, 1)

        _add_lazy_tabs(self.tabs, self._tab_hosts, (
            ("总控与自动闭环", self._build_overview),
            ("反馈与策略实验", self._build_p5),
            ("数据治理与发布", self._build_p10),
            ("高级进化能力", self._build_advanced),
            ("自动 RSI 控制", self._build_autonomy),
        ))

    def _build_overview(self) -> QWidget:
        from app.desktop.documented_subpages import MetricHistoryPanel
        from app.desktop.workbench_widgets import RSILoopWidget

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        heading = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("RSI 个人进化驾驶舱")
        title.setObjectName("visualTitle")
        subtitle = QLabel("观察真实反馈、诊断问题、生成候选、独立评测，并保留发布与回滚证据。")
        subtitle.setObjectName("visualSubtitle")
        subtitle.setWordWrap(True)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        heading.addLayout(title_col, 1)
        heading.addWidget(status_pill("只读总览 · 不自动启动实验", "info"), 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(heading)

        # Existing live RSI component is reused: its ring, Baseline/Candidate
        # comparison and progress are backed by the current read-only ledger.
        self.loop_widget = RSILoopWidget(page)
        self.loop_widget.setMinimumHeight(390)
        layout.addWidget(self.loop_widget, 5)

        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setChildrenCollapsible(False)
        history_panel = MetricHistoryPanel()
        history_panel.setMinimumHeight(245)
        history_panel.setMaximumHeight(310)
        lower.addWidget(history_panel)
        self.metric_history_panel = history_panel

        recent, recent_layout = visual_card(
            "最近实验与运行记录",
            "只显示状态接口实际返回的实验轨迹；没有记录时明确显示空状态。",
        )
        self.recent_runs_view = QPlainTextEdit()
        self.recent_runs_view.setReadOnly(True)
        self.recent_runs_view.setObjectName("visualReadOnlyLog")
        self.recent_runs_view.setPlaceholderText("点击“刷新 RSI 总状态”后读取真实运行记录。")
        self.recent_runs_view.setMinimumHeight(180)
        recent_layout.addWidget(self.recent_runs_view, 1)
        lower.addWidget(recent)
        lower.setStretchFactor(0, 5)
        lower.setStretchFactor(1, 4)
        layout.addWidget(lower, 3)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("RSI 能力与发布策略沿用现有 P5 / P6 / P7 / P10 实现。"), 1)
        self.refresh_status_button = QPushButton("刷新 RSI 总状态")
        self.refresh_status_button.setObjectName("visualPrimaryButton")
        self.refresh_status_button.clicked.connect(self._refresh_overview)
        self.refresh_diagnosis_button = QPushButton("只刷新诊断")
        self.refresh_diagnosis_button.setObjectName("visualSecondaryButton")
        self.refresh_diagnosis_button.clicked.connect(self.refresh_diagnosis)
        controls.addWidget(self.refresh_status_button)
        controls.addWidget(self.refresh_diagnosis_button)
        layout.addLayout(controls)

        self.diagnosis_view = QPlainTextEdit()
        self.diagnosis_view.setReadOnly(True)
        self.diagnosis_view.setMaximumHeight(105)
        self.diagnosis_view.setObjectName("visualReadOnlyLog")
        self.diagnosis_view.setPlaceholderText("诊断结果会显示观察次数、失败归因、反馈数量和权限边界。")
        layout.addWidget(self.diagnosis_view)

        return page

    def _build_autonomy(self) -> QWidget:
        from app.desktop.autonomous_rsi_panel import AutonomousRSIPanel
        self.autonomous_panel = AutonomousRSIPanel()
        return self.autonomous_panel

    def _refresh_overview(self):
        self.refresh_status_button.setEnabled(False)
        try:
            self.loop_widget.refresh_state()
            self.refresh_diagnosis()
            if hasattr(self, "autonomous_panel"):
                self.autonomous_panel.refresh()
        finally:
            self.refresh_status_button.setEnabled(True)

    def _build_p5(self) -> QWidget:
        from app.desktop.nonparametric_rsi_panel import NonparametricRSIPanel
        self.p5_panel = NonparametricRSIPanel()
        return self.p5_panel

    def _build_p10(self) -> QWidget:
        from app.desktop.p10_complete_panel import P10CompletePanel
        self.governance_panel = P10CompletePanel(self.root)
        return self.governance_panel

    def _build_advanced(self) -> QWidget:
        tabs = QTabWidget()
        _add_lazy_tabs(tabs, self._advanced_hosts, (
            ("P6 参数进化", self._build_p6),
            ("P7 架构评估", self._build_p7),
        ))
        return tabs

    def _build_p6(self) -> QWidget:
        from app.desktop.parameter_rsi_panel import ParameterRSIPanel
        self.parameter_panel = ParameterRSIPanel()
        return self.parameter_panel

    def _build_p7(self) -> QWidget:
        from app.desktop.architecture_rsi_panel import ArchitectureRSIPanel
        self.architecture_panel = ArchitectureRSIPanel()
        return self.architecture_panel

    def refresh_diagnosis(self):
        if not hasattr(self, "diagnosis_view"):
            return
        try:
            status = self.controller.status()
            diagnosis = self.controller.diagnose()
            summary = {
                "diagnosis_level": diagnosis.get("level", "L0"),
                "diagnosis_route": diagnosis.get("route", "no_evidence"),
                "observed_runs": diagnosis.get("observed_runs", 0),
                "failure_count": diagnosis.get("failure_count", 0),
                "feedback_count": diagnosis.get("feedback_count", 0),
                "automatic_publication_allowed": status.get("automatic_publication_allowed", False),
                "parameter_training_automatic": status.get("parameter_training_automatic", False),
                "architecture_hot_swap_allowed": status.get("architecture_hot_swap_allowed", False),
                "latest_runs": status.get("last_runs", [])[:3],
                "reason": diagnosis.get("reason", ""),
            }
            self.diagnosis_view.setPlainText(json.dumps(summary, ensure_ascii=False, indent=2))
            runs = status.get("last_runs", []) or []
            if not isinstance(runs, list) or not runs:
                self.recent_runs_view.setPlainText("暂无可展示的真实实验记录。\n\n这不代表实验失败；需要先有持久化运行记录。")
            else:
                lines = []
                for index, run in enumerate(runs[:12], 1):
                    if isinstance(run, dict):
                        stamp = run.get("created_at") or run.get("timestamp") or run.get("updated_at") or "时间未提供"
                        name = run.get("name") or run.get("experiment_id") or run.get("run_id") or "未命名运行"
                        state = run.get("status") or run.get("decision") or run.get("state") or "状态未提供"
                        lines.append(f"{index:02d}  {stamp}  ·  {name}  ·  {state}")
                    else:
                        lines.append(f"{index:02d}  {str(run)}")
                self.recent_runs_view.setPlainText("\n".join(lines))
        except Exception as exc:
            self.diagnosis_view.setPlainText(f"诊断读取失败：{type(exc).__name__}: {exc}")
