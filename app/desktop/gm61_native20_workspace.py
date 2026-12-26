# -*- coding: utf-8 -*-
"""True native-PySide6 GrowthMentor desktop workspace (60 business pages).

Preserves the original native personal-control dashboard as the other stack page.
Does not load HTML, QtWebEngine, or QWebChannel.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QWidget,QFrame,QLabel,QPushButton,QLineEdit,QVBoxLayout,QHBoxLayout,QStackedWidget,
    QTreeWidget,QTreeWidgetItem,QSplitter,QScrollArea,QAbstractItemView,
)
from app.desktop.gm61_native20_pages import NativePage
from app.desktop.gm61_native21_pattern import PatternFidelityPage21, PATTERN_QSS


ROOT=Path(__file__).resolve().parents[2]
SPEC_FILE=Path(__file__).with_name('gm61_native20_specs.json')
with SPEC_FILE.open(encoding='utf-8') as f:
    SPECS=json.load(f)

PAGES=SPECS['pages']
PAGE_IDS=tuple(PAGES)
WORKSPACE_ORDER=tuple(SPECS['workspace_order'])
WORKSPACE_LABEL=SPECS['workspace_labels']
ALIASES=dict(SPECS['aliases'])
DEFAULT_PAGE=dict(SPECS['defaults'])
WORKSPACE_TOP_ROUTE=dict(SPECS['workspace_top_route'])
PAGE_DESCRIPTIONS=SPECS['page_descriptions']
PAGE_GROUPS=SPECS['workspace_groups']
ROUTE_ALIASES={
    **ALIASES,
    'overview':'personal_control.overview',
    'personal_control':'personal_control.overview',
    'personal_control.overview':'personal_control.overview',
    'growth':DEFAULT_PAGE['growth'], 'projects':DEFAULT_PAGE['projects'],
    'work':DEFAULT_PAGE['autonomous'], 'autonomous':DEFAULT_PAGE['autonomous'],
    'knowledge_data':DEFAULT_PAGE['knowledge_data'], 'knowledge':DEFAULT_PAGE['knowledge_data'],
    'skills':DEFAULT_PAGE['skills'], 'evolution':DEFAULT_PAGE['rsi'],
    'rsi':DEFAULT_PAGE['rsi'], 'settings':DEFAULT_PAGE['settings'],
}
for pid in PAGE_IDS:
    ROUTE_ALIASES[pid]=pid

STYLE="""
QWidget#gm20NativeRoot {background:#F5F9F6;color:#1E4935;font-family:'Microsoft YaHei';}
QFrame#gm20MainSidebar {background:#123F31;border:none;}
QLabel#gm20Brand {color:#FFFFFF;font-size:18px;font-weight:800;padding:5px 4px;}
QLabel#gm20BrandSub {color:#A9C8B5;font-size:10px;padding:1px 4px;}
QLabel#gm20SidebarLabel {color:#8FBBA4;font-size:10px;font-weight:700;margin-top:8px;}
QPushButton#gm20PrimaryNav {background:transparent;border:none;color:#D5E5DB;text-align:left;padding:9px 12px;border-radius:8px;font-size:12px;}
QPushButton#gm20PrimaryNav:hover {background:#235943;}
QPushButton#gm20PrimaryNav:checked {background:#287D57;color:white;font-weight:700;}
QTreeWidget#gm20SideTree {background:#123F31;color:#DAEEE0;border:0;font-size:11px;selection-background-color:#CBE9D5;selection-color:#174A34;}
QTreeWidget#gm20SideTree::item {min-height:27px;padding:2px 4px;}
QFrame#gm20TopHeader {background:#FFFFFF;border-bottom:1px solid #E1EDE5;}
QLabel#gm20TopTitle {color:#204E39;font-size:13px;font-weight:700;}
QLabel#gm20HeaderMeta {color:#7B9483;font-size:10px;}
QLineEdit#gm20GlobalSearch,QLineEdit#gm20SearchInput {background:#FFFFFF;color:#2D5A42;border:1px solid #D8E8DE;border-radius:8px;padding:7px 11px;font-size:11px;}
QPushButton#gm20HeaderButton {background:#F0F7F2;color:#265F42;border:1px solid #CAE1D1;border-radius:8px;padding:7px 12px;font-size:11px;font-weight:600;}
QPushButton#gm20HeaderButton:hover {background:#E0F1E6;}
QLabel#gm20_kicker {color:#2C945C;font-size:9px;font-weight:700;}
QLabel#gm20_pageTitle {color:#174633;font-size:23px;font-weight:800;}
QLabel#gm20_subTitle {color:#7D9586;font-size:11px;}
QLabel#gm20_statusBanner {background:#EAF5ED;color:#447B57;border:1px solid #D7EBDC;border-radius:7px;padding:8px 12px;font-size:10px;}
QFrame#gm20Surface {background:#FFFFFF;border:1px solid #E3EEE6;border-radius:12px;}
QLabel#gm20_panelHeading {color:#256346;font-size:12px;font-weight:750;}
QLabel#gm20_inspectorTitle {color:#1E5B3D;font-size:16px;font-weight:750;}
QLabel#gm20_fieldHeading {color:#47785B;font-size:11px;font-weight:700;}
QLabel#gm20_muted {color:#7C9585;font-size:10px;}
QLabel#gm20_flowTitle {color:#226545;font-size:11px;font-weight:700;}
QFrame#gm20FlowStage {background:#F0F7F2;border:1px solid #D6EADB;border-radius:10px;}
QFrame#gm20MetricBar {background:#FFFFFF;border:1px solid #E1EDE5;border-radius:12px;}
QFrame#gm20MetricCell {background:transparent;border-right:1px solid #EAF1EC;}
QLabel#gm20_statCaption {color:#78917E;font-size:10px;}
QLabel#gm20_statValue {color:#1E6F49;font-size:18px;font-weight:800;}
QLabel#gm20_statNote {color:#96A99B;font-size:9px;}
QFrame#gm20Inspector,QFrame#gm20RightPanel {background:#FFFFFF;border:1px solid #E2ECE4;border-radius:11px;}
QTextEdit#gm20DetailText {background:#FBFDFB;color:#315744;border:1px solid #E6EEE8;border-radius:8px;font-size:10px;}
QListWidget#gm20RecordList,QTreeWidget#gm20SourceTree,QTableWidget {background:#FFFFFF;color:#3C604A;border:1px solid #E1EAE3;border-radius:8px;font-size:10px;selection-background-color:#E1F4E6;selection-color:#154B36;alternate-background-color:#F9FCFA;}
QPushButton#gm20PrimaryButton {background:#0A8457;color:white;border:0;border-radius:8px;padding:9px 16px;font-size:11px;font-weight:700;}
QComboBox {background:#FFFFFF;border:1px solid #D5E8D9;color:#42654F;border-radius:7px;padding:7px 10px;}
QTabWidget::pane {border:1px solid #E0EDE3;border-radius:9px;background:#FFFFFF;}
QTabBar::tab {padding:7px 13px;background:#F1F7F3;color:#557262;}
QTabBar::tab:selected {background:#DAEEE0;color:#175838;}
QSplitter::handle {background:#E6EEE7;width:5px;}
"""


STYLE21 = r"""
QFrame#gm21Sidebar {background:#134735;border:0;}
QLabel#gm21Logo {background:#6DC29A;color:#10452E;border-radius:11px;font-size:20px;font-weight:700;}
QLabel#gm21Brand {color:#F6FFFA;font-size:16px;font-weight:800;}
QLabel#gm21BrandSub {color:#ACD3BC;font-size:9px;}
QFrame#gm21SideDivider {background:#2E5F48;border:0;}
QTreeWidget#gm21NavigationTree {background:transparent;color:#D3E8DB;border:0;outline:0;font-size:11px;selection-background-color:#D9F1E2;selection-color:#1C6743;}
QTreeWidget#gm21NavigationTree::item {min-height:27px;padding:2px 7px;margin:1px 0;border-radius:7px;}
QTreeWidget#gm21NavigationTree::item:hover {background:#246348;}
QTreeWidget#gm21NavigationTree::item:selected {background:#DDF3E4;color:#17563A;font-weight:700;}
QTreeWidget#gm21NavigationTree QScrollBar:vertical {background:#174734;width:7px;}
QLabel#gm21Footer {color:#8FC6A7;font-size:9px;border-top:1px solid #2D654C;padding-top:7px;}
QWidget#gm21Center {background:#F5F9F6;}
QFrame#gm21Header {background:#FFFFFF;border-bottom:1px solid #E6EEE8;}
QLabel#gm21Breadcrumb {color:#38644C;font-size:11px;font-weight:650;}
QLineEdit#gm21HeaderSearch {background:#FAFDFB;border:1px solid #E5EFE8;border-radius:17px;color:#4B6B56;padding:9px 14px;font-size:10px;}
QPushButton#gm21QuickRecord {background:#11824E;color:white;border:0;border-radius:16px;padding:9px 22px;font-size:10px;font-weight:750;}
QPushButton#gm21QuickRecord:hover {background:#0E7144;}
QPushButton#gm21Home {background:white;border:1px solid #E5EFE8;border-radius:18px;color:#406C52;font-size:14px;min-width:32px;min-height:31px;}
QPushButton#gm21Avatar {background:#D9F0E1;border:1px solid #B2D7BB;border-radius:18px;color:#135139;font-size:12px;font-weight:800;min-width:31px;min-height:31px;}
"""


def _sidebar_group_name(workspace_id:str)->str:
    return '工作空间' if workspace_id in {'growth','projects','autonomous'} else '我的资产' if workspace_id in {'knowledge_data','skills','rsi'} else '系统设置'


class Native61Shell(QWidget):
    """HTML-matched native Qt desktop shell; actual pages remain QWidget."""

    page_requested = Signal(str)
    personal_requested = Signal()
    page_changed = Signal(str)
    quick_record_requested = Signal()

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.setObjectName('gm20NativeRoot')
        self.setStyleSheet(STYLE + "\n" + PATTERN_QSS + "\n" + STYLE21)
        self.current_page_id = ''
        self._views: dict[str, NativePage] = {}
        self._tree_cache = {}
        self.workspace_buttons = {}
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName('gm21Sidebar')
        sidebar.setFixedWidth(200)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(11,17,11,9)
        side.setSpacing(8)
        brand_row = QHBoxLayout()
        logo = QLabel('✦')
        logo.setObjectName('gm21Logo')
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(35,35)
        brand_row.addWidget(logo)
        brand_labels = QVBoxLayout()
        brand_labels.setSpacing(2)
        brand = QLabel('GrowthMentor')
        brand.setObjectName('gm21Brand')
        brand_labels.addWidget(brand)
        brand_sub = QLabel('个人认知 · 实践 · 成长 · 进化')
        brand_sub.setWordWrap(True)
        brand_sub.setObjectName('gm21BrandSub')
        brand_labels.addWidget(brand_sub)
        brand_row.addLayout(brand_labels,1)
        side.addLayout(brand_row)
        divider = QFrame()
        divider.setObjectName('gm21SideDivider')
        divider.setFixedHeight(1)
        side.addWidget(divider)

        self.tree = QTreeWidget()
        self.tree.setObjectName('gm21NavigationTree')
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setRootIsDecorated(True)
        self.tree.setAnimated(False)
        self.tree.setUniformRowHeights(False)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree.itemClicked.connect(self._tree_clicked)
        side.addWidget(self.tree,1)
        self._build_navigation()

        footer = QLabel('● 本地交互原型\n当前展示：来源可核验 · 未连接不等于零')
        footer.setObjectName('gm21Footer')
        footer.setWordWrap(True)
        side.addWidget(footer)
        outer.addWidget(sidebar)

        center = QWidget()
        center.setObjectName('gm21Center')
        v = QVBoxLayout(center)
        v.setContentsMargins(0,0,0,0)
        v.setSpacing(0)
        top = QFrame()
        top.setObjectName('gm21Header')
        top.setFixedHeight(55)
        bar = QHBoxLayout(top)
        bar.setContentsMargins(22,6,22,6)
        bar.setSpacing(10)
        self.crumb = QLabel('成长与经验 / 提炼经验 / 重复模式')
        self.crumb.setObjectName('gm21Breadcrumb')
        bar.addWidget(self.crumb,1)
        self.page_search = QLineEdit()
        self.page_search.setObjectName('gm21HeaderSearch')
        self.page_search.setPlaceholderText('⌕  搜索页面、任务、Skill、资料...')
        self.page_search.setFixedWidth(312)
        self.page_search.returnPressed.connect(self._search_page)
        bar.addWidget(self.page_search)
        self.quick_record = QPushButton('＋  快速记录')
        self.quick_record.setObjectName('gm21QuickRecord')
        self.quick_record.clicked.connect(self.quick_record_requested.emit)
        bar.addWidget(self.quick_record)
        self.home = QPushButton('⌂')
        self.home.setToolTip('返回原生个人总控')
        self.home.setObjectName('gm21Home')
        self.home.clicked.connect(self.personal_requested.emit)
        bar.addWidget(self.home)
        self.avatar = QPushButton('我')
        self.avatar.setToolTip('返回原生个人总控')
        self.avatar.setObjectName('gm21Avatar')
        self.avatar.clicked.connect(self.personal_requested.emit)
        bar.addWidget(self.avatar)
        v.addWidget(top)
        self.stack = QStackedWidget()
        self.stack.setObjectName('gm20NativePageStack')
        v.addWidget(self.stack,1)
        outer.addWidget(center,1)

        # Pre-create only the first page, never all 60 views at startup.
        self.open_page(DEFAULT_PAGE['growth'])

    def _section_header(self,text):
        item = QTreeWidgetItem([text])
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setForeground(0, QColor('#86AA99'))
        font=QFont('Microsoft YaHei',9)
        font.setBold(True)
        item.setFont(0,font)
        self.tree.addTopLevelItem(item)
        return item

    def _workspace(self,workspace,text,expanded=False):
        item=QTreeWidgetItem([text])
        item.setData(0,Qt.ItemDataRole.UserRole,DEFAULT_PAGE[workspace])
        item.setExpanded(expanded)
        self.tree.addTopLevelItem(item)
        self.workspace_buttons[workspace]=item
        return item

    def _build_navigation(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self._tree_cache={}
        self._section_header('PERSONAL WORKSPACE')
        personal=QTreeWidgetItem(['⌂  个人总控'])
        personal.setData(0,Qt.ItemDataRole.UserRole,'personal_control.overview')
        self.tree.addTopLevelItem(personal)
        for workspace,label in (('growth','✦  成长与经验'),('projects','▣  实践项目'),('autonomous','◉  自主工作')):
            work=self._workspace(workspace,label,expanded=(workspace=='growth'))
            for group, pages in PAGE_GROUPS[workspace]:
                group_node=QTreeWidgetItem([group])
                group_node.setFlags(Qt.ItemFlag.ItemIsEnabled)
                group_node.setForeground(0,QColor('#A7C8B6'))
                work.addChild(group_node)
                group_node.setExpanded(workspace=='growth')
                for pid in pages:
                    child=QTreeWidgetItem([PAGES[pid]['title']])
                    child.setData(0,Qt.ItemDataRole.UserRole,pid)
                    group_node.addChild(child)
                    self._tree_cache[pid]=child
        self._section_header('MY ASSETS · 我的资产')
        for workspace,label in (('knowledge_data','▦  知识与数据'),('skills','◇  Skill 能力'),('rsi','◌  RSI 进化评测')):
            work=self._workspace(workspace,label)
            for group,pages in PAGE_GROUPS[workspace]:
                group_node=QTreeWidgetItem([group])
                group_node.setFlags(Qt.ItemFlag.ItemIsEnabled)
                work.addChild(group_node)
                for pid in pages:
                    child=QTreeWidgetItem([PAGES[pid]['title']])
                    child.setData(0,Qt.ItemDataRole.UserRole,pid)
                    group_node.addChild(child)
                    self._tree_cache[pid]=child
        self._section_header('SYSTEM · 系统管理')
        work=self._workspace('settings','⚙  系统设置')
        for group,pages in PAGE_GROUPS['settings']:
            group_node=QTreeWidgetItem([group])
            group_node.setFlags(Qt.ItemFlag.ItemIsEnabled)
            work.addChild(group_node)
            for pid in pages:
                child=QTreeWidgetItem([PAGES[pid]['title']])
                child.setData(0,Qt.ItemDataRole.UserRole,pid)
                group_node.addChild(child)
                self._tree_cache[pid]=child
        self.tree.blockSignals(False)

    def _tree_clicked(self,item,column):
        pid=item.data(0,Qt.ItemDataRole.UserRole)
        if pid=='personal_control.overview':
            self.personal_requested.emit()
            return
        if item in self.workspace_buttons.values():
            item.setExpanded(not item.isExpanded())
        if pid:
            self.page_requested.emit(str(pid))
        else:
            item.setExpanded(not item.isExpanded())

    def _search_page(self):
        q=self.page_search.text().strip().casefold()
        if not q:return
        matches=[p for p in PAGES.values() if q in p['title'].casefold() or q in p['page_id'].casefold()]
        if matches:self.page_requested.emit(matches[0]['page_id'])
        else:self.crumb.setText('未找到页面：'+self.page_search.text())

    def open_page(self,page_id:str):
        if page_id not in PAGES:
            raise KeyError('UNKNOWN_GM61_NATIVE_PAGE: '+page_id)
        meta=PAGES[page_id]
        if page_id not in self._views:
            page_class=PatternFidelityPage21 if page_id=='growth.patterns' else NativePage
            view=page_class(self.root,meta,PAGE_DESCRIPTIONS.get(page_id,''),self.stack)
            self._views[page_id]=view
            self.stack.addWidget(view)
        self.stack.setCurrentWidget(self._views[page_id])
        self.current_page_id=page_id
        workspace=meta['workspace']
        group=''
        for name,ids in PAGE_GROUPS[workspace]:
            if page_id in ids:group=name;break
        self.crumb.setText(f'{WORKSPACE_LABEL[workspace]} / {group} / {meta["title"]}')
        nav_item=self._tree_cache.get(page_id)
        if nav_item:
            self.tree.blockSignals(True)
            parent=nav_item.parent()
            if parent:
                parent.setExpanded(True)
                if parent.parent():parent.parent().setExpanded(True)
            self.tree.setCurrentItem(nav_item)
            self.tree.scrollToItem(nav_item,QAbstractItemView.ScrollHint.EnsureVisible)
            self.tree.blockSignals(False)
        self.page_changed.emit(page_id)

    def refresh_current(self):
        if self.current_page_id:self._views[self.current_page_id].refresh()


def _normalize_route(route_or_index, main_workspaces):
    if isinstance(route_or_index, int):
        if 0 <= route_or_index < len(main_workspaces):
            return str(main_workspaces[route_or_index]['id'])
        return str(route_or_index)
    return str(route_or_index)


def open_mentor_dialog(window, prompt: str | None = None):
    """Use the same dialog and draft for quick entry and page-specific follow-ups."""
    if not hasattr(window, "_mentor_dialog"):
        from PySide6.QtWidgets import QDialog
        from app.desktop.mentor_chat import MentorChatPanel

        dialog = QDialog(window)
        title = "快速记录" if prompt is None else "当前工作区"
        dialog.setWindowTitle(f"成长导师 · {title}")
        dialog.resize(900, 680)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(10, 10, 10, 10)
        window.mentor_chat = MentorChatPanel(dialog)
        layout.addWidget(window.mentor_chat)
        window._mentor_dialog = dialog
    dialog = window._mentor_dialog
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    message = getattr(window.mentor_chat, "message", None)
    if message is None:
        return
    if prompt is not None:
        if message.toPlainText().strip():
            message.appendPlainText("\n\n" + prompt)
        else:
            message.setPlainText(prompt)
    message.setFocus()


class NativeWorkspaceRouter:
    """Coordinate the original dashboard and the single 60-page content widget."""

    def __init__(self, window, workspaces, navigate_workspace):
        from app.desktop.gm61_native22_unified import Native61Content

        if not isinstance(getattr(window, "stack", None), QStackedWidget):
            raise RuntimeError("GM22_ORIGINAL_MAIN_STACK_MISSING")
        self.window = window
        self.workspaces = workspaces
        self.navigate_workspace = navigate_workspace
        content = Native61Content(ROOT, window.stack)
        window.stack.addWidget(content)
        window._gm22_native_content = content
        from app.desktop.workspace_actions import build_menu
        content.actions_button.setMenu(build_menu(window, content))
        window._gm22_original_navigate = navigate_workspace
        content.page_requested.connect(lambda page_id: window.navigate(page_id))
        content.assistant_action_requested.connect(lambda prompt: open_mentor_dialog(window, prompt))

    def _show_heading(self, visible):
        for attr in ("page_breadcrumb", "page_title", "page_description"):
            widget = getattr(self.window, attr, None)
            if widget is not None:
                widget.setVisible(visible)

    def navigate(self, route_or_index):
        window = self.window
        route = _normalize_route(route_or_index, self.workspaces)
        if route in {"overview", "personal_control", "personal_control.overview"}:
            result = self.navigate_workspace(window, "overview")
            self._show_heading(True)
            return result

        page_id = ROUTE_ALIASES.get(route, route)
        if page_id not in PAGES:
            return self.navigate_workspace(window, route_or_index)

        # The host owns the sidebar and global actions. Native pages render their own heading.
        self.navigate_workspace(window, WORKSPACE_TOP_ROUTE[PAGES[page_id]["workspace"]])
        content = window._gm22_native_content
        content.open_page(page_id)
        window.stack.setCurrentWidget(content)
        window.active_route = page_id
        window.current_page = window.stack.indexOf(content)
        self._show_heading(False)


def install_gm61_native20(window_cls, module_globals: dict[str, Any]):
    """Compatibility adapter for external hosts that use the original installation hook."""
    if getattr(window_cls, "_gm61_native_v22", False):
        return
    original_init = window_cls.__init__
    original_navigate = window_cls.navigate
    workspaces = module_globals.get("MAIN_WORKSPACES", ())

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._native_router = NativeWorkspaceRouter(self, workspaces, original_navigate)

    def patched_navigate(self, route_or_index):
        router = getattr(self, "_native_router", None)
        if router is None:
            return original_navigate(self, route_or_index)
        return router.navigate(route_or_index)

    window_cls.__init__ = patched_init
    window_cls.navigate = patched_navigate
    window_cls._gm61_native_v20 = True
    window_cls._gm61_native_v22 = True


__all__ = [
    "Native61Shell", "NativeWorkspaceRouter", "open_mentor_dialog", "install_gm61_native20",
    "ROUTE_ALIASES", "PAGES", "PAGE_IDS",
]
