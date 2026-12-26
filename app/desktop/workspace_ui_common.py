"""Shared native Qt primitives for the V1.2 GrowthMentor workspaces.

This module is presentation-only. It does not create repositories, databases,
model clients, schedulers, or write permissions.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from PySide6.QtCore import Signal, Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QBrush
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPlainTextEdit, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QPushButton, QStackedWidget, QToolButton, QWidget,
)


class GroupedWorkspace(QWidget):
    """Shared two-level navigation for growth and project pages."""
    page_changed = Signal(str)

    def _build_workspace(self, pages, groups, *, alias, status, refresh_text, refresh, create=None):
        self._groups = groups
        self._alias = alias
        self._titles = {page["id"]: page["title"] for page in pages}
        self._overview = self.current_route
        self._page_widgets: dict[str, QWidget] = {}
        self._group_buttons: dict[int, QToolButton] = {}
        self._page_buttons: dict[str, QToolButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 4)
        root.setSpacing(9)

        group_row = QHBoxLayout()
        group_row.setSpacing(5)
        for index, (label, _group, _routes) in enumerate(groups):
            button = QToolButton()
            button.setText(label)
            button.setObjectName("gmWorkspaceGroupButton")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda checked=False, i=index: self._select_group(i))
            self._group_buttons[index] = button
            group_row.addWidget(button)
        group_row.addStretch(1)
        self.refresh_button = QPushButton(refresh_text)
        self.refresh_button.setObjectName("secondaryButton")
        self.refresh_button.clicked.connect(refresh)
        group_row.addWidget(self.refresh_button)
        if create is not None:
            self.create_button = QPushButton("＋ 新建项目")
            self.create_button.setObjectName("primaryButton")
            self.create_button.clicked.connect(create)
            group_row.addWidget(self.create_button)
        root.addLayout(group_row)

        self.page_nav = QWidget()
        self.page_nav_layout = QHBoxLayout(self.page_nav)
        self.page_nav_layout.setContentsMargins(0, 0, 0, 2)
        self.page_nav_layout.setSpacing(4)
        root.addWidget(self.page_nav)

        self.page_stack = QStackedWidget()
        self.page_stack.setObjectName("gmWorkspaceStack")
        root.addWidget(self.page_stack, 1)

        self.status_label = muted_label(status)
        self.status_label.setObjectName("gmSourceStatus")
        root.addWidget(self.status_label)

        for page in pages:
            widget = self._build_page(page["id"])
            self._page_widgets[page["id"]] = widget
            self.page_stack.addWidget(widget)
        self.open_page(self._overview)

    @property
    def routes(self) -> tuple[str, ...]:
        return tuple(self._titles)

    def open_page(self, route: str) -> None:
        if route == self._alias:
            route = self._overview
        if route not in self._page_widgets:
            return
        self.current_route = route
        self.page_stack.setCurrentIndex(self.routes.index(route))
        group_index = next((i for i, item in enumerate(self._groups) if route in item[2]), 0)
        for i, button in self._group_buttons.items():
            button.setChecked(i == group_index)
        self._render_page_nav(group_index)
        self.page_changed.emit(route)
        self._after_open(route)

    def _after_open(self, route: str) -> None:
        """Refresh workspace-specific details after the page_changed signal."""

    def _select_group(self, index: int) -> None:
        routes = self._groups[index][2]
        if routes:
            self.open_page(routes[0])

    def _render_page_nav(self, group_index: int) -> None:
        while self.page_nav_layout.count():
            item = self.page_nav_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self._page_buttons.clear()
        for route in self._groups[group_index][2]:
            button = QToolButton()
            button.setText(self._titles[route])
            button.setObjectName("gmWorkspacePageButton")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(route == self.current_route)
            button.clicked.connect(lambda checked=False, r=route: self.open_page(r))
            self._page_buttons[route] = button
            self.page_nav_layout.addWidget(button)
        self.page_nav_layout.addStretch(1)

    def _content_page(self, route: str) -> tuple[QWidget, QVBoxLayout]:
        # The shared desktop header renders the current page title and description.
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(11, 11, 11, 15)
        layout.setSpacing(11)
        return page, layout


class PanelCard(QFrame):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("gmPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(15, 13, 15, 14)
        self.layout_box.setSpacing(9)
        header = QVBoxLayout()
        header.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("gmPanelTitle")
        header.addWidget(self.title_label)
        if subtitle:
            caption = QLabel(subtitle)
            caption.setObjectName("gmMuted")
            caption.setWordWrap(True)
            header.addWidget(caption)
        self.layout_box.addLayout(header)
        self.content = QVBoxLayout()
        self.content.setSpacing(8)
        self.layout_box.addLayout(self.content, 1)

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self.content.addWidget(widget, stretch)

    def add_layout(self, layout, stretch: int = 0) -> None:
        self.content.addLayout(layout, stretch)


class EmptyState(QFrame):
    def __init__(self, title: str, detail: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("gmEmptyState")
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 18, 16, 18)
        box.setSpacing(5)
        self.heading = QLabel(title)
        self.heading.setObjectName("gmEmptyTitle")
        self.heading.setWordWrap(True)
        box.addWidget(self.heading)
        self.body = QLabel(detail)
        self.body.setObjectName("gmMuted")
        self.body.setWordWrap(True)
        if detail:
            box.addWidget(self.body)

    def set_content(self, title: str, detail: str = "") -> None:
        self.heading.setText(title)
        self.body.setText(detail)
        self.body.setVisible(bool(detail))


def muted_label(text: str, wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setObjectName("gmMuted")
    label.setWordWrap(wrap)
    return label


def badge(text: str, tone: str = "green") -> QLabel:
    label = QLabel(text)
    label.setObjectName(f"gmBadge_{tone}")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setContentsMargins(8, 3, 8, 3)
    return label


def stat_card(title: str, value: str, detail: str = "") -> QFrame:
    frame = QFrame()
    frame.setObjectName("gmStatCard")
    box = QVBoxLayout(frame)
    box.setContentsMargins(12, 10, 12, 10)
    box.setSpacing(3)
    name = QLabel(title)
    name.setObjectName("gmMuted")
    val = QLabel(value)
    val.setObjectName("gmStatValue")
    note = QLabel(detail)
    note.setObjectName("gmMuted")
    note.setWordWrap(True)
    box.addWidget(name)
    box.addWidget(val)
    if detail:
        box.addWidget(note)
    return frame


def scroll_page(content: QWidget) -> QWidget:
    from PySide6.QtWidgets import QScrollArea
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setObjectName("gmPageScroll")
    scroll.setWidget(content)
    return scroll


def panel_grid(*panels: PanelCard, columns: int = 2) -> QWidget:
    host = QWidget()
    grid = QGridLayout(host)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(11)
    grid.setVerticalSpacing(11)
    for index, panel in enumerate(panels):
        grid.addWidget(panel, index // columns, index % columns)
    for col in range(columns):
        grid.setColumnStretch(col, 1)
    return host


def safe_text(value: Any, limit: int = 1800) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value[:limit]
    try:
        return json.dumps(value, ensure_ascii=False, indent=2, default=str)[:limit]
    except Exception:
        return str(value)[:limit]


def record_label(record: Any, fallback: str = "未命名记录") -> str:
    if isinstance(record, dict):
        for key in ("title", "name", "label", "event", "question", "goal", "method", "content", "summary"):
            value = record.get(key)
            if value:
                return str(value)[:100]
        return fallback
    if isinstance(record, str):
        return record.strip().splitlines()[0][:100] or fallback
    return fallback


def record_detail(record: Any) -> str:
    if isinstance(record, dict):
        return safe_text(record)
    return safe_text(record)


def extract_records(payload: Any, candidate_keys: Iterable[str]) -> list[Any]:
    """Read only explicitly named collections; never infer facts from arbitrary text."""
    keys = set(candidate_keys)
    found: list[Any] = []
    seen: set[int] = set()

    def visit(node: Any, depth: int = 0) -> None:
        if depth > 5 or id(node) in seen:
            return
        if isinstance(node, (dict, list, tuple)):
            seen.add(id(node))
        if isinstance(node, dict):
            for key, value in node.items():
                if key in keys and isinstance(value, (list, tuple)):
                    found.extend(list(value))
                elif key in keys and isinstance(value, dict):
                    found.extend([{"name": k, "value": v} for k, v in value.items()])
            for value in node.values():
                if isinstance(value, (dict, list, tuple)):
                    visit(value, depth + 1)
        elif isinstance(node, (list, tuple)):
            for value in node:
                if isinstance(value, (dict, list, tuple)):
                    visit(value, depth + 1)

    visit(payload)
    # Stable de-duplication without assuming records are hashable.
    unique: list[Any] = []
    fingerprints: set[str] = set()
    for item in found:
        fingerprint = safe_text(item, 5000)
        if fingerprint not in fingerprints:
            fingerprints.add(fingerprint)
            unique.append(item)
    return unique


class RecordBrowser(QWidget):
    """A compact list/detail browser with an honest empty state."""
    def __init__(self, empty_title: str, empty_detail: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("gmRecordBrowser")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.list = QListWidget()
        self.list.setObjectName("gmRecordList")
        self.list.setMinimumWidth(190)
        self.list.setMaximumWidth(340)
        self.detail = QPlainTextEdit()
        self.detail.setObjectName("gmRecordDetail")
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一条记录查看详情与来源字段。")
        row.addWidget(self.list, 1)
        row.addWidget(self.detail, 2)
        self.empty = EmptyState(empty_title, empty_detail)
        self._empty_title = empty_title
        self._empty_detail = empty_detail
        self.list.currentRowChanged.connect(self._show_current)
        self._records: list[Any] = []

    def set_records(self, records: Iterable[Any]) -> None:
        self._records = list(records or [])
        self.list.clear()
        if not self._records:
            self.list.addItem(QListWidgetItem("尚无记录"))
            self.list.setEnabled(False)
            self.detail.setPlainText(self._empty_detail or "当前没有可展示的真实记录。")
            return
        self.list.setEnabled(True)
        for index, record in enumerate(self._records, 1):
            item = QListWidgetItem(f"{index:02d}  {record_label(record)}")
            item.setData(Qt.ItemDataRole.UserRole, index - 1)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def _show_current(self, row: int) -> None:
        if 0 <= row < len(self._records):
            self.detail.setPlainText(record_detail(self._records[row]))


class RecordTable(QTableWidget):
    def __init__(self, headers: tuple[str, ...], parent=None):
        super().__init__(0, len(headers), parent)
        self.setObjectName("gmRecordTable")
        self.setHorizontalHeaderLabels(list(headers))
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setVisible(False)

    def set_records(self, records: Iterable[dict[str, Any]], keys: tuple[str, ...]) -> None:
        rows = list(records or [])
        self.setRowCount(len(rows))
        for row, record in enumerate(rows):
            for col, key in enumerate(keys):
                value = record.get(key, "") if isinstance(record, dict) else ""
                self.setItem(row, col, QTableWidgetItem(str(value)[:500]))
        if rows:
            self.resizeColumnsToContents()


class StageStrip(QWidget):
    def __init__(self, stages: Iterable[str], current: int | None = None, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(5)
        for index, stage in enumerate(stages):
            chip = QLabel(stage)
            chip.setObjectName("gmStageCurrent" if index == current else "gmStageDone" if current is not None and index < current else "gmStage")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip.setMinimumHeight(30)
            chip.setMinimumWidth(72)
            row.addWidget(chip, 1)


class RelationNetworkWidget(QWidget):
    NODES = ("经历", "经验", "优势", "目标", "行动")
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(225)
        self.setObjectName("gmNetwork")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        cx, cy = rect.width() / 2, rect.height() / 2
        radius = min(rect.width() * .31, rect.height() * .34)
        points = []
        import math
        for i in range(5):
            angle = math.radians(-90 + i * 72)
            points.append(QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
        painter.setPen(QPen(QColor("#B8DCC5"), 2))
        for i, point in enumerate(points):
            painter.drawLine(point, points[(i + 1) % 5])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0B8055"))
        painter.drawEllipse(QPointF(cx, cy), 43, 31)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(QRectF(cx - 42, cy - 18, 84, 36), Qt.AlignmentFlag.AlignCenter, "个人成长")
        colors = ("#DFF2E6", "#EAF3FB", "#F1EDFA", "#FFF3DD", "#E4F3E8")
        for i, point in enumerate(points):
            painter.setPen(QPen(QColor("#E2ECE4"), 1))
            painter.setBrush(QColor(colors[i]))
            painter.drawEllipse(point, 31, 22)
            painter.setPen(QColor("#315D45"))
            painter.drawText(QRectF(point.x() - 31, point.y() - 13, 62, 26), Qt.AlignmentFlag.AlignCenter, self.NODES[i])
        painter.end()


class EvidenceRadarWidget(QWidget):
    AXES = ("兴趣", "能力", "结果价值", "能量", "迁移性")
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(205)
        self.setObjectName("gmRadar")

    def paintEvent(self, event):  # noqa: N802
        import math
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2, self.height() / 2 + 2
        radius = min(self.width() * .27, self.height() * .34, 75)
        outer = []
        for i in range(5):
            a = math.radians(-90 + i * 72)
            outer.append(QPointF(cx + radius * math.cos(a), cy + radius * math.sin(a)))
        painter.setPen(QPen(QColor("#E0EAE2"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for scale in (.33, .66, 1.0):
            pts = [QPointF(cx + (p.x() - cx) * scale, cy + (p.y() - cy) * scale) for p in outer]
            painter.drawPolygon(QPolygonF(pts))
        # Do not draw a filled personal profile until validated evidence values exist.
        painter.setPen(QColor("#A0ADA4"))
        painter.drawText(QRectF(cx - 35, cy - 12, 70, 24), Qt.AlignmentFlag.AlignCenter, "待接入")
        painter.setPen(QColor("#73877B"))
        for i, point in enumerate(outer):
            painter.drawText(QRectF(point.x() - 36, point.y() - 13, 72, 22), Qt.AlignmentFlag.AlignCenter, self.AXES[i])
        painter.end()


class RiskMatrixWidget(QWidget):
    LABELS = ("低概率 / 低影响", "低概率 / 中影响", "低概率 / 高影响",
              "中概率 / 低影响", "中概率 / 中影响", "中概率 / 高影响",
              "高概率 / 低影响", "高概率 / 中影响", "高概率 / 高影响")
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setObjectName("gmRiskMatrix")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colors = ("#E7F3E9", "#EEF5E8", "#FFF1D8", "#EEF5E8", "#FFF1D8", "#FBE9E6", "#FFF1D8", "#FBE9E6", "#F6DDDA")
        margin, gap = 5, 6
        cell_w = (self.width() - margin * 2 - gap * 2) / 3
        cell_h = (self.height() - margin * 2 - gap * 2) / 3
        for index, label in enumerate(self.LABELS):
            row, col = divmod(index, 3)
            rect = QRectF(margin + col * (cell_w + gap), margin + row * (cell_h + gap), cell_w, cell_h)
            painter.setPen(QPen(QColor("#E4EBE5"), 1))
            painter.setBrush(QColor(colors[index]))
            painter.drawRoundedRect(rect, 7, 7)
            painter.setPen(QColor("#61756A"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, label)
        painter.end()
