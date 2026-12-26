"""Native PySide6 personal dashboard matching the user's 2026-11-22 reference.

Only presentation and view-model binding live here. Data comes from the
existing desktop snapshot, cognition bridge, feedback repository and the
read-only aggregation in personal_control_data.py.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QPointF, QRectF, QSize, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QBrush, QPolygonF
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
    QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)


PERSONAL_CONTROL_STYLE = r"""
QFrame#appTopBar { background:#FFFFFF; border:0; border-bottom:1px solid #E8EFEB; }
QLabel#topBarBrandMark { background:#0B8A5A; color:#FFFFFF; border-radius:10px; min-width:30px; max-width:30px; min-height:30px; max-height:30px; font-size:23px; }
QLabel#topBarBrandName { color:#183D2E; font-size:13px; font-weight:800; }
QLabel#topBarBrandSub { color:#93A198; font-size:8px; }
QFrame#sidebar { background:#FFFFFF; border:0; border-right:1px solid #E8EFEB; border-radius:0; }
QFrame#sidebarDivider { background:#E9EFEB; border:0; }
QToolButton#userAvatarButton { background:#E8F3EC; color:#176B49; border:1px solid #D5E8DB; border-radius:17px; min-width:34px; max-width:34px; min-height:34px; max-height:34px; font-weight:750; }
QWidget#pageHeadingHost { background:transparent; }
QFrame#personalDashboardCard {
    background: #FFFFFF; border: 1px solid #E8EFEB; border-radius: 14px;
}
QLabel#personalDashboardTitle { color: #172E25; font-size: 13px; font-weight: 750; }
QLabel#personalDashboardSub { color: #9AA9A1; font-size: 9px; }
QLabel#personalDashboardBody { color: #53685D; font-size: 10px; }
QLabel#personalDashboardEmpty { color: #99A79F; font-size: 10px; padding: 8px; }
QLabel#personalDashboardMuted { color: #91A198; font-size: 9px; }
QLabel#personalDashboardIcon { color: #0B7650; font-size: 15px; font-weight: 700; }
QProgressBar#goalImportance { border: 0; border-radius: 4px; background: #EAF1EC; height: 7px; text-align: center; }
QProgressBar#goalImportance::chunk { border-radius: 4px; background: #36B987; }
QFrame#personalHero { border: 1px solid #DDEDE5; border-radius: 15px; }
QFrame#aiAssistantSidebar { background: #FBFDFC; border-left: 1px solid #E8EFEB; }
QLabel#aiSidebarTitle { color: #1E4332; font-size: 13px; font-weight: 750; }
QLabel#aiSidebarBody { color: #697C71; font-size: 10px; }
QPushButton#aiActionButton { background: #FFFFFF; color: #315A46; border: 1px solid #E8EFEB; border-radius: 10px; padding: 9px 8px; text-align: left; font-size: 10px; font-weight: 650; }
QPushButton#aiActionButton:hover { background: #EFF8F2; border-color: #B9DDC7; color: #087B50; }
QLineEdit#aiPromptInput { background: #FFFFFF; border: 1px solid #E3ECE6; border-radius: 10px; padding: 8px; color: #244536; font-size: 10px; }
QPushButton#aiPromptSend { background: #0B9867; color: #FFFFFF; border: 0; border-radius: 18px; min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 15px; }
QToolButton#dashboardRecordRow { text-align: left; color: #294A39; background: transparent; border: 0; padding: 4px 2px; font-size: 10px; }
QToolButton#dashboardRecordRow:hover { background: #F2F8F4; border-radius: 6px; }
"""


class DashboardCard(QFrame):
    def __init__(self, title: str, glyph: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("personalDashboardCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(12, 10, 12, 10)
        self.root.setSpacing(7)
        header = QHBoxLayout()
        header.setSpacing(6)
        self.header_layout = header
        icon = QLabel(glyph)
        icon.setObjectName("personalDashboardIcon")
        icon.setFixedWidth(17)
        title_label = QLabel(title)
        title_label.setObjectName("personalDashboardTitle")
        header.addWidget(icon)
        header.addWidget(title_label, 1)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("personalDashboardSub")
            header.addWidget(sub)
        self.root.addLayout(header)
        self.content = QVBoxLayout()
        self.content.setSpacing(6)
        self.root.addLayout(self.content, 1)

    def clear_content(self):
        while self.content.count():
            item = self.content.takeAt(0)
            widget = item.widget()
            child_layout = item.layout()
            if widget is not None:
                widget.deleteLater()
            elif child_layout is not None:
                while child_layout.count():
                    nested = child_layout.takeAt(0)
                    if nested.widget():
                        nested.widget().deleteLater()

    def add_empty(self, text: str):
        label = QLabel(text)
        label.setObjectName("personalDashboardEmpty")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.content.addWidget(label, 1)


class LandscapeHeroBanner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("personalHero")
        self.setFixedHeight(122)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 18, 22, 14)
        layout.setSpacing(4)
        hour = datetime.now().hour
        greeting = "早上好" if hour < 11 else "下午好" if hour < 18 else "晚上好"
        self.greeting = QLabel(f"{greeting}，")
        self.greeting.setStyleSheet("color:#142F24;font-size:21px;font-weight:800;background:transparent;")
        self.headline = QLabel("继续向更好的自己前进。")
        self.headline.setStyleSheet("color:#142F24;font-size:21px;font-weight:800;background:transparent;")
        self.subtitle = QLabel("记录 · 理解 · 发现优势 · 开辟方法 · 行动 · 复利 · 进化")
        self.subtitle.setStyleSheet("color:#557565;font-size:10px;background:transparent;")
        layout.addWidget(self.greeting)
        layout.addWidget(self.headline)
        layout.addWidget(self.subtitle)
        layout.addStretch(1)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        gradient = QLinearGradient(0, 0, rect.width(), rect.height())
        gradient.setColorAt(0.0, QColor("#F1FAF5"))
        gradient.setColorAt(0.55, QColor("#DDEFEA"))
        gradient.setColorAt(1.0, QColor("#CBE5E2"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(rect, 15, 15)
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(rect), 15, 15)
        painter.setClipPath(clip)
        w, h = rect.width(), rect.height()
        # distant mountain layers, deliberately soft so the greeting remains legible
        for points, color in (
            ([(0,.68),(.13,.42),(.24,.61),(.39,.33),(.54,.62),(.70,.36),(.86,.60),(1,.34)], QColor(151,190,177,90)),
            ([(0,.77),(.16,.57),(.31,.71),(.49,.48),(.65,.70),(.82,.50),(1,.68)], QColor(115,171,149,82)),
            ([(0,.86),(.20,.72),(.39,.82),(.60,.65),(.78,.82),(1,.68)], QColor(79,151,121,64)),
        ):
            path = QPainterPath()
            for i, (x, y) in enumerate(points):
                point = QPointF(w*x, h*y)
                if i == 0:
                    path.moveTo(point)
                else:
                    prev = points[i-1]
                    mid = QPointF(w*(prev[0]+x)/2, h*(prev[1]+y)/2)
                    path.quadTo(QPointF(w*prev[0], h*prev[1]), mid)
                    path.lineTo(point)
            path.lineTo(w, h)
            path.lineTo(0, h)
            path.closeSubpath()
            painter.setBrush(color)
            painter.drawPath(path)
        # lake highlight
        lake = QLinearGradient(0, h*.77, 0, h)
        lake.setColorAt(0, QColor(225,245,238,90))
        lake.setColorAt(1, QColor(190,225,215,25))
        painter.setBrush(lake)
        painter.drawRect(0, int(h*.78), w, int(h*.22))
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#DCEDE4"), 1))
        painter.drawRoundedRect(rect.adjusted(0.5,0.5,-0.5,-0.5), 15, 15)
        painter.end()


class FiveStageGrowthFlywheel(QWidget):
    stageActivated = Signal(str)
    STAGES = (
        ("记录", "▣", "life_timeline", "#D7F1F8", "#078A75"),
        ("观察", "⌕", "history_evidence", "#DDF1F9", "#2389C9"),
        ("行动", "➤", "growth_practice", "#DDF5E9", "#18875D"),
        ("评价", "▥", "growth_experiments", "#DDEFFB", "#2385CA"),
        ("复盘", "↗", "personal_reflections", "#EAE4FB", "#6352D8"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(185, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hit: list[QRectF] = []
        self._hover = -1
        self._focus = 0
        self.setAccessibleName("成长飞轮")
        self.setAccessibleDescription("记录、观察、行动、评价、复盘五个同级环节围绕持续成长形成闭环。")

    def sizeHint(self):
        return QSize(230, 185)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w/2, h/2 + 2
        orbit_x = min(w*.32, 112)
        orbit_y = min(h*.34, 100)
        node_r = min(35.0, max(25.0, min(w,h)*.135))
        center_r = min(42.0, max(31.0, min(w,h)*.16))
        centers = []
        rects = []
        for i in range(5):
            a = math.radians(-90 + i*72)
            p = QPointF(cx + orbit_x*math.cos(a), cy + orbit_y*math.sin(a))
            centers.append(p)
            rects.append(QRectF(p.x()-node_r, p.y()-node_r, node_r*2, node_r*2))
        self._hit = rects
        # orbit and directed links
        painter.setPen(QPen(QColor("#DCE8E6"), 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx,cy), orbit_x, orbit_y)
        for i, point in enumerate(centers):
            nxt = centers[(i+1)%5]
            dx, dy = nxt.x()-point.x(), nxt.y()-point.y()
            dist = max(math.hypot(dx,dy), 1)
            ux, uy = dx/dist, dy/dist
            start = QPointF(point.x()+ux*(node_r+2), point.y()+uy*(node_r+2))
            end = QPointF(nxt.x()-ux*(node_r+5), nxt.y()-uy*(node_r+5))
            painter.setPen(QPen(QColor("#C5D8D2"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(start,end)
            tip = end
            left = QPointF(tip.x()-ux*6-uy*3, tip.y()-uy*6+ux*3)
            right = QPointF(tip.x()-ux*6+uy*3, tip.y()-uy*6-ux*3)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#C5D8D2"))
            painter.drawPolygon(QPolygonF([tip,left,right]))
        # central identity
        center = QRectF(cx-center_r, cy-center_r, center_r*2, center_r*2)
        painter.setPen(QPen(QColor("#E8F0EC"), 1))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(center)
        painter.setPen(QColor("#173C2D"))
        font = QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(QRectF(center.left()+2,center.top()+17,center.width()-4,center.height()-30),
                         Qt.AlignmentFlag.AlignCenter, "持续\n成长")
        for i, (title, glyph, _route, fill, accent) in enumerate(self.STAGES):
            rect = rects[i]
            hovered = i == self._hover
            painter.setPen(QPen(QColor(accent) if hovered else QColor(fill).darker(115), 1.3))
            painter.setBrush(QColor(fill))
            painter.drawEllipse(rect)
            if hovered:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(accent), 1.5))
                painter.drawEllipse(rect.adjusted(-2,-2,2,2))
            painter.setPen(QColor(accent))
            painter.setFont(QFont("Segoe UI Symbol", 15, QFont.Weight.Bold))
            painter.drawText(QRectF(rect.left(),rect.top()+2,rect.width(),rect.height()*.56),
                             Qt.AlignmentFlag.AlignCenter, glyph)
            painter.setPen(QColor("#355D4A"))
            painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            painter.drawText(QRectF(rect.left()-2,rect.top()+rect.height()*.56,rect.width()+4,rect.height()*.34),
                             Qt.AlignmentFlag.AlignCenter, title)
        painter.end()

    def mouseMoveEvent(self, event):  # noqa: N802
        self._hover = next((i for i, rect in enumerate(self._hit) if rect.contains(event.position())), -1)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._hover >= 0 else Qt.CursorShape.ArrowCursor)
        self.update()

    def leaveEvent(self, event):  # noqa: N802
        self._hover = -1
        self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            for i, rect in enumerate(self._hit):
                if rect.contains(event.position()):
                    self._focus = i
                    self.stageActivated.emit(self.STAGES[i][2])
                    self.update()
                    return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._focus = (self._focus-1) % 5
            self.update()
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._focus = (self._focus+1) % 5
            self.update()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.stageActivated.emit(self.STAGES[self._focus][2])
        else:
            super().keyPressEvent(event)


class GoalOverviewCard(DashboardCard):
    navigateRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__("年度目标", "◎", "", parent)
        self.year_label = QLabel(f"{datetime.now().year}年 · 人工确认目标与价值创造")
        self.year_label.setObjectName("personalDashboardSub")
        self.content.addWidget(self.year_label)
        self.rows_host = QVBoxLayout()
        self.rows_host.setSpacing(7)
        self.content.addLayout(self.rows_host, 1)
        self._goal_rows: list[QWidget] = []

    def set_goals(self, goals: list[dict[str, Any]]):
        while self.rows_host.count():
            item = self.rows_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._goal_rows.clear()
        if not goals:
            empty = QLabel("尚无已确认的长期目标\n先在成长与经验中确认目标；这里不会生成虚构进度。")
            empty.setObjectName("personalDashboardEmpty")
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rows_host.addWidget(empty, 1)
            button = QPushButton("设定长期目标  ›")
            button.setFlat(True)
            button.clicked.connect(lambda: self.navigateRequested.emit("long_term_goals"))
            self.rows_host.addWidget(button)
            return
        for goal in goals[:3]:
            row = QWidget()
            layout = QVBoxLayout(row)
            layout.setContentsMargins(0,0,0,0)
            layout.setSpacing(3)
            line = QHBoxLayout()
            title = QLabel(str(goal.get("title") or "未命名目标"))
            title.setObjectName("personalDashboardBody")
            title.setWordWrap(True)
            importance = max(1, min(5, int(goal.get("importance") or 1)))
            rank = QLabel(f"重要度 {importance}/5")
            rank.setObjectName("personalDashboardMuted")
            line.addWidget(title,1)
            line.addWidget(rank)
            bar = QProgressBar()
            bar.setObjectName("goalImportance")
            bar.setRange(0,100)
            bar.setValue(importance*20)
            bar.setTextVisible(False)
            bar.setFixedHeight(7)
            layout.addLayout(line)
            layout.addWidget(bar)
            self.rows_host.addWidget(row)
            self._goal_rows.append(row)


class TodayFocusCard(DashboardCard):
    navigateRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__("今日重点", "◎", "", parent)

    def set_items(self, items: list[dict[str, Any]]):
        self.clear_content()
        if not items:
            self.add_empty("当前没有已记录的待处理事项。\n目标建议与实际任务分开展示，不会把候选建议伪装成待办。")
            return
        for item in items[:3]:
            button = QToolButton()
            button.setObjectName("dashboardRecordRow")
            state = str(item.get("state") or "待查看")
            glyph = "●" if item.get("kind") == "attention" else "○"
            button.setText(f"{glyph}  {item.get('title','待处理事项')}\n     {item.get('detail','')} · {state}")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setToolTip(str(item.get("detail") or ""))
            button.clicked.connect(lambda checked=False, route=item.get("route", "work"): self.navigateRequested.emit(route))
            self.content.addWidget(button)


class RecentRecordsCard(DashboardCard):
    navigateRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__("最近记录", "◷", "", parent)
        self.view_all_button = QToolButton()
        self.view_all_button.setObjectName("dashboardRecordRow")
        self.view_all_button.setText("查看全部  ›")
        self.view_all_button.clicked.connect(lambda: self.navigateRequested.emit("growth_overview"))
        self.header_layout.addWidget(self.view_all_button)

    def set_records(self, records: list[dict[str, Any]]):
        self.clear_content()
        if not records:
            self.add_empty("暂无最近记录。完成真实记录、反思或项目事件后会在这里汇总。")
            return
        for item in records[:4]:
            row = QToolButton()
            row.setObjectName("dashboardRecordRow")
            row.setText(f"{item.get('time_label','')}   {item.get('title','未命名记录')}")
            row.setToolTip(f"{item.get('source','')} · {item.get('detail','')}")
            row.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            row.clicked.connect(lambda checked=False, route=item.get("route", "growth_overview"): self.navigateRequested.emit(route))
            self.content.addWidget(row)
        self.content.addStretch(1)


class GrowthTrendChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(105)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._series: list[dict[str, Any]] = []
        self._count = 0

    def set_series(self, series: list[dict[str, Any]], count: int = 0):
        self._series = list(series or [])
        self._count = int(count or 0)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(27, 12, -10, -24)
        if len(self._series) < 2:
            painter.setPen(QColor("#9AA9A1"))
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "暂无足够的带日期记录\n记录活跃度不等同于能力增长")
            painter.end()
            return
        values = [int(item.get("count") or 0) for item in self._series]
        max_value = max(max(values), 1)
        for tick in range(4):
            y = rect.bottom() - rect.height()*tick/3
            painter.setPen(QPen(QColor("#EDF2EE"), 1))
            painter.drawLine(QPointF(rect.left(),y), QPointF(rect.right(),y))
            painter.setPen(QColor("#91A198"))
            painter.setFont(QFont("Microsoft YaHei UI", 7))
            painter.drawText(QRectF(0,y-7,22,14), Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,
                             str(round(max_value*tick/3)))
        points = []
        for i, value in enumerate(values):
            x = rect.left() + rect.width()*i/(len(values)-1)
            y = rect.bottom() - rect.height()*value/max_value
            points.append(QPointF(x,y))
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        area = QPainterPath(path)
        area.lineTo(rect.right(),rect.bottom())
        area.lineTo(rect.left(),rect.bottom())
        area.closeSubpath()
        fill = QLinearGradient(0,rect.top(),0,rect.bottom())
        fill.setColorAt(0,QColor(61,190,137,90))
        fill.setColorAt(1,QColor(61,190,137,8))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(area)
        painter.setPen(QPen(QColor("#20AE78"),2.2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(QPen(QColor("#20AE78"),1.8))
        for point in points[::max(1,len(points)//7)]:
            painter.drawEllipse(point,2.7,2.7)
        painter.setPen(QColor("#8C9D93"))
        painter.setFont(QFont("Microsoft YaHei UI",7))
        labels = [self._series[i].get("date","")[5:] for i in (0, len(self._series)//2, len(self._series)-1)]
        for i, label in enumerate(labels):
            x = rect.left() if i == 0 else rect.center().x() if i == 1 else rect.right()-32
            painter.drawText(QRectF(x,rect.bottom()+5,42,14),Qt.AlignmentFlag.AlignLeft,label)
        painter.end()


class GrowthTrendCard(DashboardCard):
    def __init__(self, parent=None):
        super().__init__("成长趋势", "⌁", "近30天记录活跃度", parent)
        self.summary = QLabel("等待真实记录")
        self.summary.setObjectName("personalDashboardSub")
        self.content.addWidget(self.summary)
        self.chart = GrowthTrendChart()
        self.content.addWidget(self.chart,1)

    def set_series(self, series: list[dict[str, Any]], count: int):
        self.chart.set_series(series, count)
        self.summary.setText(f"近30天 · {count} 条有日期记录" if series else "近30天 · 历史记录不足")


class InsightCard(DashboardCard):
    navigateRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__("AI 洞察", "✣", "", parent)
        self.text = QLabel("尚无已保存的洞察。")
        self.text.setObjectName("personalDashboardBody")
        self.text.setWordWrap(True)
        self.content.addWidget(self.text,1)
        self.evidence = QPushButton("▤  证据：0 条记录   ›")
        self.evidence.setFlat(True)
        self.evidence.setStyleSheet("text-align:left;color:#49725D;font-size:9px;")
        self.evidence.clicked.connect(lambda: self.navigateRequested.emit("history_evidence"))
        self.content.addWidget(self.evidence)

    def set_insight(self, insight: dict[str, Any]):
        self.text.setText(str(insight.get("text") or "尚无已保存的洞察。"))
        self.evidence.setText(f"▤  {insight.get('source','来源未标注')} · 证据 {int(insight.get('evidence_count') or 0)} 条   ›")


class PersonalControlWorkspace(QWidget):
    navigateRequested = Signal(str)
    mentorRequested = Signal(str)
    refreshRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("personalControlWorkspace")
        root = QVBoxLayout(self)
        root.setContentsMargins(7, 6, 7, 7)
        root.setSpacing(9)
        self.hero = LandscapeHeroBanner()
        root.addWidget(self.hero)

        grid = QGridLayout()
        grid.setContentsMargins(0,0,0,0)
        grid.setHorizontalSpacing(9)
        grid.setVerticalSpacing(9)
        self.goals = GoalOverviewCard()
        self.flywheel_card = DashboardCard("成长飞轮", "◎", "", self)
        self.flywheel = FiveStageGrowthFlywheel()
        self.flywheel_card.content.addWidget(self.flywheel,1)
        self.today = TodayFocusCard()
        self.recent = RecentRecordsCard()
        self.trend = GrowthTrendCard()
        self.insight = InsightCard()
        grid.addWidget(self.goals,0,0)
        grid.addWidget(self.flywheel_card,0,1)
        grid.addWidget(self.today,0,2)
        grid.addWidget(self.recent,1,0)
        grid.addWidget(self.trend,1,1)
        grid.addWidget(self.insight,1,2)
        for column in range(3):
            grid.setColumnStretch(column,1)
        grid.setRowStretch(0, 11)
        grid.setRowStretch(1, 9)
        root.addLayout(grid,1)
        self.goals.navigateRequested.connect(self.navigateRequested)
        self.today.navigateRequested.connect(self.navigateRequested)
        self.recent.navigateRequested.connect(self.navigateRequested)
        self.insight.navigateRequested.connect(self.navigateRequested)
        self.flywheel.stageActivated.connect(self.navigateRequested)
        self._dashboard_payload: dict[str, Any] = {}

    def set_dashboard_payload(self, payload: dict[str, Any]):
        self._dashboard_payload = dict(payload or {})
        self.goals.set_goals(self._dashboard_payload.get("goals", []))
        self.today.set_items(self._dashboard_payload.get("focus", []))
        self.recent.set_records(self._dashboard_payload.get("recent", []))
        self.trend.set_series(self._dashboard_payload.get("trend", []), self._dashboard_payload.get("trend_record_count", 0))
        insight = dict(self._dashboard_payload.get("insight", {}) or {})
        source_errors = self._dashboard_payload.get("source_errors") or []
        if source_errors:
            detail = "；".join(str(item)[:90] for item in source_errors[:2])
            insight["text"] = (str(insight.get("text") or "") + "\n部分数据源读取异常：" + detail).strip()
        self.insight.set_insight(insight)

    def set_project_snapshot(self, snapshot: dict[str, Any]):
        payload = dict(self._dashboard_payload)
        projects = snapshot.get("projects", []) if isinstance(snapshot, dict) else []
        payload["project_count"] = len(projects)
        payload["project_available_count"] = sum(1 for item in projects if item.get("exists"))
        self._dashboard_payload = payload

    def set_autonomy_snapshot(self, data: dict[str, Any]):
        items = []
        for row in (data.get("attention_required") or [])[:3]:
            items.append({"title": row.get("summary") or row.get("kind") or "待处理事项",
                          "detail": row.get("project_id") or "", "state": "需要处理",
                          "route": "work", "kind": "attention"})
        for row in (data.get("work", {}).get("tickets") or []):
            if row.get("state") in {"ready", "running", "queued", "pending"} and len(items)<3:
                items.append({"title": row.get("capability") or row.get("id") or "已登记工单",
                              "detail": row.get("project_id") or "", "state": row.get("state"),
                              "route": "work", "kind": "ticket"})
        if items:
            self.today.set_items(items)

    def set_error(self, message: str):
        self._dashboard_payload["data_status"] = message
        self.insight.text.setText(message)


class AIAssistantSidebar(QFrame):
    mentorRequested = Signal(str)

    ACTIONS = (
        ("▥", "分析成长进展", "请基于我已有的成长记录、目标和证据，分析目前的成长进展。区分事实、假设和证据不足。"),
        ("☷", "规划下一步行动", "请基于已保存目标和当前项目状态，提出可验证的下一步行动；不要自动执行。"),
        ("▧", "总结经验方法", "请从已保存的实践、反思和证据中总结可复用方法，并标注来源和适用边界。"),
        ("▦", "生成学习计划", "请根据已确认的成长目标，设计一个可验证的学习计划，先给出候选供我确认。"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiAssistantSidebar")
        self.setFixedWidth(164)
        root = QVBoxLayout(self)
        root.setContentsMargins(9, 12, 9, 10)
        root.setSpacing(9)
        brand = QLabel("◉")
        brand.setStyleSheet("color:#0A8C5C;font-size:21px;font-weight:800;")
        title = QLabel("AI 助手")
        title.setObjectName("aiSidebarTitle")
        heading = QHBoxLayout()
        heading.addWidget(brand)
        heading.addWidget(title)
        heading.addStretch(1)
        root.addLayout(heading)
        intro = QLabel("基于你的目标、项目和成长记录，提供可追溯的建议。")
        intro.setObjectName("aiSidebarBody")
        intro.setWordWrap(True)
        root.addWidget(intro)
        for glyph, label, prompt in self.ACTIONS:
            button = QPushButton(f"{glyph}  {label}")
            button.setObjectName("aiActionButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, text=prompt: self.mentorRequested.emit(text))
            root.addWidget(button)
        root.addStretch(1)
        prompt_row = QHBoxLayout()
        self.prompt = QLineEdit()
        self.prompt.setObjectName("aiPromptInput")
        self.prompt.setPlaceholderText("告诉我你想做什么…")
        self.prompt.returnPressed.connect(self._send)
        send = QPushButton("➤")
        send.setObjectName("aiPromptSend")
        send.clicked.connect(self._send)
        prompt_row.addWidget(self.prompt,1)
        prompt_row.addWidget(send)
        root.addLayout(prompt_row)

    def _send(self):
        value = self.prompt.text().strip()
        if not value:
            return
        self.mentorRequested.emit(value)
        self.prompt.clear()
