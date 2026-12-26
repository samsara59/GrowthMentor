"""Shared visual primitives for the approved GrowthMentor four-workspace UI.

Presentation only: these widgets never create repositories, model runtimes,
schedulers, or fabricated operational metrics.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QBrush
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)


PALETTE = {
    "cream": "#F8F7F1",
    "paper": "#FFFEFB",
    "ink": "#20382D",
    "muted": "#75867B",
    "line": "#E7E9E0",
    "green": "#168B5A",
    "green_soft": "#E6F4E9",
    "cyan": "#2AA9B2",
    "cyan_soft": "#E4F4F4",
    "purple": "#8969C8",
    "purple_soft": "#F0EAF9",
    "orange": "#D98A35",
    "orange_soft": "#FFF1DF",
}


VISUAL_THEME_STYLE = r"""
QWidget { background: #F8F7F1; color: #20382D; }
QFrame#visualCard, QFrame#visualInsetCard {
    background: #FFFEFB; border: 1px solid #E7E9E0; border-radius: 13px;
}
QFrame#visualInsetCard { background: #FBFCF8; border-radius: 10px; }
QLabel#visualEyebrow { color: #829188; font-size: 10px; font-weight: 650; }
QLabel#visualTitle { color: #183D2D; font-size: 16px; font-weight: 750; }
QLabel#visualSubtitle { color: #7A8B80; font-size: 11px; }
QLabel#visualMetricValue { color: #1A6848; font-size: 20px; font-weight: 800; }
QLabel#visualMetricLabel { color: #829188; font-size: 10px; }
QLabel#visualStatusGood { color: #16784D; background: #E6F4E9; border-radius: 8px; padding: 3px 8px; font-size: 10px; font-weight: 700; }
QLabel#visualStatusPending { color: #9A7130; background: #FFF2DD; border-radius: 8px; padding: 3px 8px; font-size: 10px; font-weight: 700; }
QLabel#visualStatusInfo { color: #347D8C; background: #E7F3F4; border-radius: 8px; padding: 3px 8px; font-size: 10px; font-weight: 700; }
QPushButton#visualPrimaryButton { background: #087B50; color: white; border: 1px solid #087B50; border-radius: 9px; padding: 8px 13px; font-weight: 700; }
QPushButton#visualPrimaryButton:hover { background: #096B47; }
QPushButton#visualSecondaryButton { background: #FFFEFB; color: #315443; border: 1px solid #DDE7DE; border-radius: 9px; padding: 7px 11px; }
QPushButton#visualSecondaryButton:hover { background: #EEF6EF; }
QTabWidget#visualTabs::pane { border: 1px solid #E7E9E0; border-radius: 10px; background: #FFFEFB; top: -1px; }
QTabWidget#visualTabs QTabBar::tab { background: #F3F5EF; color: #718278; border: 1px solid #E7E9E0; padding: 8px 13px; margin-right: 4px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabWidget#visualTabs QTabBar::tab:selected { background: #FFFEFB; color: #087B50; font-weight: 700; border-bottom-color: #FFFEFB; }
QListWidget#visualList { background: transparent; border: 0; outline: 0; }
QListWidget#visualList::item { padding: 9px 10px; margin: 2px 0; border-radius: 8px; color: #52695B; }
QListWidget#visualList::item:selected { background: #E7F4EA; color: #087B50; font-weight: 700; }
QPlainTextEdit#visualReadOnlyLog { background: #FBFCF8; color: #344D3E; border: 1px solid #E4EAE2; border-radius: 9px; padding: 8px; }
QTableWidget { background: #FFFEFB; alternate-background-color: #F7F8F3; gridline-color: #E8ECE5; border: 1px solid #E6EBE4; border-radius: 8px; }
QHeaderView::section { background: #EEF4EE; color: #45624F; border: 0; border-bottom: 1px solid #DDE7DE; padding: 7px; font-weight: 700; }
QLineEdit, QPlainTextEdit { background: #FFFEFB; border: 1px solid #E2E8E0; border-radius: 8px; padding: 7px; }
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid #88BE9B; }
QFrame#workflowCanvas { background: #182D2A; border: 1px solid #26443B; border-radius: 13px; }
QLabel#workflowTitle { color: #E9F5EC; font-size: 13px; font-weight: 750; }
QLabel#workflowHint { color: #9BB5A7; font-size: 10px; }
QFrame#workflowStep { background: #233E38; border: 1px solid #365D4F; border-radius: 9px; }
QLabel#workflowStepTitle { color: #F0F7F1; font-size: 11px; font-weight: 700; }
QLabel#workflowStepDetail { color: #A8C2B3; font-size: 9px; }
QLabel#workflowArrow { color: #72C99A; font-size: 17px; font-weight: 800; }
"""


def visual_card(title: str = "", subtitle: str = "", parent=None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(parent)
    frame.setObjectName("visualCard")
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 13, 15, 13)
    layout.setSpacing(9)
    if title:
        label = QLabel(title)
        label.setObjectName("visualTitle")
        layout.addWidget(label)
    if subtitle:
        label = QLabel(subtitle)
        label.setObjectName("visualSubtitle")
        label.setWordWrap(True)
        layout.addWidget(label)
    return frame, layout


def metric_card(label: str, value: str, detail: str = "", parent=None) -> QFrame:
    frame = QFrame(parent)
    frame.setObjectName("visualInsetCard")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 9, 12, 9)
    layout.setSpacing(3)
    name = QLabel(label)
    name.setObjectName("visualMetricLabel")
    val = QLabel(value)
    val.setObjectName("visualMetricValue")
    layout.addWidget(name)
    layout.addWidget(val)
    if detail:
        desc = QLabel(detail)
        desc.setObjectName("visualSubtitle")
        desc.setWordWrap(True)
        layout.addWidget(desc)
    return frame


def status_pill(text: str, kind: str = "info", parent=None) -> QLabel:
    label = QLabel(text, parent)
    label.setObjectName({"good": "visualStatusGood", "pending": "visualStatusPending"}.get(kind, "visualStatusInfo"))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class RadialModelDiagram(QWidget):
    """Clean orbit diagram for conceptual models, not a live execution indicator."""

    def __init__(self, center_title: str, center_subtitle: str,
                 nodes: tuple[tuple[str, str, str], ...], parent=None):
        super().__init__(parent)
        self.center_title = center_title
        self.center_subtitle = center_subtitle
        self.nodes = nodes
        self.setMinimumHeight(255)
        self.setMinimumWidth(310)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        return QSize(470, 320)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2, h / 2
        radius = min(w * 0.36, h * 0.34, 135.0)
        node_w, node_h = min(112.0, w * 0.28), 58.0
        positions: list[QPointF] = []
        count = max(1, len(self.nodes))
        for i in range(count):
            angle = -1.57079632679 + i * 6.28318530718 / count
            positions.append(QPointF(cx + radius * __import__('math').cos(angle),
                                     cy + radius * __import__('math').sin(angle)))
        # Soft orbit and connecting spokes.
        painter.setPen(QPen(QColor("#DCEBE0"), 1.5, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        for p in positions:
            painter.setPen(QPen(QColor("#C8DED0"), 1.5))
            painter.drawLine(QPointF(cx, cy), p)
        # Outer nodes.
        for (title, detail, color), p in zip(self.nodes, positions):
            rect = QRectF(p.x() - node_w / 2, p.y() - node_h / 2, node_w, node_h)
            base = QColor(color)
            fill = QColor(base.red(), base.green(), base.blue(), 28)
            painter.setPen(QPen(base.lighter(145), 1.2))
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(rect, 11, 11)
            painter.setPen(QColor("#284638"))
            font = QFont("Microsoft YaHei UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(rect.left() + 5, rect.top() + 8, rect.width() - 10, 19),
                             Qt.AlignmentFlag.AlignCenter, title)
            painter.setPen(QColor("#7A8C80"))
            font = QFont("Microsoft YaHei UI", 7)
            painter.setFont(font)
            painter.drawText(QRectF(rect.left() + 4, rect.top() + 29, rect.width() - 8, 17),
                             Qt.AlignmentFlag.AlignCenter, detail)
        # Center identity.
        cr = min(47.0, radius * 0.43)
        grad = QLinearGradient(cx - cr, cy - cr, cx + cr, cy + cr)
        grad.setColorAt(0, QColor("#20A56E"))
        grad.setColorAt(1, QColor("#075C42"))
        painter.setPen(QPen(QColor("#0A7950"), 1.2))
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(QPointF(cx, cy), cr, cr)
        painter.setPen(QColor("#FFFFFF"))
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(cx - cr + 3, cy - 17, cr * 2 - 6, 20),
                         Qt.AlignmentFlag.AlignCenter, self.center_title)
        font = QFont("Microsoft YaHei UI", 7)
        painter.setFont(font)
        painter.setPen(QColor("#E0F4E8"))
        painter.drawText(QRectF(cx - cr + 3, cy + 4, cr * 2 - 6, 17),
                         Qt.AlignmentFlag.AlignCenter, self.center_subtitle)
        painter.end()


class CodeModelDiagram(QWidget):
    """Four-part CODE model rendered as a soft overlapping knowledge map."""

    ITEMS = (
        ("C", "捕获 Capture", "经历 · 想法 · 资料", "#35A66F"),
        ("O", "组织 Organize", "目标 · 结构 · 关联", "#35AEB8"),
        ("D", "提炼 Distill", "重点 · 方法 · 原则", "#9274CF"),
        ("E", "表达 Express", "实践 · 输出 · 反馈", "#E3A04A"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(275)
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        return QSize(430, 320)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2, h / 2
        radius = min(w * 0.23, h * 0.25, 93.0)
        offsets = [QPointF(-radius * .48, -radius * .50),
                   QPointF(radius * .48, -radius * .50),
                   QPointF(-radius * .48, radius * .50),
                   QPointF(radius * .48, radius * .50)]
        for (letter, title, detail, color), off in zip(self.ITEMS, offsets):
            center = QPointF(cx + off.x(), cy + off.y())
            c = QColor(color)
            c.setAlpha(70)
            painter.setPen(QPen(QColor(color), 1.2))
            painter.setBrush(QBrush(c))
            painter.drawEllipse(center, radius * .78, radius * .78)
            painter.setPen(QColor("#244638"))
            font = QFont("Microsoft YaHei UI", 12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(center.x() - 34, center.y() - 23, 68, 24),
                             Qt.AlignmentFlag.AlignCenter, letter)
            font = QFont("Microsoft YaHei UI", 8)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(center.x() - 63, center.y() + 1, 126, 20),
                             Qt.AlignmentFlag.AlignCenter, title)
            font = QFont("Microsoft YaHei UI", 7)
            font.setBold(False)
            painter.setFont(font)
            painter.setPen(QColor("#60786B"))
            painter.drawText(QRectF(center.x() - 65, center.y() + 20, 130, 18),
                             Qt.AlignmentFlag.AlignCenter, detail)
        # Center label overlays the four dimensions.
        cr = min(43.0, radius * .48)
        grad = QLinearGradient(cx - cr, cy - cr, cx + cr, cy + cr)
        grad.setColorAt(0, QColor("#20A66C"))
        grad.setColorAt(1, QColor("#075A41"))
        painter.setPen(QPen(QColor("#FFFFFF"), 2))
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(QPointF(cx, cy), cr, cr)
        painter.setPen(QColor("#FFFFFF"))
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(cx - cr + 2, cy - 17, cr * 2 - 4, 34),
                         Qt.AlignmentFlag.AlignCenter, "个人\n知识资产")
        painter.end()


class WorkflowPipelineWidget(QFrame):
    """Static workflow structure; deliberately not a fake live progress bar."""

    def __init__(self, title: str, steps: tuple[tuple[str, str], ...], hint: str = "流程结构示意，不代表正在运行", parent=None):
        super().__init__(parent)
        self.setObjectName("workflowCanvas")
        root = QVBoxLayout(self)
        root.setContentsMargins(15, 12, 15, 13)
        root.setSpacing(9)
        head = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("workflowTitle")
        hint_label = QLabel(hint)
        hint_label.setObjectName("workflowHint")
        head.addWidget(title_label)
        head.addStretch(1)
        head.addWidget(hint_label)
        root.addLayout(head)
        line = QHBoxLayout()
        line.setSpacing(5)
        for index, (name, detail) in enumerate(steps):
            card = QFrame()
            card.setObjectName("workflowStep")
            col = QVBoxLayout(card)
            col.setContentsMargins(9, 9, 9, 9)
            col.setSpacing(4)
            t = QLabel(name)
            t.setObjectName("workflowStepTitle")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d = QLabel(detail)
            d.setObjectName("workflowStepDetail")
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.setWordWrap(True)
            col.addWidget(t)
            col.addWidget(d)
            line.addWidget(card, 1)
            if index < len(steps) - 1:
                arrow = QLabel("›")
                arrow.setObjectName("workflowArrow")
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                line.addWidget(arrow)
        root.addLayout(line)


__all__ = [
    "PALETTE", "VISUAL_THEME_STYLE", "visual_card", "metric_card", "status_pill",
    "RadialModelDiagram", "CodeModelDiagram", "WorkflowPipelineWidget",
]
