# -*- coding: utf-8 -*-
"""V2.9: page-specific native Qt compositions grounded in 60-page visual audit.

The visual reference is a design contract, NEVER a source of verified facts.
This module performs no filesystem scan, database write, remote call or task execution.
"""
from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QBrush
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QSplitter, QTreeWidget, QTreeWidgetItem, QTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSizePolicy,
)

from app.desktop.gm61_native20_pages import fmt, record_title
from app.desktop.gm61_native28_fidelity import FidelityPage28, _panel

PRIORITY_ROUTES_29 = (
    'skills.skill_registry', 'growth.code', 'settings.privacy',
    'settings.storage_backup', 'rsi.candidate_lab',
    'projects.project_risks', 'projects.project_deliverables',
    'growth.strengths',
)

PRIORITY_QSS_29 = r'''
QFrame#gm29Panel { background:#FFFFFF; border:1px solid #DEEAE2; border-radius:11px; }
QFrame#gm29Soft { background:#F4FAF6; border:1px solid #E0EEE4; border-radius:9px; }
QLabel#gm29Heading { color:#1B593A; font-size:13px; font-weight:750; }
QLabel#gm29Muted { color:#779282; font-size:10px; }
QLabel#gm29Strong { color:#176943; font-size:15px; font-weight:750; }
QLabel#gm29Section { color:#376449; font-size:11px; font-weight:700; }
QLabel#gm29Notice { background:#F1F8F3; border-left:2px solid #89C7A0; color:#52745F; padding:9px; font-size:10px; }
QTextEdit#gm29DarkManifest { background:#173D2C; border:1px solid #205A3B; border-radius:9px; color:#E3F6E6; font-family:Consolas,monospace; font-size:11px; padding:10px; }
QTableWidget#gm29DataTable { background:#FFFFFF; border:1px solid #E3ECE5; alternate-background-color:#F8FBF8; gridline-color:#E9F0EA; }
QPushButton#gm29File { text-align:left; background:#FAFCFA; border:1px solid #DFEBE2; border-radius:7px; color:#315A42; padding:10px; }
QPushButton#gm29File:hover { background:#EAF6ED; }
'''


def _text(value: str, role: str = 'gm29Muted', wrap: bool = True) -> QLabel:
    widget = QLabel(value)
    widget.setObjectName(role)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def _frame(title: str, note: str = '', min_height: int = 0):
    panel = QFrame()
    panel.setObjectName('gm29Panel')
    lay = QVBoxLayout(panel)
    lay.setContentsMargins(15, 13, 15, 13)
    lay.setSpacing(10)
    lay.addWidget(_text(title, 'gm29Heading'))
    if note:
        lay.addWidget(_text(note))
    if min_height:
        panel.setMinimumHeight(min_height)
    return panel, lay


def _muted_list(layout: QVBoxLayout, lines: list[str], *, role='gm29Muted'):
    for value in lines:
        layout.addWidget(_text(value, role))


def _no_authority(page: FidelityPage28, kind: str) -> str:
    count = sum(1 for row in page.rows if row.get('_origin') == '本机权威记录')
    return f'{kind} · 已连接权威记录 {count} 条；未连接或缺失的结果不推断为零，也不显示虚构成功状态。'


class Diagram29(QWidget):
    """Paints conceptual geometry only; has no fabricated verified graph edges."""
    selected = Signal(str)

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setMinimumHeight(350)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setObjectName('gm29Diagram_' + kind)
        self._hitboxes: list[tuple[QRectF,str]] = []

    @staticmethod
    def _font(px: int, bold=False):
        font = QFont('Microsoft YaHei UI')
        font.setPixelSize(px)
        font.setBold(bold)
        return font

    def _text(self, painter, rect, title, size=15, color='#2C6848', bold=False):
        painter.setFont(self._font(size,bold))
        painter.setPen(QColor(color))
        painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,str(title))

    def _rect(self,painter,rect,fill,border='#E0EBE2',rad=10):
        painter.setPen(QPen(QColor(border),1.5))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(rect,rad,rad)

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        painter.fillRect(self.rect(),QColor('#FFFFFF'))
        # Fixed logical artboard; scales proportionally without moving the shell.
        scale=min(max(1,self.width()-22)/960,max(1,self.height()-22)/600)
        painter.translate((self.width()-960*scale)/2,(self.height()-600*scale)/2)
        painter.scale(scale,scale)
        self._hitboxes.clear()
        if self.kind=='code':self._code(painter)
        elif self.kind=='risk':self._risk(painter)
        elif self.kind=='strength':self._strength(painter)
        else:self._storage(painter)
        painter.end()

    def _code(self,p):
        rings=[
            (310,220,195,'#4EBD88','#C7F0DD','C','认知','知识 · 经验 · 判断'),
            (570,220,195,'#EAB142','#F8E5AF','O','目标','愿景 · 关键成果'),
            (310,420,195,'#E894A9','#F7D1DB','E','能量','精力 · 心力 · 状态'),
            (570,420,195,'#77B4E8','#D5E9FA','D','时间','规划 · 记录 · 行动'),
        ]
        for x,y,r,border,fill,letter,name,note in rings:
            c=QColor(fill);c.setAlpha(128)
            p.setBrush(c);p.setPen(QPen(QColor(border),2.2))
            p.drawEllipse(QRectF(x-r,y-r,2*r,2*r))
            self._text(p,QRectF(x-140,y-92,280,55),letter,31,'#287B53' if letter=='C' else '#8E7D63',True)
            self._text(p,QRectF(x-140,y-44,280,38),name,20,'#315F45',True)
            self._text(p,QRectF(x-165,y-5,330,34),note,12,'#6D8D77')
            self._hitboxes.append((QRectF(x-r,y-r,2*r,2*r),name))
        p.setPen(QPen(QColor('#FFFFFF'),5));p.setBrush(QColor('#07854C'))
        p.drawEllipse(QRectF(370,245,140,140))
        self._text(p,QRectF(384,285,112,40),'CODE',28,'#FFFFFF',True)
        self._text(p,QRectF(384,326,112,25),'人生管理',14,'#FFFFFF')
        self._text(p,QRectF(50,555,850,27),'概念关系图 · 不是个人已完成目标、能量测量或绩效结果',12,'#7E9A84')

    def _risk(self,p):
        colors=['#EAF4E7','#D8EBBF','#F6E8A4','#F4BC86','#EE927B']
        self._text(p,QRectF(175,10,720,35),'发生概率 →',16,'#42654C',True)
        p.setFont(self._font(12))
        for c in range(5):
            self._text(p,QRectF(170+c*147,46,142,28),['极低','低','中','高','极高'][c],12,'#71917A')
        for r in range(5):
            self._text(p,QRectF(16,90+r*86,130,70),['影响极高','影响高','影响中','影响低','影响极低'][r],13,'#57745E')
            for c in range(5):
                risk=max(0,min(4,(4-r+c+1)//2))
                rect=QRectF(170+c*147,92+r*86,137,78)
                self._rect(p,rect,colors[risk],colors[risk],7)
                self._hitboxes.append((rect,f'影响等级 {5-r} / 发生概率 {c+1}'))
        for c,txt in enumerate(['低风险','关注','较高风险','高风险']):
            self._rect(p,QRectF(235+c*150,550,22,15),colors[min(4,c+1)],colors[min(4,c+1)],3)
            self._text(p,QRectF(262+c*150,543,96,30),txt,12,'#56785D')

    def _strength(self,p):
        from math import cos,sin,pi
        names=['解决问题','发现规律','学习探索','沟通协同','持续改进','系统思考','创新设计','总结复盘']
        cx,cy=480,290
        self._rect(p,QRectF(345,225,270,130),'#188554','#188554',65)
        self._text(p,QRectF(355,255,250,55),'优势证据',29,'#FFFFFF',True)
        self._text(p,QRectF(360,312,240,28),'需用真实经历验证',14,'#E6FFF0')
        for i,name in enumerate(names):
            t=2*pi*i/len(names)-pi/2
            x=cx+345*cos(t);y=cy+210*sin(t)
            rect=QRectF(x-69,y-35,138,70)
            colors=['#E9F6F1','#E7F5FC','#F9EFD9','#EDF4E5']
            self._rect(p,rect,colors[i%4],'#D2E8D8',35)
            self._text(p,rect,name,15,'#326849',True)
            self._hitboxes.append((rect,name))
        self._text(p,QRectF(80,555,800,28),'圆周节点是待验证维度，不代表已有优势测评结果',12,'#7D9484')

    def _storage(self,p):
        items=[
            ('来源文件',QRectF(40,85,375,225),'#DDF1E4'),
            ('本地索引',QRectF(425,85,505,135),'#E5F2EA'),
            ('项目文件',QRectF(425,230,245,260),'#E6EDF7'),
            ('版本与回滚',QRectF(680,230,250,260),'#F9F0DE'),
            ('缓存及临时数据',QRectF(40,320,375,170),'#F1F5EF'),
        ]
        self._text(p,QRectF(50,10,850,45),'存储空间分区示意',18,'#235C3D',True)
        for title,rect,fill in items:
            self._rect(p,rect,fill,'#D7E8DD',10)
            self._text(p,QRectF(rect.x()+14,rect.y()+12,rect.width()-28,40),title,17,'#3D6850',True)
            self._text(p,QRectF(rect.x()+14,rect.y()+52,rect.width()-28,34),'容量尚未扫描',12,'#849C8B')
            self._hitboxes.append((rect,title))
        self._text(p,QRectF(60,540,820,28),'面积为展示布局，不表示磁盘实际占用比例',12,'#7C9482')

    def mousePressEvent(self,event):
        scale=min(max(1,self.width()-22)/960,max(1,self.height()-22)/600)
        x=(event.position().x()-(self.width()-960*scale)/2)/scale
        y=(event.position().y()-(self.height()-600*scale)/2)/scale
        for rect,name in reversed(self._hitboxes):
            if rect.contains(x,y):
                self.selected.emit(name)
                return
        super().mousePressEvent(event)


class AssetPreview29(QWidget):
    """Illustrative thumbnails, never rendered from nonexistent deliverable files."""
    def __init__(self, mode: str, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.setObjectName('gm29Preview_'+mode)
        self.setMinimumHeight(85)

    def paintEvent(self, event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        w=max(1,self.width());h=max(1,self.height())
        p.fillRect(self.rect(),QColor('#EAF5EF'))
        pen=QPen(QColor('#5FB68A'),2.5);p.setPen(pen)
        if self.mode=='relation':
            pts=[(w*.23,h*.25),(w*.58,h*.25),(w*.78,h*.68),(w*.32,h*.73)]
            for a,b in ((0,1),(1,2),(2,3),(3,0)):
                p.drawLine(int(pts[a][0]),int(pts[a][1]),int(pts[b][0]),int(pts[b][1]))
            p.setBrush(QColor('#83D3AA'))
            for x,y in pts:p.drawEllipse(QRectF(x-5,y-5,10,10))
        elif self.mode=='trend':
            pts=[(int(w*x),int(h*y)) for x,y in ((.1,.77),(.27,.67),(.43,.65),(.59,.42),(.75,.46),(.9,.19))]
            for a,b in zip(pts,pts[1:]):p.drawLine(*a,*b)
        elif self.mode=='video':
            from PySide6.QtGui import QPolygonF
            from PySide6.QtCore import QPointF
            p.setBrush(QColor('#61B58B'))
            p.drawEllipse(QRectF(w/2-30,h/2-30,60,60))
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#FFFFFF'))
            p.drawPolygon(QPolygonF([QPointF(w/2-7,h/2-13),QPointF(w/2-7,h/2+13),QPointF(w/2+15,h/2)]))
        else:
            p.setBrush(QColor('#FFFFFF'));p.drawRoundedRect(QRectF(w*.3,h*.12,w*.4,h*.78),3,3)
            p.setPen(QPen(QColor('#93C7A8'),2))
            for j in range(4):p.drawLine(int(w*.36),int(h*(.28+.12*j)),int(w*.63),int(h*(.28+.12*j)))
        p.end()


class PriorityPage29(FidelityPage28):
    """Selected routes override the V2.8 universal body with page-specific Qt UI."""
    expected_route: str = ''

    def _build_base(self):
        super()._build_base()
        self.setStyleSheet(self.styleSheet() + '\n' + PRIORITY_QSS_29)

    def _rebuild_body(self):
        self._clear()
        self.setProperty('gm28Layout',self.blueprint['layout'])
        self.setProperty('gm29Design',self.page_id)
        self.table_widget = None
        layout = {
            'growth.code':self._code,
            'growth.strengths':self._strength,
            'skills.skill_registry':self._registry,
            'settings.privacy':self._privacy,
            'settings.storage_backup':self._storage,
            'projects.project_risks':self._risk,
            'projects.project_deliverables':self._deliverables,
            'rsi.candidate_lab':self._candidate,
        }[self.page_id]
        layout()
        self._tools('搜索真实记录、来源 ID 或候选状态')
        self._filter()

    def _selected_note(self,note: str):
        if hasattr(self,'semantic_note'):
            self.semantic_note.setText(f'{note}｜这是结构说明，不是已验证的个人事实或系统授权。')

    def _inspector_panel(self,title='来源与证据'):
        return self._inspector(title)

    def _source_list(self,title='已有来源'):
        return self._list(title)

    def _code(self):
        main,mainlay=_frame('CODE 四域交叉模型','C 认知 · O 目标 · D 时间 · E 能量 · 点击交叉图查看概念说明')
        graph=Diagram29('code');graph.selected.connect(self._selected_note)
        mainlay.addWidget(graph,1)
        right=QWidget();rv=QVBoxLayout(right);rv.setContentsMargins(0,0,0,0);rv.setSpacing(9)
        st,sv=_frame('协同状态','四个领域均需有来源、目标和复盘，才能判断真实状态')
        for key in ['C 认知','O 目标','D 时间','E 能量']:
            sv.addWidget(_text(f'{key}    ━━━━━━━━━━━  待建立', 'gm29Section'))
        rv.addWidget(st)
        rel,relv=_frame('四域相互影响')
        _muted_list(relv,['C → O：从认知和判断形成目标','O → D：将目标分解为行动安排','D → E：时间投入与能量状态关联','E → C：复盘能量表现与认知反馈'])
        rv.addWidget(rel)
        insp,il=_frame('领域检查器')
        self.semantic_note=_text('点击左侧 C / O / D / E 区域', 'gm29Muted')
        il.addWidget(self.semantic_note)
        il.addWidget(self._inspector_panel('来源记录 / 可信状态'),1)
        rv.addWidget(insp,1)
        self._split(main,right,(760,340))

    def _strength(self):
        main,ml=_frame('优势探索 · 行为证据网络','与工作情境和反例对应，不显示虚构测评得分')
        diagram=Diagram29('strength');diagram.selected.connect(self._selected_note);ml.addWidget(diagram,1)
        right=QWidget();rv=QVBoxLayout(right);rv.setContentsMargins(0,0,0,0);rv.setSpacing(9)
        cases,cv=_frame('已有经历与验证来源');cv.addWidget(self._source_list('历史记录 / 本机权威记录'),1);rv.addWidget(cases,2)
        results,rr=_frame('优势匹配检查器')
        self.semantic_note=_text('选择优势维度后核对真实行为证据；不得把示意圆周解释为测评结果。')
        rr.addWidget(self.semantic_note)
        rr.addWidget(self._inspector_panel('来源 · 反例 · 适用范围'),1)
        rv.addWidget(results,3)
        self._split(main,right,(780,310))

    def _registry(self):
        main=QSplitter(Qt.Orientation.Horizontal)
        main.setChildrenCollapsible(False)
        side,sidel=_frame('能力目录 / 分类检索')
        self.records_list=self._source_list('可读取的 Skill 记录')
        sidel.addWidget(self.records_list,1)
        main.addWidget(side)
        middle,mid=_frame('Skill Manifest / 执行契约','权威 Skill 未连接时仅显示格式提示，不生成假的 skill_id')
        self.manifest=QTextEdit();self.manifest.setReadOnly(True);self.manifest.setObjectName('gm29DarkManifest')
        self.manifest.setMinimumHeight(290)
        mid.addWidget(self.manifest,4)
        _muted_list(mid,['执行步骤：01 发现 → 02 复用假设 → 03 验证 → 04 检查验收','执行结果仅来自真实 Skill run_id；不能凭 Manifest 宣称执行成功。'])
        main.addWidget(middle)
        right,ri=_frame('挂载与项目适配')
        ri.addWidget(_text('所选 Skill 的依赖、适用范围、项目、员工及授权信息'))
        ri.addWidget(self._inspector_panel('详情与来源'),1)
        main.addWidget(right)
        main.setSizes([250,650,290])
        self._body_layout.addWidget(main,1)
        self.records_list.changed.connect(self._update_manifest)

    def _update_manifest(self, index: int):
        row=self.filtered[index] if isinstance(index,int) and 0<=index<len(self.filtered) else None
        if row is None:
            text='''# Skill Manifest / Schema Preview\n# 未选中实际记录 / 权威 Registry 可能尚未连接\nskill_id: <未连接>\nstatus: NOT_VERIFIED\nexecution: NOT_RUN\n# 禁止从页面示意推断可运行或已授权'''
        else:
            fields={key:value for key,value in row.items() if not key.startswith('_')}
            text=json.dumps(fields,ensure_ascii=False,indent=2,default=str)
        self.manifest.setPlainText(text)

    def _filter(self,*args):
        super()._filter(*args)
        if self.page_id=='skills.skill_registry' and hasattr(self,'manifest'):
            self._update_manifest(0 if self.filtered else -1)

    def _privacy(self):
        matrix,mv=_frame('数据类别 × 执行主体权限矩阵','矩阵颜色仅表示预设访问原则，不代表真实授权状态')
        colnames=['数据 / 主体','用户','个人系统','Skill','Agent','云端']
        data=['原始个人记录','项目资料','知识书籍','Skill 文件','生产写入','云端传输']
        table=QTableWidget(len(data),len(colnames));table.setObjectName('gm29DataTable')
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setHorizontalHeaderLabels(colnames)
        table.setVerticalHeaderLabels(['']*len(data))
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        for j in range(len(colnames)):
            table.horizontalHeader().setSectionResizeMode(j,QHeaderView.ResizeMode.Stretch)
        for i,name in enumerate(data):
            table.setRowHeight(i,66)
            item=QTableWidgetItem(name);table.setItem(i,0,item)
            for j in range(1,len(colnames)):
                policy='需确认' if j<5 else '默认隔离'
                if name=='生产写入':policy='默认阻止'
                cell=QTableWidgetItem(policy)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                shade=QColor('#E3F1E7' if policy=='需确认' else '#F1F5F1')
                cell.setBackground(QBrush(shade))
                table.setItem(i,j,cell)
        mv.addWidget(table,1)
        mv.addWidget(_text('绿色表示界面中的策略类别；授权有效性需查询权限 Repository，不能用配色推断。','gm29Notice'))
        self._body_layout.addWidget(matrix,3)
        lower=QSplitter(Qt.Orientation.Horizontal);lower.setChildrenCollapsible(False)
        left,ll=_frame('数据分级与访问原则')
        for name,context in [('PRIVATE_LOCAL','个人经历和原始记录'),('RESTRICTED','项目文件与敏感附件'),('REDACTED','已脱敏的交流上下文'),('PUBLIC','明确可公开的内容')]:
            ll.addWidget(_text(name+'   ·   '+context,'gm29Section'))
        ll.addStretch(1)
        lower.addWidget(left)
        right,rr=_frame('最小权限原则')
        rr.addWidget(_text(_no_authority(self,'权限策略')))
        rr.addWidget(self._inspector_panel('关联的真实授权记录'),1)
        lower.addWidget(right);lower.setSizes([730,330])
        self._body_layout.addWidget(lower,2)

    def _storage(self):
        upper=QSplitter(Qt.Orientation.Horizontal);upper.setChildrenCollapsible(False)
        main,ml=_frame('本机存储空间可视化','面积是结构示意，未读取磁盘空间使用量')
        diagram=Diagram29('storage');diagram.selected.connect(self._selected_note);ml.addWidget(diagram,1)
        upper.addWidget(main)
        right,rr=_frame('目录及恢复策略')
        self.semantic_note=_text('选择分类查看保留规则。实际容量仍需受控扫描。');rr.addWidget(self.semantic_note)
        rr.addWidget(self._inspector_panel('来源及备份状态'),1)
        upper.addWidget(right);upper.setSizes([800,300])
        self._body_layout.addWidget(upper,3)
        lower,ll=_frame('恢复 / 清理审计','数据安全操作默认禁用；没有验收日志不得标记恢复完成')
        _muted_list(ll,['备份前 → 校验哈希 → 受控恢复 → 读取检验','当前无可核验的备份审计结果时，不展示成功率'])
        self._body_layout.addWidget(lower,1)

    def _risk(self):
        upper=QSplitter(Qt.Orientation.Horizontal);upper.setChildrenCollapsible(False)
        main,ml=_frame('风险影响 × 发生概率','颜色仅作示意；缺少风险等级依据的记录不加入热力图')
        diagram=Diagram29('risk');diagram.selected.connect(self._selected_note);ml.addWidget(diagram,1)
        upper.addWidget(main)
        right,rr=_frame('风险与问题台账')
        self.semantic_note=_text('选择格子查看影响等级定义，而非读取实际概率。');rr.addWidget(self.semantic_note)
        rr.addWidget(self._source_list('真实风险记录 / 历史候选'),2)
        rr.addWidget(self._inspector_panel('来源与处置证据'),3)
        upper.addWidget(right);upper.setSizes([780,350])
        self._body_layout.addWidget(upper,3)
        bottom,bl=_frame('风险闭环与当前阻塞')
        row=QHBoxLayout()
        for title in ['识别风险','分析概率与影响','制定缓解措施','确定责任人','跟踪与复核']:
            segment=QFrame();segment.setObjectName('gm29Soft');lv=QVBoxLayout(segment)
            lv.addWidget(_text(title,'gm29Section'))
            row.addWidget(segment,1)
        bl.addLayout(row)
        bl.addWidget(_text('阶段表示治理方法，不代表所有步骤均已执行。'))
        self._body_layout.addWidget(bottom,1)

    def _deliverables(self):
        top=QHBoxLayout()
        for name in ['交付清单','已有成果','验收证据','待处理']:
            frame,fl=_frame(name)
            fl.addWidget(_text('尚未核验','gm29Strong'))
            top.addWidget(frame,1)
        self._body_layout.addLayout(top)
        tiles,tl=_frame('成果概览与预览')
        previews=QHBoxLayout()
        for j,(title,note) in enumerate([('关系图 / 项目关联','等待实际文件'),('曲线 / 结果','等待实际指标'),('图像 / 演示','等待真实资产'),('文档 / 报告','等待来源验证')]):
            card,cl=_frame(title)
            card.setObjectName('gm29Soft')
            cl.addWidget(AssetPreview29(('relation','trend','video','document')[j]))
            cl.addWidget(_text(note))
            cl.addStretch(1)
            card.setMinimumHeight(148)
            previews.addWidget(card,1)
        tl.addLayout(previews)
        tl.addWidget(_text('预览结构对应 HTML；不存在的成果文件不生成缩略图。','gm29Notice'))
        self._body_layout.addWidget(tiles,2)
        lower=QSplitter(Qt.Orientation.Horizontal);lower.setChildrenCollapsible(False)
        gallery,gl=_frame('真实成果与交付记录')
        gl.addWidget(self._source_list('已有交付候选'),1);lower.addWidget(gallery)
        inspector,il=_frame('交付 / 验收详情');il.addWidget(self._inspector_panel('成果来源与验收状态'),1);lower.addWidget(inspector)
        lower.setSizes([710,380]);self._body_layout.addWidget(lower,2)

    def _candidate(self):
        header=QHBoxLayout()
        for title,ident,note in [
            ('CHAMPION · 基线','BASE','仅可从冻结基线仓库读取真实版本'),
            ('CANDIDATE · 候选','CANDIDATE','未经独立评测不得进入发布')]:
            frame,fl=_frame(title)
            fl.addWidget(_text(ident,'gm29Strong'))
            manifest=QTextEdit();manifest.setObjectName('gm29DarkManifest');manifest.setReadOnly(True)
            manifest.setMinimumHeight(170)
            manifest.setPlainText('''# Version contract / awaiting authority\nstrategy: evidence_first\nversion: NOT_CONNECTED\nevaluation: NOT_RUN\nholdout: NOT_VERIFIED\nrelease: BLOCKED''')
            fl.addWidget(manifest,1)
            fl.addWidget(_text(note,'gm29Notice'))
            header.addWidget(frame,1)
        self._body_layout.addLayout(header,2)
        gate,gl=_frame('差异与安全门','不能从页面示意、训练指标或候选自评直接晋级')
        gates=[('冻结基线','数据集/评测/代码版本一致'),('最低增益','有预先定义的阈值'),('关键子群退化','独立复核'),('Holdout','与生成数据隔离'),('最终决策','PASS / FAIL / INCONCLUSIVE')]
        matrix=QTableWidget(len(gates),3);matrix.setObjectName('gm29DataTable')
        matrix.setHorizontalHeaderLabels(['判定条件','要求','当前状态'])
        matrix.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
        matrix.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        matrix.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents)
        matrix.verticalHeader().setVisible(False)
        matrix.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i,(name,rule) in enumerate(gates):
            for j,cell in enumerate((name,rule,'待核验 / HOLD')):
                matrix.setItem(i,j,QTableWidgetItem(cell))
        gl.addWidget(matrix,1)
        inspector=self._inspector_panel('真实候选 / 来源 / 评测证据')
        gl.addWidget(inspector,1)
        self._body_layout.addWidget(gate,3)


PAGE_CLASSES_29 = {
    'skills.skill_registry':type('SkillsRegistryPage29',(PriorityPage29,),{'expected_route':'skills.skill_registry'}),
    'growth.code':type('GrowthCodePage29',(PriorityPage29,),{'expected_route':'growth.code'}),
    'settings.privacy':type('SettingsPrivacyPage29',(PriorityPage29,),{'expected_route':'settings.privacy'}),
    'settings.storage_backup':type('SettingsStoragePage29',(PriorityPage29,),{'expected_route':'settings.storage_backup'}),
    'rsi.candidate_lab':type('RSICandidatePage29',(PriorityPage29,),{'expected_route':'rsi.candidate_lab'}),
    'projects.project_risks':type('ProjectsRisksPage29',(PriorityPage29,),{'expected_route':'projects.project_risks'}),
    'projects.project_deliverables':type('ProjectsDeliverablesPage29',(PriorityPage29,),{'expected_route':'projects.project_deliverables'}),
    'growth.strengths':type('GrowthStrengthsPage29',(PriorityPage29,),{'expected_route':'growth.strengths'}),
}
assert set(PAGE_CLASSES_29)==set(PRIORITY_ROUTES_29)

__all__=['PAGE_CLASSES_29','PriorityPage29','Diagram29','PRIORITY_ROUTES_29','PRIORITY_QSS_29']
