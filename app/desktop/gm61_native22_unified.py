# -*- coding: utf-8 -*-
"""V2.6.2 unified native workspace with visually distinct two-row navigation.

The original QMainWindow, global sidebar and global toolbar remain untouched.
Category pills occupy the first row; compact rectangular page tabs for the
selected category occupy the row directly underneath. Level labels are omitted.
Both rows scroll horizontally when needed and never wrap their buttons.
"""
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QSizePolicy, QScrollArea, QLayout,
)

from app.desktop.gm61_native20_workspace import (
    PAGES, PAGE_DESCRIPTIONS, PAGE_GROUPS, WORKSPACE_LABEL,
    STYLE as GM20_PAGE_STYLE,
)
from app.desktop.gm61_native21_pattern import PATTERN_QSS
from app.desktop.gm61_native20_pages import NativePage
from app.desktop.gm61_native28_fidelity import PAGE_CLASSES_28, VISUAL_QSS as GM28_PAGE_STYLE
from app.desktop.gm61_native29_priority import PAGE_CLASSES_29, PRIORITY_QSS_29
from app.desktop.gm61_native210_editorial import PAGE_CLASSES_210, EDITORIAL_QSS_210
from app.desktop.gm61_native212_pages import PAGE_CLASSES_212
from app.desktop.gm61_native21_pattern import PatternFidelityPage21


UNIFIED_STYLE = r"""
QWidget#gm23UnifiedContent { background:#F6F8F5; color:#254B38; }
QFrame#gm23ModuleNavTop { background:#FFFFFF; border:1px solid #E3ECE5; border-radius:12px; }
QLabel#gm23NavTitle { color:#1F5C3D; font-size:12px; font-weight:750; }
QFrame#gm23NavDivider { background:#E8EFE9; border:0; max-height:1px; }
QScrollArea#gm23GroupScroll,QScrollArea#gm23PageScroll { background:transparent; border:0; }
QScrollBar:horizontal { height:6px; background:#F4F7F4; margin:0 2px 0 2px; }
QScrollBar::handle:horizontal { background:#C7D9CC; border-radius:3px; min-width:28px; }
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal { width:0; }
QPushButton#gm23GroupTab { background:#F2F7F3; color:#52745D; border:1px solid #DCE9DE; border-radius:18px; padding:7px 16px; font-size:10px; font-weight:650; }
QPushButton#gm23GroupTab:hover { background:#E9F4EC; border-color:#C5DEC9; }
QPushButton#gm23GroupTab:checked { background:#D9EFE0; color:#105D3B; border:1px solid #B6D9C0; font-weight:750; }
QPushButton#gm23PageTab { background:#FFFFFF; color:#496B55; border:1px solid #E2EAE3; border-bottom:2px solid #D3E2D6; border-radius:5px; padding:5px 12px; font-size:10px; }
QPushButton#gm23PageTab:hover { background:#F3F8F4; border-color:#C9E1D0; }
QPushButton#gm23PageTab:checked { background:#087F52; color:#FFFFFF; border:1px solid #087F52; border-bottom:2px solid #075F3E; font-weight:700; }
QFrame#gm23Assistant { background:#FFFFFF; border:1px solid #E3ECE5; border-radius:12px; }
QLabel#gm23AssistantTitle { color:#1D5C3D; font-size:12px; font-weight:750; }
QLabel#gm23AssistantBody { color:#819488; font-size:10px; }
QLabel#gm23AssistantContext { background:#F4F8F4; color:#50735C; border:1px solid #E6EEE7; border-radius:7px; padding:8px; font-size:10px; }
QPushButton#gm23AssistantAction { text-align:left; background:#FFFFFF; color:#315B43; border:1px solid #E4ECE5; border-radius:8px; padding:9px 8px; font-size:10px; }
QPushButton#gm23AssistantAction:hover { background:#F0F7F2; border-color:#C9E1D0; }
QLabel#gm23TrustNote { color:#91A095; font-size:9px; }
QStackedWidget#gm23PageStack { background:transparent; border:0; }
"""


# V2.7: Align the native 60-page business surfaces with the approved HTML design.
# Important: V2.6.2 loaded only UNIFIED_STYLE. That omits the GM20 business-page
# and GM21 repeated-pattern rules even though both are already implemented.
# Keep category/page fixed heights as defined in Python (36px / 29px).
GM27_FIDELITY_QSS = r"""
QWidget#gm23UnifiedContent { background:#F5F8F6; color:#254B38; }
QFrame#gm23ModuleNavTop { background:#FFFFFF; border:1px solid #E4EDE6; border-radius:13px; }
QLabel#gm23NavTitle { color:#195839; font-size:12px; font-weight:700; }
QFrame#gm23Assistant { background:#FFFFFF; border:1px solid #E2ECE4; border-radius:13px; }
QLabel#gm23AssistantTitle { color:#195839; font-size:13px; font-weight:750; }
QLabel#gm23AssistantBody { color:#789081; font-size:10px; }
QLabel#gm23AssistantContext { background:#EFF7F1; color:#3E7050; border:1px solid #E1EEE4; border-radius:8px; padding:9px; font-size:10px; }
QPushButton#gm23AssistantAction { text-align:left; background:#FFFFFF; color:#2F6046; border:1px solid #DFEBE2; border-radius:8px; padding:9px; font-size:10px; }
QPushButton#gm23AssistantAction:hover { background:#EEF8F1; border:1px solid #C3DDCA; }
QLabel#gm20_kicker,QLabel#gm21Kicker { color:#2D905C; font-size:10px; font-weight:700; }
QLabel#gm20_pageTitle,QLabel#gm21Title { color:#183E2C; font-size:21px; font-weight:800; }
QLabel#gm20_subTitle,QLabel#gm21Description { color:#83978A; font-size:11px; }
QFrame#gm20Surface,QFrame#gm21CanvasFrame,QFrame#gm21Inspector { background:#FFFFFF; border:1px solid #E1ECE4; border-radius:14px; }
QFrame#gm20MetricBar,QFrame#gm21Metrics { background:#FFFFFF; border:1px solid #E2ECE5; border-radius:12px; }
QFrame#gm20MetricCell,QWidget#gm21MetricCell { background:transparent; border-right:1px solid #EEF3EF; }
QLabel#gm20_statCaption,QLabel#gm21MetricCaption { color:#7A9382; font-size:10px; }
QLabel#gm20_statValue,QLabel#gm21MetricValue { color:#17633D; font-size:19px; font-weight:800; }
QLabel#gm20_statNote,QLabel#gm21MetricNote { color:#A0B1A3; font-size:9px; }
QLabel#gm20_panelHeading,QLabel#gm21SectionTitle { color:#20573C; font-size:12px; font-weight:750; }
QFrame#gm20FlowStage { background:#F0F8F2; border:1px solid #D6E9DA; border-radius:9px; }
QFrame#gm20Inspector,QFrame#gm20RightPanel { background:#FFFFFF; border:1px solid #E5EDE7; border-radius:12px; }
QTextEdit#gm20DetailText { background:#FBFDFB; border:1px solid #E4EEE6; border-radius:8px; color:#315B43; font-size:10px; }
#gm20SourceTree,QListWidget#gm20RecordList { background:#FFFFFF; border:1px solid #E5EEE7; border-radius:8px; color:#3B644D; alternate-background-color:#F8FCF9; }
QPushButton#gm20PrimaryButton { background:#0A8253; color:#FFFFFF; border:0; border-radius:8px; padding:8px 14px; font-size:11px; font-weight:700; }
QPushButton#gm20PrimaryButton:hover { background:#096E48; }
"""


class Native61Content(QWidget):
    """Business pages embedded in the original shell with two unlabeled nav rows."""
    page_requested = Signal(str)
    assistant_action_requested = Signal(str)
    quick_record_requested = Signal()

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.setObjectName('gm23UnifiedContent')
        self.setStyleSheet(GM20_PAGE_STYLE + "\n" + PATTERN_QSS + "\n" + UNIFIED_STYLE + "\n" + GM27_FIDELITY_QSS + "\n" + GM28_PAGE_STYLE + "\n" + PRIORITY_QSS_29 + "\n" + EDITORIAL_QSS_210)
        self.current_page_id = ''
        self.current_workspace = ''
        self.current_group = ''
        self._views: dict[str, NativePage] = {}
        self._group_buttons: dict[str, QPushButton] = {}
        self._page_buttons: dict[str, QPushButton] = {}
        self._group_pages: dict[str, list[str]] = {}
        self._build_ui()

    @staticmethod
    def _style_nav_button(button: QPushButton, level: str):
        """Apply distinct geometry for category pills and page tabs."""
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if level == 'category':
            button.setProperty('navLevel', 'category')
            button.setFixedHeight(36)
            minimum_width, maximum_width = 108, 184
        elif level == 'page':
            button.setProperty('navLevel', 'page')
            button.setFixedHeight(29)
            minimum_width, maximum_width = 84, 156
        else:
            raise ValueError('UNKNOWN_NAV_LEVEL: ' + level)
        # CSS padding/borders affect size hints. Never set a conflicting CSS
        # min-height: Python's setFixedHeight is the sole size authority.
        button.ensurePolished()
        natural_width = button.sizeHint().width() + (24 if level == 'category' else 18)
        button.setFixedWidth(max(minimum_width, min(maximum_width, natural_width)))

    def _make_horizontal_strip(self, object_name: str, height: int):
        """Create one non-wrapping horizontal strip for one navigation level."""
        scroll = QScrollArea(self)
        scroll.setObjectName(object_name)
        scroll.setWidgetResizable(False)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedHeight(height)

        host = QWidget()
        host.setObjectName(object_name + 'Host')
        host.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 1, 4, 1)
        layout.setSpacing(6)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        scroll.setWidget(host)
        return scroll, host, layout

    @staticmethod
    def _clear_strip(layout: QHBoxLayout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _clear_page_navigation(self):
        self._clear_strip(self.page_tab_layout)
        self._page_buttons.clear()
        self.page_host.adjustSize()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(9)

        nav = QFrame(self)
        nav.setObjectName('gm23ModuleNavTop')
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(12, 8, 12, 8)
        nav_layout.setSpacing(2)

        heading = QHBoxLayout()
        heading.setSpacing(10)
        self.nav_title = QLabel('模块导航')
        self.nav_title.setObjectName('gm23NavTitle')
        heading.addWidget(self.nav_title)
        heading.addStretch(1)
        nav_layout.addLayout(heading)

        self.group_scroll, self.group_host, self.group_tab_layout = self._make_horizontal_strip('gm23GroupScroll', 43)
        self.page_scroll, self.page_host, self.page_tab_layout = self._make_horizontal_strip('gm23PageScroll', 36)
        nav_layout.addWidget(self.group_scroll)
        divider = QFrame(nav)
        divider.setObjectName('gm23NavDivider')
        divider.setFixedHeight(1)
        nav_layout.addWidget(divider)
        nav_layout.addWidget(self.page_scroll)
        outer.addWidget(nav)

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(10)
        self.page_stack = QStackedWidget(self)
        self.page_stack.setObjectName('gm23PageStack')
        self.page_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        content_row.addWidget(self.page_stack, 1)

        assistant = QFrame(self)
        assistant.setObjectName('gm23Assistant')
        assistant.setFixedWidth(190)
        assistant_layout = QVBoxLayout(assistant)
        assistant_layout.setContentsMargins(11, 12, 11, 11)
        assistant_layout.setSpacing(8)
        assistant_title = QLabel('AI 助手')
        assistant_title.setObjectName('gm23AssistantTitle')
        assistant_layout.addWidget(assistant_title)
        body = QLabel('基于当前页面和已有记录，辅助分析、规划与复盘。操作前由你确认，不自动提交或写入。')
        body.setObjectName('gm23AssistantBody')
        body.setWordWrap(True)
        assistant_layout.addWidget(body)
        self.assistant_context = QLabel('当前页面：尚未选择')
        self.assistant_context.setObjectName('gm23AssistantContext')
        self.assistant_context.setWordWrap(True)
        assistant_layout.addWidget(self.assistant_context)
        for text, prompt in (
            ('分析当前页面', '请结合当前页面展示的内容，分析其结构、证据和待解决问题。不要把候选记录当作已验证事实。'),
            ('规划下一步行动', '请基于当前页面内容，提出可验证、可执行的下一步行动。区分已有证据和假设。'),
            ('总结经验方法', '请从当前页面的真实记录中提炼可复用经验，并标明来源、适用条件和反例。'),
            ('生成学习计划', '请根据当前页面涉及的目标和能力，拟定阶段化学习计划，并标注需要补充的证据。'),
        ):
            button = QPushButton(text)
            button.setObjectName('gm23AssistantAction')
            button.clicked.connect(lambda checked=False, value=prompt: self.assistant_action_requested.emit(value))
            assistant_layout.addWidget(button)
        self.actions_button = QPushButton('本页操作')
        self.actions_button.setObjectName('gm23AssistantAction')
        assistant_layout.addWidget(self.actions_button)
        assistant_layout.addStretch(1)
        trust = QLabel('只引用可追溯信息\\n未连接不等于零')
        trust.setObjectName('gm23TrustNote')
        trust.setWordWrap(True)
        assistant_layout.addWidget(trust)
        content_row.addWidget(assistant)
        self.assistant_panel = assistant
        outer.addLayout(content_row, 1)

    def _build_navigation(self, workspace: str, target_page_id: str | None = None):
        self.current_workspace = workspace
        self._group_buttons.clear()
        self._page_buttons.clear()
        self._group_pages.clear()
        self._clear_strip(self.group_tab_layout)
        self._clear_page_navigation()
        self.nav_title.setText(WORKSPACE_LABEL.get(workspace, '模块导航'))

        groups = PAGE_GROUPS.get(workspace, [])
        for group_name, page_ids in groups:
            page_ids = [pid for pid in page_ids if pid in PAGES]
            if not page_ids:
                continue
            self._group_pages[group_name] = page_ids
            button = QPushButton(group_name, self.group_host)
            button.setObjectName('gm23GroupTab')
            button.setCheckable(True)
            self._style_nav_button(button, level='category')
            button.clicked.connect(lambda checked=False, name=group_name: self._select_group(name))
            self.group_tab_layout.addWidget(button)
            self._group_buttons[group_name] = button

        self.group_host.adjustSize()
        target_group = None
        if target_page_id:
            for group_name, page_ids in self._group_pages.items():
                if target_page_id in page_ids:
                    target_group = group_name
                    break
        if target_group is None and self._group_pages:
            target_group = next(iter(self._group_pages))
        if target_group:
            self._select_group(target_group, target_page_id=target_page_id)

    def _select_group(self, group_name: str, target_page_id: str | None = None):
        if group_name not in self._group_pages:
            return
        self.current_group = group_name
        for name, button in self._group_buttons.items():
            button.setChecked(name == group_name)

        self._clear_page_navigation()
        for page_id in self._group_pages[group_name]:
            meta = PAGES[page_id]
            button = QPushButton(meta['title'], self.page_host)
            button.setObjectName('gm23PageTab')
            button.setCheckable(True)
            self._style_nav_button(button, level='page')
            button.clicked.connect(lambda checked=False, pid=page_id: self.page_requested.emit(pid))
            self.page_tab_layout.addWidget(button)
            self._page_buttons[page_id] = button

        self.page_host.adjustSize()
        active = target_page_id or self.current_page_id
        if active in self._page_buttons:
            self._page_buttons[active].setChecked(True)
            self.page_scroll.ensureWidgetVisible(self._page_buttons[active], 16, 0)
        if group_name in self._group_buttons:
            self.group_scroll.ensureWidgetVisible(self._group_buttons[group_name], 16, 0)

    def open_page(self, page_id: str):
        if page_id not in PAGES:
            raise KeyError('UNKNOWN_GM61_NATIVE_PAGE: ' + page_id)
        meta = PAGES[page_id]
        workspace = meta['workspace']
        if workspace != self.current_workspace:
            self._build_navigation(workspace, target_page_id=page_id)
        else:
            group = next((g for g, ids in self._group_pages.items() if page_id in ids), None)
            if group and group != self.current_group:
                self._select_group(group, target_page_id=page_id)
        if page_id not in self._views:
            if page_id in PAGE_CLASSES_212:
                page_cls = PAGE_CLASSES_212[page_id]
            elif page_id == 'growth.patterns':
                page_cls = PatternFidelityPage21
            elif page_id in PAGE_CLASSES_210:
                page_cls = PAGE_CLASSES_210[page_id]
            elif page_id in PAGE_CLASSES_29:
                page_cls = PAGE_CLASSES_29[page_id]
            else:
                page_cls = PAGE_CLASSES_28[page_id]
            view = page_cls(self.root, meta, PAGE_DESCRIPTIONS.get(page_id, ''), self.page_stack)
            self._views[page_id] = view
            self.page_stack.addWidget(view)
        else:
            self._views[page_id].refresh(if_changed=True)
        view = self._views[page_id]
        self.page_stack.setCurrentWidget(view)
        self.current_page_id = page_id
        self.actions_button.setText("项目已筛选" if getattr(view,"domain_id",None) else "本页操作")
        # The approved Growth Map page has its own node inspector on the right.
        # Hide the global assistant column only on this route to avoid a second
        # competing right rail; restore it automatically on every other route.
        self.assistant_panel.setVisible(page_id != 'growth.growth_map')
        self.assistant_context.setText(f"当前页面：{WORKSPACE_LABEL.get(workspace, workspace)} / {meta['title']}")
        for pid, button in self._page_buttons.items():
            button.setChecked(pid == page_id)
        if page_id in self._page_buttons:
            self.page_scroll.ensureWidgetVisible(self._page_buttons[page_id], 16, 0)

    def refresh_current(self):
        view = self._views.get(self.current_page_id)
        if view is not None:
            view.refresh()


__all__ = ['Native61Content']
