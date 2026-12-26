# -*- coding: utf-8 -*-
"""GrowthMentor V2.10: four specialized, read-only Qt business compositions.

The approved HTML specifies visual structure, not verified business facts.
No database writes, fabricated project events, simulated Agent runs or
additional QMainWindow. The existing unified shell and two navigation rows stay.
"""
from __future__ import annotations

from math import cos, pi, sin
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QBrush, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout, QSplitter,
    QScrollArea, QPushButton, QTextEdit, QTreeWidget, QTreeWidgetItem,
    QSizePolicy, QComboBox, QLineEdit, QGraphicsDropShadowEffect,
)
from app.desktop.gm61_native20_pages import fmt, record_title, date_title
from app.desktop.gm61_native28_fidelity import FidelityPage28

FOCUS_ROUTES_210 = (
    'growth.growth_map', 'projects.project_timeline',
    'autonomous.ai_employees', 'knowledge_data.library',
)
EDITORIAL_QSS_210 = r'''
QFrame#gm210Panel { background:#FFFFFF; border:1px solid #E2ECE5; border-radius:12px; }
QFrame#gm210Soft { background:#F2F9F4; border:1px solid #DDEDE1; border-radius:9px; }
QLabel#gm210Header { color:#1B603D; font-size:13px; font-weight:750; }
QLabel#gm210Caption { color:#718B79; font-size:10px; }
QLabel#gm210ItemTitle { color:#2D6547; font-size:12px; font-weight:700; }
QLabel#gm210Warning { color:#587765; font-size:10px; background:#EFF7F1; padding:7px; border-radius:6px; }
QFrame#gm210SurfaceHead { background:#FFFFFF; border:0; border-bottom:1px solid #EDF2EE; }
QLabel#gm210Mark { background:#E9F7ED; color:#208B58; border-radius:8px; min-width:24px; max-width:24px; min-height:24px; max-height:24px; font-size:13px; font-weight:800; qproperty-alignment: AlignCenter; }
QFrame#gm210GrowthSurface { background:#FFFFFF; border:1px solid #E7EFE9; border-radius:16px; }
QFrame#gm210GrowthSurfaceHead { background:#FFFFFF; border:0; border-bottom:1px solid #EDF2EE; min-height:47px; max-height:47px; }
QLabel#gm210GrowthMark { background:#E9F7ED; color:#208B58; border-radius:8px; min-width:24px; max-width:24px; min-height:24px; max-height:24px; font-size:13px; font-weight:800; qproperty-alignment: AlignCenter; }
QLabel#gm210GrowthHeader { color:#294D38; font-size:12px; font-weight:800; }
QLabel#gm210GrowthCaption { color:#9AA69F; font-size:9px; }
QLabel#gm210Legend { color:#78887F; font-size:9px; }
QLabel#gm210LegendDot { min-width:8px; max-width:8px; min-height:8px; max-height:8px; border-radius:4px; }
QPushButton#gm210ViewPill { background:#FFFFFF; color:#587064; border:1px solid #E3ECE6; border-radius:9px; padding:0 11px; min-height:32px; max-height:32px; font-size:10px; }
QPushButton#gm210ViewPill:checked { background:#E9F7ED; color:#1B7148; border-color:#BBDCC6; font-weight:700; }
QComboBox#gm210Select { background:#FFFFFF; color:#587064; border:1px solid #E3ECE6; border-radius:9px; padding:5px 10px; min-height:32px; max-height:32px; min-width:88px; font-size:10px; }
QPushButton#gm210Reset { background:#FFFFFF; color:#587064; border:1px solid #E3ECE6; border-radius:9px; padding:0 12px; min-height:32px; max-height:32px; font-size:10px; }
QFrame#gm210Inspector { background:#FFFFFF; border:0; }
QLabel#gm210InspectorKicker { color:#779082; font-size:9px; font-weight:700; }
QLabel#gm210InspectorTitle { color:#2C513C; font-size:13px; font-weight:800; }
QLabel#gm210InspectorBody { color:#718279; font-size:10px; }
QLabel#gm210InspectorSection { color:#7A9B86; font-size:9px; font-weight:800; }
QLabel#gm210TimelineTitle { color:#315640; font-size:11px; font-weight:700; }
QLabel#gm210TimelineBody { color:#819087; font-size:9px; }
QLabel#gm210InspectorNote { color:#63776A; font-size:10px; background:#F5FAF6; border-left:3px solid #78C495; padding:10px 12px; border-radius:0 9px 9px 0; }
QLabel#gm210Chip { color:#477D5A; background:#EFF7F1; border-radius:20px; padding:4px 8px; font-size:9px; }
QPushButton#gm210Event { background:#F7FCF8; color:#2C6746; text-align:left; border:1px solid #D9E9DE; border-left:4px solid #65AE80; border-radius:8px; padding:12px; font-size:11px; }
QPushButton#gm210Event:hover { background:#EAF8EF; border-color:#94C7A3; }
QTreeWidget#gm210LibraryTree { background:#FFFFFF; border:0; color:#335D42; }
QTextEdit#gm210Reader { background:#FFFFFF; border:0; color:#2B533B; font-size:11px; padding:8px; }
QLabel#gm210GrowthPageTitle { color:#173E2E; font-size:24px; font-weight:800; }
QLabel#gm210GrowthPageSubtitle { color:#72837A; font-size:11px; }
QWidget#gm210GrowthBodyScroll { background:transparent; border:0; }
QScrollArea#gm210GrowthBodyScroll QScrollBar:vertical { width:6px; background:transparent; margin:2px 0; }
QScrollArea#gm210GrowthBodyScroll QScrollBar::handle:vertical { background:#D5E5D9; border-radius:3px; min-height:28px; }
QScrollArea#gm210GrowthBodyScroll QScrollBar::add-line:vertical,QScrollArea#gm210GrowthBodyScroll QScrollBar::sub-line:vertical { height:0; }
QWidget#gm20Page_growth_growth_map { background:#F5F8F5; }
'''


def _label(text, role='gm210Caption', wrap=True):
    l=QLabel(str(text));l.setObjectName(role);l.setWordWrap(wrap)
    l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return l


def _panel(title, note=''):
    p=QFrame();p.setObjectName('gm210Panel')
    v=QVBoxLayout(p);v.setContentsMargins(14,13,14,13);v.setSpacing(9)
    v.addWidget(_label(title,'gm210Header'))
    if note:v.addWidget(_label(note,'gm210Caption'))
    return p,v


def _surface210(title):
    """Native Qt surface matching the approved HTML card geometry."""
    frame=QFrame();frame.setObjectName('gm210GrowthSurface')
    shadow=QGraphicsDropShadowEffect(frame)
    shadow.setBlurRadius(26)
    shadow.setOffset(0,8)
    shadow.setColor(QColor(24,67,45,18))
    frame.setGraphicsEffect(shadow)
    outer=QVBoxLayout(frame);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
    head=QFrame();head.setObjectName('gm210GrowthSurfaceHead');head.setFixedHeight(47)
    hh=QHBoxLayout(head);hh.setContentsMargins(14,0,14,0);hh.setSpacing(9)
    mark=QLabel('✦');mark.setObjectName('gm210GrowthMark');hh.addWidget(mark)
    hh.addWidget(_label(title,'gm210GrowthHeader'));hh.addStretch(1)
    outer.addWidget(head)
    body=QWidget();body_layout=QVBoxLayout(body);body_layout.setContentsMargins(14,14,14,14);body_layout.setSpacing(8)
    outer.addWidget(body,1)
    return frame,body_layout


def _split(left,right,sizes=(780,330)):
    s=QSplitter(Qt.Orientation.Horizontal);s.setChildrenCollapsible(False)
    s.addWidget(left);s.addWidget(right);s.setSizes(list(sizes))
    s.setStretchFactor(0,3);s.setStretchFactor(1,1)
    return s


def _diagram_font(size, bold, family="Microsoft YaHei"):
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    return font


class ConceptDiagram210(QWidget):
    """Architectural diagram only. Never presents a plan role as a registered agent."""
    node_chosen=Signal(str)
    def __init__(self,kind,parent=None):
        super().__init__(parent)
        self.kind=kind
        self.setObjectName('gm210Diagram_'+kind)
        self.setMinimumHeight(270 if kind=='flywheel' else 375)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self._clicks=[]

    @staticmethod
    def font(size=15,bold=False):
        return _diagram_font(size, bold, "Microsoft YaHei UI")

    def text(self,p,rect,text,sz=15,color='#266445',bold=False):
        p.setFont(self.font(sz,bold));p.setPen(QPen(QColor(color)))
        p.drawText(rect,Qt.AlignmentFlag.AlignCenter,str(text))

    def rounded(self,p,rect,color='#E8F5EC',border='#B6DAC1',r=15):
        p.setPen(QPen(QColor(border),1.5));p.setBrush(QBrush(QColor(color)))
        p.drawRoundedRect(rect,r,r)

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        p.fillRect(self.rect(),QColor('#FFFFFF'))
        w,h=1000,570
        scale=min(max(1,self.width()-20)/w,max(1,self.height()-20)/h)
        p.translate((self.width()-scale*w)/2,(self.height()-scale*h)/2)
        p.scale(scale,scale)
        self._clicks=[]
        if self.kind=='growth': self._growth(p)
        elif self.kind=='flywheel': self._flywheel(p)
        else:self._org(p)
        p.end()

    def _growth(self,p):
        names=['认识自己','提炼经验','发现优势','规划行动','实践项目','证据回流','经验复盘','方法沉淀']
        colors=['#E9F6ED','#EAF4FB','#F9EEDC','#E9F2E7']
        cx,cy=500,280
        p.setPen(QPen(QColor('#B4D8C2'),2))
        for i in range(8):
            t=-pi/2+2*pi*i/8
            a=QPointF(cx+278*cos(t),cy+192*sin(t))
            t2=-pi/2+2*pi*((i+1)%8)/8
            b=QPointF(cx+278*cos(t2),cy+192*sin(t2))
            p.drawLine(a,b)
        for i,name in enumerate(names):
            t=-pi/2+2*pi*i/8
            x=cx+278*cos(t);y=cy+192*sin(t)
            rect=QRectF(x-90,y-35,180,70)
            self.rounded(p,rect,colors[i%len(colors)],'#C5DFCF',35)
            self.text(p,rect,name,17,'#32684A',True)
            self._clicks.append((rect,name))
        p.setBrush(QColor('#158254'));p.setPen(QPen(QColor('#158254'),1))
        p.drawEllipse(QRectF(cx-103,cy-98,206,196))
        self.text(p,QRectF(cx-95,cy-40,190,41),'个人认知',23,'#FFFFFF',True)
        self.text(p,QRectF(cx-95,cy+12,190,38),'实践 ↔ 认知',15,'#D8F6E2')
        self.text(p,QRectF(80,525,840,32),'阶段是认知实践框架；实际关系需绑定可追溯的项目事件与来源',13,'#819789')

    def _flywheel(self,p):
        nodes=[('实践情境',85,235),('工作与任务',360,95),('人 / AI 协同',620,95),
               ('成果与证据',815,235),('复盘与经验',680,420),('认知与方法',365,420)]
        p.setPen(QPen(QColor('#A7D6B7'),3))
        pts=[QPointF(x+87,y+35) for _,x,y in nodes]
        for a,b in zip(pts,pts[1:]+pts[:1]):p.drawLine(a,b)
        for i,(n,x,y) in enumerate(nodes):
            rect=QRectF(x,y,175,72)
            self.rounded(p,rect,['#E6F3EB','#E8F4F9','#EFEAF8','#E6F3EB','#FAF0DE','#EDEAF7'][i],r=12)
            self.text(p,rect,n,17,'#326C4C',True)
            self._clicks.append((rect,n))
        self.rounded(p,QRectF(340,225,320,132),'#DFF3E7','#9DCCAF',65)
        self.text(p,QRectF(350,243,300,50),'实践 ↔ 认知飞轮',23,'#20754C',True)
        self.text(p,QRectF(358,301,285,34),'任务进展形成复盘证据',13,'#779885')

    def _org(self,p):
        roles=['任务规划','研究分析','工程执行','知识数据','质量评测','成长研究']
        self.rounded(p,QRectF(360,25,280,71),'#E8F5EC')
        self.text(p,QRectF(360,27,280,33),'任务总控（统一调度）',18,'#235B3D',True)
        self.text(p,QRectF(360,60,280,24),'工作流中的调度职责',12,'#7D9585')
        p.setPen(QPen(QColor('#9FCDAE'),2.5))
        p.drawLine(QPointF(500,98),QPointF(500,163))
        p.drawLine(QPointF(90,163),QPointF(910,163))
        for i,role in enumerate(roles):
            x=15+i*167
            p.drawLine(QPointF(x+76,163),QPointF(x+76,213))
            rect=QRectF(x,213,154,205)
            self.rounded(p,rect,'#F6FBF7' if i%2==0 else '#F9FBFA','#D6E8DB',14)
            self.text(p,QRectF(x+3,229,148,47),role+'员工',17,'#386E4D',True)
            self.text(p,QRectF(x+8,292,138,38),'方案角色',13,'#5B9570')
            self.text(p,QRectF(x+8,333,138,34),'非注册证明',12,'#8FA698')
            self._clicks.append((rect,role))
        self.text(p,QRectF(40,465,920,43),'6 个同级岗位为设计模板；Skill 挂载 / 授权工具必须读取真实 Registry',14,'#81988A')

    def mousePressEvent(self,event):
        scale=min(max(1,self.width()-20)/1000,max(1,self.height()-20)/570)
        x=(event.position().x()-(self.width()-scale*1000)/2)/scale
        y=(event.position().y()-(self.height()-scale*570)/2)/scale
        for rect,name in reversed(self._clicks):
            if rect.contains(x,y):self.node_chosen.emit(name);return
        super().mousePressEvent(event)


class CognitionNetwork210(QWidget):
    """Native Qt rendering of the approved six-cluster cognition network.

    The HTML reference explicitly calls these nodes and edges illustrative.
    This widget preserves that boundary and does not bind invented facts.
    """
    node_chosen = Signal(str, str)

    GROUPS = (
        ('经历', '#4D9BB6', ((170, 120), (230, 180), (125, 230), (240, 270)),
         ('科研阶段', '项目实践', '学习记录', '工作任务')),
        ('模式', '#53B77A', ((680, 120), (750, 190), (670, 250), (785, 280)),
         ('系统化拆解', '持续迭代', '证据驱动', '主动复盘')),
        ('能力', '#8A75C9', ((690, 370), (770, 410), (630, 430)),
         ('系统思维', '问题诊断', '方案设计')),
        ('兴趣', '#D99A3E', ((220, 390), (130, 420), (290, 440)),
         ('AI 与智能硬件', '科研方法', '机器人')),
        ('价值', '#D97791', ((440, 75), (500, 105), (560, 75)),
         ('长期主义', '严谨求证', '创造价值')),
        ('目标', '#55A7A0', ((430, 380), (500, 430), (550, 390)),
         ('能力验证', '形成方法', '跨域迁移')),
    )
    FILTERS = {
        'all': None,
        'experience': '经历',
        'ability': '能力',
        'interest': '兴趣',
        'goal': '目标',
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('gm210Diagram_growth')
        self.setFixedHeight(445)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.view = 'all'
        self.layout_mode = 'cluster'
        self._click_targets = []

    def set_view(self, view: str):
        self.view = view if view in self.FILTERS else 'all'
        self.update()

    def set_layout_mode(self, mode: str):
        self.layout_mode = mode if mode in ('cluster', 'radial') else 'cluster'
        self.update()

    def reset_view(self):
        self.view = 'all'
        self.layout_mode = 'cluster'
        self.update()

    @staticmethod
    def _font(size=12, bold=False):
        return _diagram_font(size, bold)

    @staticmethod
    def _alpha(color: str, alpha: int):
        c = QColor(color)
        c.setAlpha(alpha)
        return c

    def _geometry(self):
        if self.layout_mode == 'cluster':
            return self.GROUPS
        # Radial alternative: retain group membership and node count while
        # moving the six clusters evenly around the center.
        import math
        result = []
        cx, cy = 455.0, 245.0
        for i, (name, color, pts, labels) in enumerate(self.GROUPS):
            angle = -math.pi / 2 + i * math.pi / 3
            gx = cx + 250 * math.cos(angle)
            gy = cy + 175 * math.sin(angle)
            offsets = ((-35, -22), (35, -8), (-18, 34), (48, 30))
            new_pts = tuple((gx + offsets[j][0], gy + offsets[j][1]) for j in range(len(pts)))
            result.append((name, color, new_pts, labels))
        return tuple(result)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor('#FFFFFF'))
        vw, vh = 900.0, 490.0
        # SVG viewBox 900x490 in a 100%-wide, 445px-high HTML viewport.
        scale = min(max(1.0, self.width()) / vw, max(1.0, self.height()) / vh)
        ox = (self.width() - vw * scale) / 2
        oy = (self.height() - vh * scale) / 2
        p.translate(ox, oy)
        p.scale(scale, scale)
        self._click_targets = []
        groups = self._geometry()
        center = (455.0, 245.0)

        # Cluster halos and headings.
        for name, color, points, labels in groups:
            active = self.FILTERS.get(self.view) in (None, name)
            alpha = 18 if active else 5
            cx = sum(x for x, _ in points) / len(points)
            cy = sum(y for _, y in points) / len(points)
            rx, ry = (115, 75) if self.layout_mode == 'cluster' else (78, 58)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._alpha(color, alpha))
            p.drawEllipse(QRectF(cx-rx, cy-ry, rx*2, ry*2))
            p.setFont(self._font(12, True))
            p.setPen(self._alpha(color, 255 if active else 65))
            heading_rect=QRectF(cx-75, max(3, cy-104), 150, 20)
            p.drawText(heading_rect, Qt.AlignmentFlag.AlignCenter, name)

        # Center-to-node and within-cluster relationships.
        for name, color, points, labels in groups:
            active = self.FILTERS.get(self.view) in (None, name)
            alpha = 122 if active else 22
            pen = QPen(self._alpha(color, alpha), 1.3)
            p.setPen(pen)
            for point in points:
                p.drawLine(QPointF(*center), QPointF(*point))
            p.setPen(QPen(self._alpha(color, 75 if active else 16), 1.0))
            for j, point in enumerate(points):
                nxt = points[(j + 1) % len(points)]
                p.drawLine(QPointF(*point), QPointF(*nxt))

        # Nodes and labels.
        for name, color, points, labels in groups:
            active = self.FILTERS.get(self.view) in (None, name)
            for (x, y), label_text in zip(points, labels):
                opacity = 255 if active else 55
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._alpha(color, 45 if active else 12))
                p.drawEllipse(QPointF(x, y), 17, 17)
                p.setBrush(self._alpha(color, opacity))
                p.setPen(QPen(QColor('#FFFFFF'), 2))
                p.drawEllipse(QPointF(x, y), 7, 7)
                p.setPen(self._alpha('#819087', opacity))
                p.setFont(self._font(8, False))
                fm=p.fontMetrics()
                p.drawText(QPointF(x-fm.horizontalAdvance(label_text)/2, y+29), label_text)
                self._click_targets.append((QRectF(x-19, y-19, 38, 38), label_text, name))

        # Personal cognition hub.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._alpha('#168653', 34))
        p.drawEllipse(QPointF(*center), 38, 38)
        p.setBrush(QColor('#168653'))
        p.drawEllipse(QPointF(*center), 27, 27)
        p.setPen(QColor('#FFFFFF'))
        p.setFont(self._font(16, True))
        p.drawText(QRectF(center[0]-22, center[1]-15, 44, 30),
                   Qt.AlignmentFlag.AlignCenter, '我')
        p.end()

    def mousePressEvent(self, event):
        vw, vh = 900.0, 490.0
        scale = min(max(1.0, self.width()) / vw, max(1.0, self.height()) / vh)
        ox = (self.width() - vw * scale) / 2
        oy = (self.height() - vh * scale) / 2
        x = (event.position().x() - ox) / scale
        y = (event.position().y() - oy) / scale
        for rect, title, group in reversed(self._click_targets):
            if rect.contains(x, y):
                self.node_chosen.emit(title, group)
                return
        super().mousePressEvent(event)


class GrowthTrajectory210(QWidget):
    """Small illustrative curve matching the approved HTML trajectory panel."""
    @staticmethod
    def _font(size=8, bold=False):
        return _diagram_font(size, bold)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('gm210GrowthTrajectory')
        self.setFixedHeight(112)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor('#FFFFFF'))
        vw, vh = 900.0, 125.0
        # Match the HTML SVG viewport: width 100%, height 112px, viewBox 900x125.
        scale = min(max(1.0, self.width())/vw, max(1.0, self.height())/vh)
        ox = (self.width()-vw*scale)/2
        oy = (self.height()-vh*scale)/2
        p.translate(ox, oy)
        p.scale(scale, scale)

        line = QPainterPath()
        line.moveTo(35, 92)
        line.cubicTo(130, 85, 175, 74, 260, 78)
        line.cubicTo(345, 82, 405, 52, 490, 59)
        line.cubicTo(575, 66, 650, 35, 735, 42)
        line.cubicTo(820, 49, 820, 21, 865, 18)
        area = QPainterPath(line)
        area.lineTo(865, 110)
        area.lineTo(35, 110)
        area.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#DFF2E5'))
        p.drawPath(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor('#27945E'), 3))
        p.drawPath(line)
        p.setBrush(QColor('#FFFFFF'))
        p.setPen(QPen(QColor('#27945E'), 2))
        for x, y in ((35, 92), (260, 78), (490, 59), (735, 42), (865, 18)):
            p.drawEllipse(QPointF(x, y), 4, 4)
        p.setPen(QColor('#819087'))
        p.setFont(self._font(8, False))
        for x, label_text, align in (
            (35, '经历积累', Qt.AlignmentFlag.AlignLeft),
            (260, '模式识别', Qt.AlignmentFlag.AlignHCenter),
            (490, '能力假设', Qt.AlignmentFlag.AlignHCenter),
            (735, '行动验证', Qt.AlignmentFlag.AlignHCenter),
            (865, '认知更新', Qt.AlignmentFlag.AlignRight),
        ):
            p.drawText(QRectF(x-45, 111, 90, 14), align, label_text)
        p.end()


class NodeInspector210(QFrame):
    """HTML-like node inspector; illustrative nodes never become verified facts."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('gm210Inspector')
        self._record = None
        self._selected = ('个人认知核心', '核心')
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        self.kicker = _label('NODE INSPECTOR', 'gm210InspectorKicker', False)
        root.addWidget(self.kicker)
        self.node_title = _label('个人认知核心', 'gm210InspectorTitle')
        root.addWidget(self.node_title)
        self.description = _label('选择网络中的节点，查看其来源、关联经历、支持证据与反例。', 'gm210InspectorBody')
        root.addWidget(self.description)
        divider = QFrame(); divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet('color:#E7EFE9; background:#E7EFE9; max-height:1px;')
        root.addWidget(divider)
        root.addWidget(_label('证据与来源', 'gm210InspectorSection'))
        self.evidence_title = _label('真实经历来源', 'gm210TimelineTitle')
        self.evidence_body = _label('接入数据后显示来源文件和原始事件；当前示意节点尚未绑定具体证据。', 'gm210TimelineBody')
        self.project_title = _label('关联项目', 'gm210TimelineTitle')
        self.project_body = _label('引用实践项目的权威记录，不复制项目数据。当前没有已验证的节点关联。', 'gm210TimelineBody')
        self._evidence_row = self._timeline_row(self.evidence_title, self.evidence_body, True)
        self._project_row = self._timeline_row(self.project_title, self.project_body, False)
        root.addWidget(self._evidence_row)
        root.addWidget(self._project_row)
        root.addWidget(_label('关联节点', 'gm210InspectorSection'))
        chips = QHBoxLayout(); chips.setSpacing(6)
        self.chips = []
        for value in ('经历', '模式', '能力'):
            chip = _label(value, 'gm210Chip', False)
            self.chips.append(chip); chips.addWidget(chip)
        chips.addStretch(1); root.addLayout(chips)
        root.addStretch(1)
        self.note = _label('AI 推断与用户确认事实分开；没有证据时不生成能力评分。', 'gm210InspectorNote')
        root.addWidget(self.note)

    @staticmethod
    def _timeline_row(title_label, body_label, connect_next=False):
        row=QWidget();outer=QHBoxLayout(row)
        outer.setContentsMargins(0,0,0,10);outer.setSpacing(12)
        marker=QWidget();marker_col=QVBoxLayout(marker)
        marker_col.setContentsMargins(0,2,0,0);marker_col.setSpacing(0)
        dot=QLabel();dot.setFixedSize(9,9)
        dot.setStyleSheet('background:#36A56D;border:2px solid #FFFFFF;border-radius:5px;')
        marker_col.addWidget(dot,0,Qt.AlignmentFlag.AlignHCenter)
        if connect_next:
            line=QFrame();line.setFixedWidth(2);line.setMinimumHeight(22)
            line.setStyleSheet('background:#DCECE1;border:0;')
            marker_col.addWidget(line,1,Qt.AlignmentFlag.AlignHCenter)
        else:
            marker_col.addStretch(1)
        outer.addWidget(marker,0)
        text_col=QVBoxLayout();text_col.setContentsMargins(0,0,0,0);text_col.setSpacing(4)
        text_col.addWidget(title_label);text_col.addWidget(body_label)
        outer.addLayout(text_col,1)
        return row

    def show_node(self, name: str, group: str):
        self._selected = (name, group)
        self.node_title.setText(name)
        if group == '核心':
            self.description.setText('选择网络中的节点，查看其来源、关联经历、支持证据与反例。')
            self.evidence_body.setText('接入数据后显示来源文件和原始事件。')
            self.project_body.setText('引用实践项目的权威记录，不复制项目数据。')
            chip_values = ('经历', '模式', '能力')
        else:
            self.description.setText(f'{name}属于“{group}”维度。该节点为关系网络示意项，尚未与真实经历或项目建立证据关联。')
            self.evidence_body.setText('当前没有与该节点直接关联且经过核验的来源；不能从相似标题推断关系。')
            self.project_body.setText('需要明确的项目 ID、原始事件和证据引用后，才能建立项目关联。')
            chip_values = (group, '待关联', '需验证')
        for chip, value in zip(self.chips, chip_values):
            chip.setText(value)

    def show_record(self, record):
        # NativePage's trust-aware filter calls this method. Keep the record
        # available for future explicit linkage without asserting a relation.
        self._record = record


class SourceTimeline210(QScrollArea):
    record_clicked=Signal(int)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName('gm210SourceTimeline')
        self.setWidgetResizable(True);self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host=QWidget();self.list_layout=QVBoxLayout(host)
        self.list_layout.setContentsMargins(16,8,14,8);self.list_layout.setSpacing(12)
        self.setWidget(host)

    def set_records(self,rows):
        while self.list_layout.count():
            item=self.list_layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        if not rows:
            self.list_layout.addWidget(_label('暂无带来源的项目事件。以下是项目阶段类型，不代表实际发生的事件。','gm210Warning'))
            names=['问题提出','方案评审','工程实施','独立验证','成果交付']
            for name in names:
                p,v=_panel('○ '+name,'阶段模板 · NOT_VERIFIED · 尚无实际事件时间')
                self.list_layout.addWidget(p)
        else:
            for i,row in enumerate(rows[:120]):
                when=date_title(row)
                trust=row.get('_origin') or '历史候选 / 待核验'
                btn=QPushButton(f'{when}    ·    {record_title(row)[:65]}\n{trust}  ·  {fmt(row.get("status","NOT_VERIFIED"))}')
                btn.setObjectName('gm210Event');btn.setMinimumHeight(74)
                btn.setToolTip('来源：'+fmt(row.get('source_ref') or row.get('source_id') or '未连接'))
                btn.clicked.connect(lambda checked=False,idx=i:self.record_clicked.emit(idx))
                self.list_layout.addWidget(btn)
        self.list_layout.addStretch(1)


class EditorialPage210(FidelityPage28):
    expected_route=''
    def _build_base(self):
        super()._build_base()
        if self.page_id=='growth.growth_map':
            for child in self.findChildren(QLabel,'gm20_kicker'):
                child.setText('GROWTHMENTOR / PERSONAL WORKSPACE')
            for child in self.findChildren(QLabel,'gm20_pageTitle'):
                child.setObjectName('gm210GrowthPageTitle')
            for child in self.findChildren(QLabel,'gm20_subTitle'):
                child.setObjectName('gm210GrowthPageSubtitle')
            # The approved HTML page has no generic data-status banner or
            # separate refresh action in its title row. Its page controls live
            # in the category/layout toolbar below.
            self.data_status.hide()
            self.refresh_btn.hide()
            # The approved HTML places time/layout/reset actions on the title row,
            # while the five view pills occupy a separate row beneath it.
            head_layout=self.layout().itemAt(0).layout()
            if head_layout is None:
                raise RuntimeError('GM2104_PAGE_HEAD_LAYOUT_MISSING')
            head_layout.removeWidget(self.refresh_btn)
            self.growth_actions_widget=QWidget()
            self.growth_actions_widget.setObjectName('gm210GrowthPageActions')
            self.growth_actions_layout=QHBoxLayout(self.growth_actions_widget)
            self.growth_actions_layout.setContentsMargins(0,0,0,0)
            self.growth_actions_layout.setSpacing(7)
            head_layout.addWidget(self.growth_actions_widget,0,Qt.AlignmentFlag.AlignTop)

            # Only this page body becomes scrollable: fixed HTML-equivalent
            # visual heights are preserved without touching the shared shell.
            root_layout=self.layout()
            body_item=root_layout.takeAt(2)
            body_widget=body_item.widget() if body_item else None
            if body_widget is None:
                raise RuntimeError('GM2104_PAGE_BODY_MISSING')
            self.growth_body_scroll=QScrollArea(self)
            self.growth_body_scroll.setObjectName('gm210GrowthBodyScroll')
            self.growth_body_scroll.setWidgetResizable(True)
            self.growth_body_scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.growth_body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.growth_body_scroll.setWidget(body_widget)
            root_layout.addWidget(self.growth_body_scroll,1)
        self.setStyleSheet(self.styleSheet()+'\n'+EDITORIAL_QSS_210)

    def _rebuild_body(self):
        self._clear()
        self.setProperty('gm210Design',self.page_id)
        self.setProperty('gm28Layout',self.blueprint['layout'])
        if self.page_id=='growth.growth_map':
            # Keep load failures visible even though the normal status banner
            # is removed to match the approved page composition.
            self.data_status.setVisible(self.property('gm20LoadStatus') == 'ERROR')
            self._growth()
            # Keep the shared read-only filtering contract available to the
            # page/tests, but do not display the generic search row: the HTML
            # reference has a category toolbar above the diagram instead.
            self.filter_edit=QLineEdit();self.filter_edit.hide()
            self.origin_combo=QComboBox();self.origin_combo.addItem('全部记录','all');self.origin_combo.hide()
            self._filter()
            self.inspector.show_node('个人认知核心','核心')
            return
        elif self.page_id=='projects.project_timeline':self._timeline()
        elif self.page_id=='autonomous.ai_employees':self._employees()
        elif self.page_id=='knowledge_data.library':self._library()
        else:raise RuntimeError('GM210_WRONG_ROUTE: '+self.page_id)
        self._tools('搜索本页真实记录、来源与状态')
        self._filter()

    def _note(self, text):
        self.context_note.setText(text+'｜图中阶段属于设计定义，不代表真实执行或验证成功。')

    def _growth(self):
        # Match HTML hierarchy: page actions in the title row, view filters below.
        toolbar=QWidget();toolbar.setObjectName('gm210GrowthToolbar')
        th=QHBoxLayout(toolbar);th.setContentsMargins(0,0,0,0);th.setSpacing(7)
        views=(('✣ 认知网络','all'),('经历关系','experience'),('能力演化','ability'),('兴趣版图','interest'),('目标与实验','goal'))
        self._growth_view_buttons={}
        for title,key in views:
            btn=QPushButton(title);btn.setObjectName('gm210ViewPill');btn.setCheckable(True)
            btn.setChecked(key=='all');btn.clicked.connect(lambda checked=False,v=key:self._set_growth_view(v))
            th.addWidget(btn);self._growth_view_buttons[key]=btn
        th.addStretch(1)
        self._body_layout.addWidget(toolbar)

        self.growth_time=QComboBox();self.growth_time.setObjectName('gm210Select')
        self.growth_time.addItem('全部时间');self.growth_time.setEnabled(False)
        self.growth_time.setToolTip('当前没有可用于该页面的完整已验证时间序列，时间筛选暂不启用。')
        self.growth_layout=QComboBox();self.growth_layout.setObjectName('gm210Select')
        self.growth_layout.addItem('聚类布局','cluster');self.growth_layout.addItem('径向布局','radial')
        self.growth_layout.currentIndexChanged.connect(self._set_growth_layout)
        reset=QPushButton('重置视图');reset.setObjectName('gm210Reset')
        reset.clicked.connect(self._reset_growth_view)
        self.growth_actions_layout.addWidget(self.growth_time)
        self.growth_actions_layout.addWidget(self.growth_layout)
        self.growth_actions_layout.addWidget(reset)

        # HTML: network SVG 445px high; trajectory SVG 112px high.
        left=QWidget();left_col=QVBoxLayout(left);left_col.setContentsMargins(0,0,0,0);left_col.setSpacing(12)
        network_card,network_body=_surface210('个人认知关系网络')
        legend=QHBoxLayout();legend.setContentsMargins(0,0,0,0);legend.setSpacing(10)
        for title,color in (('经历','#4D9BB6'),('模式','#53B77A'),('能力','#8A75C9'),('兴趣','#D99A3E'),('价值','#D97791'),('目标','#55A7A0')):
            item=QHBoxLayout();item.setSpacing(5)
            dot=QLabel();dot.setObjectName('gm210LegendDot');dot.setStyleSheet(f'background:{color};')
            item.addWidget(dot);txt=_label(title,'gm210Legend',False);item.addWidget(txt);legend.addLayout(item)
        legend.addStretch(1);network_body.addLayout(legend)
        self.cognition_graph=CognitionNetwork210();self.cognition_graph.node_chosen.connect(self._growth_node_selected)
        network_body.addWidget(self.cognition_graph,0)
        caption=_label('节点与连线为示意数据。点击节点查看右侧详情；正式关系需具备来源、语义和证据引用。','gm210GrowthCaption')
        network_body.addWidget(caption)
        left_col.addWidget(network_card)

        trajectory_card,trajectory_body=_surface210('个人成长演化轨迹')
        self.growth_trajectory=GrowthTrajectory210();trajectory_body.addWidget(self.growth_trajectory,0)
        left_col.addWidget(trajectory_card)
        left_col.addStretch(1)

        # The HTML inspector spans both left-column surfaces.
        detail_card,detail_body=_surface210('节点详情')
        self.inspector=NodeInspector210();detail_body.addWidget(self.inspector,1)
        detail_card.setMinimumWidth(270);detail_card.setMaximumWidth(340)

        split=QSplitter(Qt.Orientation.Horizontal);split.setObjectName('gm210GrowthMainSplit')
        split.setChildrenCollapsible(False);split.addWidget(left);split.addWidget(detail_card)
        split.setStretchFactor(0,1);split.setStretchFactor(1,0);split.setSizes([1120,310])
        self._body_layout.addWidget(split,1)

    def _set_growth_view(self, view):
        if not hasattr(self,'cognition_graph'):return
        self.cognition_graph.set_view(view)
        for key,button in self._growth_view_buttons.items():button.setChecked(key==view)

    def _set_growth_layout(self, index):
        if hasattr(self,'cognition_graph'):
            self.cognition_graph.set_layout_mode(self.growth_layout.itemData(index) or self.growth_layout.currentData() or 'cluster')

    def _reset_growth_view(self):
        if not hasattr(self,'cognition_graph'):return
        self.cognition_graph.reset_view()
        self.growth_layout.blockSignals(True);self.growth_layout.setCurrentIndex(0);self.growth_layout.blockSignals(False)
        self._set_growth_view('all')

    def _growth_node_selected(self, name, group):
        if hasattr(self,'inspector') and self.inspector:
            self.inspector.show_node(name,group)

    def _timeline(self):
        head,h=_panel('项目事件流','仅将来自项目的真实或历史候选记录绘制为事件；没有事实日期时不生成虚构时间点')
        self.event_timeline=SourceTimeline210();self.event_timeline.record_clicked.connect(self._selected)
        h.addWidget(self.event_timeline,1)
        side=QWidget();s=QVBoxLayout(side);s.setContentsMargins(0,0,0,0);s.setSpacing(10)
        p,v=_panel('事件详情');v.addWidget(self._inspector('选中项目事件'));s.addWidget(p,3)
        p,v=_panel('来源约束');v.addWidget(_label('所有事件需带 project_id / 真实时间 / 原始证据。缺失时只展示状态，不将规划任务写作已发生事件。','gm210Warning'));s.addWidget(p,1)
        self._body_layout.addWidget(_split(head,side,(820,320)),1)

    def _employees(self):
        wheel,wl=_panel('实践到认知的完整飞轮','项目、任务、员工、Skill 与结果之间的关系属于方案结构；执行事实需查询运行记录')
        fly=ConceptDiagram210('flywheel');fly.node_chosen.connect(self._note);wl.addWidget(fly,1)
        self._body_layout.addWidget(wheel,2)
        body=QSplitter(Qt.Orientation.Horizontal);body.setChildrenCollapsible(False)
        task,tl=_panel('实践项目 / 工作任务')
        tl.addWidget(self._list('真实任务 / 关联来源'),1);body.addWidget(task)
        org,ol=_panel('当前任务的 AI 员工协作树','一个总控角色 → 六个同级候选员工 → 经授权的 Skill / 工具')
        tree=ConceptDiagram210('org');tree.node_chosen.connect(self._note);ol.addWidget(tree,1);body.addWidget(org)
        side,sl=_panel('任务 → 证据 → 认知')
        self.context_note=_label('方案角色不是已安装员工。选择组织树节点查看角色约束。','gm210Warning')
        sl.addWidget(self.context_note)
        sl.addWidget(self._inspector('真实员工 / 来源记录'),1);body.addWidget(side)
        body.setSizes([235,710,255]);self._body_layout.addWidget(body,3)

    def _library(self):
        main=QSplitter(Qt.Orientation.Horizontal);main.setChildrenCollapsible(False)
        left,lv=_panel('馆藏目录','仅展示页面数据契约中的来源分类')
        self.library_tree=QTreeWidget();self.library_tree.setObjectName('gm28Tree')
        self.library_tree.setHeaderHidden(True)
        for name,section in (self.page_data.get('sections') or {}).items():
            if not isinstance(section,dict):continue
            self.library_tree.addTopLevelItem(QTreeWidgetItem([f'{name} · {len(section.get("rows") or [])} 条来源快照']))
        if not self.library_tree.topLevelItemCount():
            self.library_tree.addTopLevelItem(QTreeWidgetItem(['未连接 · 来源目录为空']))
        lv.addWidget(self.library_tree,1);main.addWidget(left)
        center,cl=_panel('文献目录 / 真实来源','可检索当前已连接数据与历史候选；未接入原文时不显示虚构引用')
        cl.addWidget(self._list('选择一条来源记录'),1);main.addWidget(center)
        reader,rl=_panel('阅读与原文定位','仅渲染记录中的真实摘录或内容字段，不以设计示意补全文本')
        self.reading=QTextEdit();self.reading.setReadOnly(True);self.reading.setObjectName('gm210Reader')
        rl.addWidget(self.reading,3)
        rl.addWidget(self._inspector('来源 ID / 版本 / 可信度'),2)
        main.addWidget(reader);main.setSizes([230,560,360]);
        self._body_layout.addWidget(main,1)
        self.records_list.changed.connect(self._read_record)

    def _read_record(self,i):
        if not hasattr(self,'reading'):return
        row=self.filtered[i] if isinstance(i,int) and 0<=i<len(self.filtered) else None
        if row is None:
            self.reading.setPlainText('请选择实际文献 / 来源记录。尚无原文时保持空白，不生成摘录。')
            return
        body=next((str(row[k]) for k in ('excerpt','quote','content','summary','description')
                   if isinstance(row.get(k),str) and row[k].strip()),'暂无可读取的原文摘录')
        body=body[:10000]
        origin=fmt(row.get('source_ref') or row.get('source_id') or '无原文定位')
        status=fmt(row.get('status','NOT_VERIFIED'))
        self.reading.setPlainText(f'{record_title(row)}\n\n来源：{origin}\n状态：{status}\n\n{body}')

    def event_timeline_records(self):
        return [r for r in self.filtered if r.get("_entity_type")=="event" and r.get("project_id") and (r.get("occurred_at") or r.get("start_date") or r.get("date"))]

    def _filter(self,*args):
        super()._filter(*args)
        if self.page_id=='projects.project_timeline' and hasattr(self,'event_timeline'):
            self.event_timeline.set_records(self.event_timeline_records())
        if self.page_id=='knowledge_data.library' and hasattr(self,'reading'):
            self._read_record(0 if self.filtered else -1)


PAGE_CLASSES_210={
    pid:type('Editorial_'+pid.replace('.','_'),(EditorialPage210,),{'expected_route':pid})
    for pid in FOCUS_ROUTES_210
}
__all__=['PAGE_CLASSES_210','FOCUS_ROUTES_210','ConceptDiagram210','EDITORIAL_QSS_210']
