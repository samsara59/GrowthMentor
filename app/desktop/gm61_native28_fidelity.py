# -*- coding: utf-8 -*-
"""V2.8: 59 native page-specific compositions inside the existing single shell.

No database mutation, invented source relationships, HTML rendering or second window.
The HTML remains the layout reference, not a runtime rendering dependency.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
    QGridLayout, QSplitter, QScrollArea, QSizePolicy, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QTreeWidget,
    QTreeWidgetItem, QStackedWidget,
)

from app.desktop.gm61_native20_pages import (
    NativePage, NativeGraph, RecordInspector, RecordList, record_title,
    date_title, fmt, label, box,
)

CONTRACT_FILE = Path(__file__).with_name('gm61_native28_visual_contract.json')
with CONTRACT_FILE.open('r', encoding='utf-8') as stream:
    _CONTRACT = json.load(stream)
PAGE_BLUEPRINTS = _CONTRACT['page_blueprints']

VISUAL_QSS = r"""
QWidget[gm28Page="true"] { background:#F6F8F5; color:#173D2B; }
QFrame#gm28Card { background:#FFFFFF; border:1px solid #E2EBE4; border-radius:12px; }
QFrame#gm28Hero { background:#FFFFFF; border:1px solid #DDE9E0; border-radius:13px; }
QFrame#gm28Accent { background:#ECF6EF; border:1px solid #D3E8D9; border-radius:10px; }
QFrame#gm28SmallCard { background:#FAFCFA; border:1px solid #E4EEE7; border-radius:9px; }
QLabel#gm28Section { color:#1A5F3D; font-size:13px; font-weight:700; }
QLabel#gm28Sub { color:#6A8774; font-size:10px; }
QLabel#gm28Count { color:#136C48; font-size:17px; font-weight:800; }
QLabel#gm28CardTitle { color:#274B38; font-size:11px; font-weight:700; }
QLabel#gm28CardBody { color:#6E8B79; font-size:10px; }
QLabel#gm28Warning { color:#6C8574; font-size:10px; background:#F2F8F3; padding:6px; border-radius:6px; }
QPushButton#gm28Node { background:#F2F9F4; color:#265F41; text-align:left; border:1px solid #DAEBDE; border-radius:8px; padding:10px; font-size:11px; }
QPushButton#gm28Node:hover { background:#E7F6EC; border-color:#A8D2B6; }
QFrame#gm28Stage { background:#F0F7F2; border:1px solid #DCEBE0; border-radius:8px; }
QFrame#gm28StageAlt { background:#F4F7FA; border:1px solid #E0E8ED; border-radius:8px; }
QFrame#gm28StageWarm { background:#FCF7EE; border:1px solid #F0E5D2; border-radius:8px; }
QTreeWidget#gm28Tree { background:#FFFFFF; border:1px solid #E6EEE8; color:#315A41; alternate-background-color:#F7FAF8; }
QTableWidget#gm28Matrix { background:#FFFFFF; border:1px solid #E4ECE6; color:#2E523E; alternate-background-color:#F6FAF7; gridline-color:#E8EEE8; }
QHeaderView::section { background:#EAF5EC; border:0; padding:7px; color:#2B6546; font-size:10px; font-weight:600; }
"""


def _panel(title: str, child: QWidget | None = None, note: str = '', *, name: str = 'gm28Card') -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName(name)
    col = QVBoxLayout(frame)
    col.setContentsMargins(13, 12, 13, 12)
    col.setSpacing(8)
    hd = QLabel(title)
    hd.setObjectName('gm28Section')
    col.addWidget(hd)
    if note:
        caption = QLabel(note)
        caption.setObjectName('gm28Sub')
        caption.setWordWrap(True)
        col.addWidget(caption)
    if child is not None:
        col.addWidget(child, 1)
    return frame, col


def _short(value: object, limit: int = 70) -> str:
    val = fmt(value)
    return val[:limit] + ('…' if len(val) > limit else '')


class EvidenceNodes28(QScrollArea):
    """Isolated evidence nodes. No edges without confirmed provenance links."""
    record_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self._grid = QGridLayout(host)
        self._grid.setContentsMargins(8, 8, 8, 8)
        self._grid.setSpacing(10)
        self.setWidget(host)
        self.setMinimumHeight(210)
        self._items: list[QPushButton] = []

    def set_records(self, rows: list[dict]):
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        self._items.clear()
        if not rows:
            note = QLabel('尚无可核验的关联节点。缺少数据源不等于数量为零。')
            note.setWordWrap(True)
            note.setObjectName('gm28Warning')
            self._grid.addWidget(note, 0, 0)
            return
        for idx, row in enumerate(rows[:48]):
            button = QPushButton(_short(record_title(row), 42))
            button.setObjectName('gm28Node')
            button.setToolTip('来源：'+fmt(row.get('source_ref','—'))+'\n状态：'+fmt(row.get('status','NOT_VERIFIED')))
            button.clicked.connect(lambda checked=False, i=idx:self.record_clicked.emit(i))
            self._items.append(button)
            self._grid.addWidget(button, idx//3, idx%3)
        self._grid.setRowStretch((min(48,len(rows))+2)//3, 1)


class FidelityPage28(NativePage):
    """Read-only composition based on the specific HTML page's visual contract.

    Unlike the legacy NativePage, there is no universal graph/list/json main
    composition. Each contract layout gets a different arrangement of Qt widgets.
    """
    def __init__(self, root: Path, meta: dict, description: str = '', parent=None):
        page_id = meta['page_id']
        if page_id not in PAGE_BLUEPRINTS:
            raise KeyError('GM28_MISSING_PAGE_BLUEPRINT: '+page_id)
        expected = getattr(self, 'expected_route', None)
        if expected is not None and expected != page_id:
            raise ValueError('GM28_PAGE_CLASS_ROUTE_MISMATCH: '+page_id)
        self.blueprint = PAGE_BLUEPRINTS[page_id]
        super().__init__(root, meta, description, parent)
        self.setProperty('gm28Page', True)
        self.setObjectName('gm28Page_'+page_id.replace('.', '_'))

    def _build_base(self):
        super()._build_base()
        # Keep original refresh/data contract; replace the generic English brand
        # label with the exact page's business domain.
        for child in self.findChildren(QLabel, 'gm20_kicker'):
            child.setText('个人成长助手  /  '+self.meta['workspace'].replace('_',' · ').upper())
        self.setStyleSheet(VISUAL_QSS)

    def _rebuild_body(self):
        self._clear()
        cfg = self.blueprint
        mode = cfg['layout']
        self.setProperty('gm28Layout', mode)
        self.setProperty('gm28SourceVerified', False)
        boundary = QLabel(cfg['boundary'])
        boundary.setObjectName('gm28Warning')
        boundary.setWordWrap(True)
        self._body_layout.addWidget(boundary)
        runner = {
            'relationship':self._relation_view,
            'profile':self._profile_view,
            'timeline':self._timeline_view,
            'evidence':self._evidence_view,
            'strength':self._strength_view,
            'pipeline':self._pipeline_view,
            'quadrants':self._quadrants_view,
            'taxonomy':self._taxonomy_view,
            'errorbook':self._errorbook_view,
            'portfolio':self._portfolio_view,
            'command':self._command_view,
            'gantt':self._gantt_view,
            'matrix':self._matrix_view,
            'gallery':self._gallery_view,
            'reader':self._reader_view,
            'kanban':self._kanban_view,
            'org':self._org_view,
            'console':self._console_view,
            'waterfall':self._waterfall_view,
            'lineage':self._lineage_view,
            'loop':self._loop_view,
            'tracks':self._tracks_view,
            'topology':self._topology_view,
        }.get(mode)
        if runner is None:
            raise ValueError('GM28_UNKNOWN_LAYOUT: '+mode)
        runner()
        self._tools('检索当前页面的已有记录 / 来源 ID / 状态')
        self._filter()

    def _summary(self, preferred: tuple[str, ...] = ()):  # factual counts only
        sections = self.page_data.get('sections') or {}
        buckets = [(k, len(v.get('rows') or [])) for k,v in sections.items()]
        candidates = sum(n for _,n in buckets)
        authority = sum(1 for r in self.rows if r.get('_origin') == '本机权威记录')
        present = [(k,n) for k,n in buckets if n or k in preferred]
        entries = [('历史候选',candidates,'未核验的来源快照'),('本机权威',authority,'仅已连接的记录')]
        if present:
            k,n = present[0]
            entries.append((k,n,'当前数据契约中的原始实体'))
        bar=QFrame(); bar.setObjectName('gm20MetricBar')
        h=QHBoxLayout(bar);h.setContentsMargins(8,7,8,7);h.setSpacing(7)
        for title,value,note in entries:
            tile=QFrame();tile.setObjectName('gm28SmallCard')
            v=QVBoxLayout(tile);v.setContentsMargins(10,7,10,7);v.setSpacing(3)
            cap=QLabel(str(title));cap.setObjectName('gm28Sub');v.addWidget(cap)
            big=QLabel(str(value));big.setObjectName('gm28Count');v.addWidget(big)
            sub=QLabel(str(note));sub.setObjectName('gm28CardBody');sub.setWordWrap(True);v.addWidget(sub)
            h.addWidget(tile,1)
        self._body_layout.addWidget(bar)

    def _inspector(self, title='证据和来源详情'):
        self.inspector=RecordInspector(title)
        self.inspector.setMinimumWidth(230)
        return self.inspector

    def _list(self, title='来源记录'):
        self.records_list=RecordList(title)
        self.records_list.changed.connect(self._selected)
        return self.records_list

    def _graph(self, title: str, kind: str | None = None, note: str = ''):
        kind = kind or self.visualization_type
        self.graph = NativeGraph(kind)
        self.graph.record_clicked.connect(self._selected)
        return _panel(title, self.graph, note, name='gm28Hero')[0]

    def _nodes(self, title: str, note='点击节点查看真实记录；无权威来源的关系不连线'):
        self.graph = EvidenceNodes28()
        self.graph.record_clicked.connect(self._selected)
        return _panel(title, self.graph, note, name='gm28Hero')[0]

    def _side(self, records_title='已有记录', inspector_title='来源与状态'):
        side = QWidget()
        lay = QVBoxLayout(side);lay.setContentsMargins(0,0,0,0);lay.setSpacing(10)
        lay.addWidget(_panel(records_title, self._list(records_title))[0], 2)
        lay.addWidget(_panel(inspector_title, self._inspector(inspector_title))[0], 3)
        return side

    def _split(self, left: QWidget, right: QWidget, ratio=(780,330)):
        split=QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(left);split.addWidget(right)
        split.setStretchFactor(0,3);split.setStretchFactor(1,1)
        split.setSizes(list(ratio))
        self._body_layout.addWidget(split,1)
        return split

    def _flow_strip(self, names: list[str]):
        flow=QFrame();flow.setObjectName('gm28Card')
        v=QVBoxLayout(flow);v.setContentsMargins(12,10,12,10)
        h=QHBoxLayout();h.setSpacing(7)
        for index,name in enumerate(names):
            stage=QFrame();stage.setObjectName(('gm28Stage','gm28StageAlt','gm28StageWarm')[index%3])
            sv=QVBoxLayout(stage);sv.setContentsMargins(10,8,10,8)
            title=QLabel(f'{index+1:02d}  {name}');title.setObjectName('gm28CardTitle');title.setWordWrap(True)
            sv.addWidget(title)
            note=QLabel('步骤定义 / 非执行结果');note.setObjectName('gm28CardBody');note.setWordWrap(True)
            sv.addWidget(note)
            h.addWidget(stage,1)
        v.addLayout(h);self._body_layout.addWidget(flow)

    def _relation_view(self):
        self._summary()
        self._split(self._nodes(self.blueprint['visual_title']),self._side('来源与节点','关系证据'))

    def _profile_view(self):
        self._summary(('person','experience'))
        cards=QWidget();c=QVBoxLayout(cards);c.setContentsMargins(0,0,0,0)
        for title in ('个人事实与时间','学习 / 工作 / 项目经历','长期目标与约束'):
            p,v=_panel(title,note='仅显示可以追溯的现有记录；无来源字段不补齐')
            text=QLabel('点击右侧记录查看来源。');text.setObjectName('gm28CardBody');v.addWidget(text)
            c.addWidget(p,1)
        self._split(cards,self._side('原始档案候选','身份与经历来源'))

    def _timeline_view(self):
        self._summary(('event','reflection'))
        self._split(self._graph(self.blueprint['visual_title'],note='不同时间轨道与事件证据单独标示'),self._side('时间点列表','原始事件详情'),(820,300))

    def _evidence_view(self):
        self._summary(('evidence',))
        self._reader_view(summary=False)

    def _strength_view(self):
        self._summary(('strength',))
        center=QWidget();v=QVBoxLayout(center);v.setContentsMargins(0,0,0,0);v.setSpacing(10)
        v.addWidget(_panel('优势证据分布',self._nodes('优势候选与行为证据'),'不代表优势罗盘官方测评')[0],3)
        strengths=QFrame();strengths.setObjectName('gm28Card');ss=QGridLayout(strengths)
        for i,title in enumerate(('证据完整性','兴趣与持续性','胜任任务','职业情境')):
            p,ly=_panel(title,note='缺少独立评价时为待核验');ss.addWidget(p,i//2,i%2)
        v.addWidget(strengths,2)
        self._split(center,self._side('来源经历','反例与适用边界'))

    def _pipeline_view(self):
        steps={
            'growth.growth_experiment':['提出假设','行动方案','采集反馈','复核结果'],
            'projects.project_charter':['问题界定','范围/利益相关方','里程碑','评审立项'],
            'autonomous.workflow_designer':['任务输入','节点设计','依赖验证','权限审查','发布'],
            'autonomous.quality_recovery':['故障检测','影响隔离','根因分析','修复','回归'],
            'knowledge_data.ingestion_workbench':['来源注册','格式解析','抽取索引','证据质检','治理'],
            'skills.skill_workshop':['需求分析','检索复用','实现与封装','沙箱测试','版本评审'],
        }.get(self.page_id,['需求定义','规划','执行','验证'])
        self._summary();self._flow_strip(steps)
        self._split(self._graph(self.blueprint['visual_title'],note='阶段图为设计定义，状态来自后端记录'),self._side('来源与关联','当前步骤详情'))

    def _quadrants_view(self):
        self._summary(('knowledge','goal'))
        grid=QWidget();lay=QGridLayout(grid)
        for i,(name,sub) in enumerate([('C · Capture','捕捉真实事件和资料'),('O · Organize','组织分类和关联'),('D · Distill','提炼方法和反例'),('E · Express','行动实践与迁移')]):
            frame,v=_panel(name,note=sub)
            v.addWidget(label('来源引用与真实记录请在右侧检查。','muted',True))
            lay.addWidget(frame,i//2,i%2)
        self._split(grid,self._side('跨域证据','四域方法检查器'))

    def _taxonomy_view(self):
        self._summary(('knowledge','source'))
        stages=QWidget();layout=QVBoxLayout(stages);layout.setContentsMargins(5,4,5,4)
        for depth,(title,width) in enumerate([('复用方法 / 规则',240),('可迁移的解决方案',330),('已知问题与适用范围',420),('来源事实 / 文献证据',510)]):
            frame=QFrame();frame.setObjectName('gm28Stage' if depth%2==0 else 'gm28StageAlt')
            frame.setFixedWidth(width);frame.setMinimumHeight(65)
            col=QVBoxLayout(frame);col.addWidget(label(title,'panelHeading'))
            layout.addWidget(frame,0,Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        self._split(_panel('知识方法分层',stages,'由来源到可复用方法，层级对应证据强度')[0],self._side('知识与方法候选','文献/来源锚点'))

    def _errorbook_view(self):
        self._summary(('feedback',));self._flow_strip(['记录症状','收集证据','定位根因','实施修复','独立回归'])
        self._split(_panel('真实问题记录',self._list('问题与回归记录'))[0],_panel('错误原因及证据',self._inspector('症状 / 根因 / 修正规则 / 测试'))[0],(670,440))

    def _portfolio_view(self):
        self._summary(('project','knowledge'))
        self._split(self._graph(self.blueprint['visual_title']),self._side('组合条目','对象状态与引用'))

    def _command_view(self):
        self._summary(('project',))
        cards=QFrame();cards.setObjectName('gm28Card')
        g=QGridLayout(cards)
        for n,name in enumerate(['目标 / 约束','任务 / 里程碑','决策 / 风险','成果 / 证据']):
            p,v=_panel(name,note='点击来源记录查看关联；不得将候选记录自动归属于项目')
            g.addWidget(p,n//2,n%2)
        self._split(cards,self._side('项目上下文','选定项目及证据'))

    def _gantt_view(self):
        self._summary(('work_item','milestone'))
        self._split(self._graph(self.blueprint['visual_title']),self._side('任务与里程碑','来源、负责人及日期'))

    def _matrix_view(self):
        self._summary()
        headers={
            'projects.project_decisions':['决策','候选方案','证据','选择','状态'],
            'projects.project_risks':['风险问题','影响','责任','处理状态','来源'],
            'knowledge_data.theory_history':['观点/理论','历史来源','原文定位','对照','状态'],
            'skills.skill_sandbox':['测试对象','环境','输入','结果','来源'],
            'rsi.candidate_lab':['候选版本','基线','候选','独立评测','决策'],
            'rsi.independent_eval':['评测对象','数据集','证据','指标','状态'],
            'settings.privacy':['数据对象','读取','修改','执行','授权'],
        }.get(self.page_id,['条目','类型','时间','状态','来源'])
        self.table_widget=QTableWidget(0,len(headers))
        self.table_widget.setObjectName('gm28Matrix')
        self.table_widget.setHorizontalHeaderLabels(headers)
        self.table_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_widget.setAlternatingRowColors(True)
        self.table_widget.verticalHeader().setVisible(False)
        self.table_widget.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        for i in range(1,len(headers)):
            self.table_widget.horizontalHeader().setSectionResizeMode(i,QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.itemSelectionChanged.connect(self._table_selected)
        self._split(_panel(self.blueprint['visual_title'],self.table_widget,'数据缺失时留空，不填充虚假的指标/授权状态')[0],_panel('原始记录检查器',self._inspector())[0])

    def _fill_table(self):
        if getattr(self,'table_widget',None) is None:return
        t=self.table_widget;t.blockSignals(True);t.setRowCount(len(self.filtered))
        for i,row in enumerate(self.filtered):
            cells=[record_title(row),str(row.get('_entity_type','')),date_title(row),str(row.get('status','NOT_VERIFIED')),str(row.get('source_ref','—'))]
            for j,val in enumerate(cells[:t.columnCount()]):t.setItem(i,j,QTableWidgetItem(_short(val,65)))
        t.blockSignals(False)

    def _table_selected(self):
        if not self.inspector or getattr(self,'table_widget',None) is None:return
        i=self.table_widget.currentRow()
        if 0<=i<len(self.filtered):self.inspector.show_record(self.filtered[i])

    def _gallery_view(self):
        self._summary(('deliverable',))
        self._split(self._nodes(self.blueprint['visual_title'],'仅展示已存在的成果/交付记录，点击打开来源'),self._side('交付记录索引','验收依据与来源'))

    def _reader_view(self, summary=True):
        if summary:self._summary(('source','evidence'))
        self._tree=QTreeWidget();self._tree.setObjectName('gm28Tree')
        self._tree.setHeaderLabels(['目录 / 记录','来源'])
        self._tree.setAlternatingRowColors(True)
        self._tree.setColumnWidth(0,240)
        for name in (self.page_data.get('sections') or {}).keys():
            parent=QTreeWidgetItem([str(name),''])
            for i,row in enumerate(self.rows):
                if row.get('_entity_type') != name:continue
                child=QTreeWidgetItem([_short(record_title(row),45),_short(row.get('source_ref','—'),25)])
                child.setData(0,Qt.ItemDataRole.UserRole,i)
                parent.addChild(child)
            self._tree.addTopLevelItem(parent)
            parent.setExpanded(True)
        self._tree.itemClicked.connect(self._tree_selected)
        splitter=QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(_panel('来源分类',self._tree)[0])
        splitter.addWidget(_panel('记录索引',self._list('文件 / 资料 / 记录'))[0])
        splitter.addWidget(_panel('阅读与来源',self._inspector('原文证据与验证状态'))[0])
        splitter.setSizes([260,410,430])
        self._body_layout.addWidget(splitter,1)

    def _tree_selected(self, item:QTreeWidgetItem,column:int):
        idx=item.data(0,Qt.ItemDataRole.UserRole)
        if isinstance(idx,int) and self.inspector and 0<=idx<len(self.rows):
            self.inspector.show_record(self.rows[idx])

    def _kanban_view(self):
        self._summary(('work_item',))
        board=QFrame();board.setObjectName('gm28Card')
        hl=QHBoxLayout(board);hl.setContentsMargins(12,10,12,10);hl.setSpacing(9)
        for group in ('待安排','执行中','待核验','已完成'):
            pane,v=_panel(group,note='从权威任务状态分组；当前未连接时为空')
            real=[r for r in self.rows if r.get('_entity_type')=='work_item' and r.get('_origin')=='本机权威记录']
            matched=[r for r in real if group in fmt(r.get('status'))]
            for item in matched[:8]:v.addWidget(label(_short(record_title(item),30),'muted',True))
            if not matched:v.addWidget(label('无已确认任务','muted'))
            v.addStretch(1);hl.addWidget(pane,1)
        self._body_layout.addWidget(board,2)
        self._body_layout.addWidget(_panel('任务与运行来源',self._list('任务候选及运行记录'))[0],1)
        self._body_layout.addWidget(_panel('任务证据',self._inspector())[0],1)

    def _org_view(self):
        self._summary(('agent',))
        self._split(self._graph('总控调度 → 同级员工 → 授权能力',kind='agent_org_tree',note='仅权威 AgentRegistry 中的员工可以显示为已注册'),self._side('员工 / Skill 数据','员工授权详情'))

    def _console_view(self):
        self._summary(('workflow_run',))
        panel=QFrame();panel.setObjectName('gm28Card');layout=QHBoxLayout(panel)
        for title in ('等待 / 排队','运行 / 诊断','验收 / 恢复'):
            card,v=_panel(title,note='状态依据真实 run_id；无法读取时不显示成功')
            layout.addWidget(card,1)
        self._body_layout.addWidget(panel)
        self._split(self._graph('实时执行时间轨迹',kind='live_run_console'),self._side('实际运行与事件','run_id / 状态 / 错误'))

    def _waterfall_view(self):
        self._summary(('workflow_run','event'))
        self._split(self._graph(self.blueprint['visual_title']),self._side('运行与日志','记录来源与时间'))

    def _lineage_view(self):
        self._summary(('data_source','evidence'))
        self._split(self._nodes('带来源的实体节点','血缘连线需要明确的 source_id 关系；未验证时保持独立节点'),self._side('数据源索引','血缘依据 / 权限'))

    def _loop_view(self):
        self._summary(('rsi_cycle',))
        self._split(self._graph(self.blueprint['visual_title'],kind='rsi_closed_loop',note='环形展示为 RSI 方法定义，真实状态请查右侧'),self._side('实际循环记录','候选 / 评测 / 发布证据'))

    def _tracks_view(self):
        self._summary(('rsi_cycle',))
        self._split(self._graph(self.blueprint['visual_title'],kind='evolution_tracks'),self._side('进化候选','接受 / 回滚记录'))

    def _topology_view(self):
        self._summary(('model_route','data_source'))
        self._split(self._graph(self.blueprint['visual_title'],note='结构节点是设计拓扑，不是在线探测结果'),self._side('实际连接与来源','权限、版本和健康检查'))

# The mapping is complete and exact: repeated patterns stays on its approved V2.1
# specialized page; the existing personal-control screen remains untouched.
class GrowthGrowthMapPage28(FidelityPage28):
    """Native layout for growth.growth_map; data remains source-traceable."""
    expected_route = 'growth.growth_map'


class GrowthProfilePage28(FidelityPage28):
    """Native layout for growth.profile; data remains source-traceable."""
    expected_route = 'growth.profile'


class GrowthLifeTimelinePage28(FidelityPage28):
    """Native layout for growth.life_timeline; data remains source-traceable."""
    expected_route = 'growth.life_timeline'


class GrowthWorkExperiencePage28(FidelityPage28):
    """Native layout for growth.work_experience; data remains source-traceable."""
    expected_route = 'growth.work_experience'


class GrowthExperienceDetailPage28(FidelityPage28):
    """Native layout for growth.experience_detail; data remains source-traceable."""
    expected_route = 'growth.experience_detail'


class GrowthStrengthsPage28(FidelityPage28):
    """Native layout for growth.strengths; data remains source-traceable."""
    expected_route = 'growth.strengths'


class GrowthGrowthExperimentPage28(FidelityPage28):
    """Native layout for growth.growth_experiment; data remains source-traceable."""
    expected_route = 'growth.growth_experiment'


class GrowthCodePage28(FidelityPage28):
    """Native layout for growth.code; data remains source-traceable."""
    expected_route = 'growth.code'


class GrowthKnowledgeMethodsPage28(FidelityPage28):
    """Native layout for growth.knowledge_methods; data remains source-traceable."""
    expected_route = 'growth.knowledge_methods'


class GrowthPersonalErrorsPage28(FidelityPage28):
    """Native layout for growth.personal_errors; data remains source-traceable."""
    expected_route = 'growth.personal_errors'


class GrowthPersonalReflectionsPage28(FidelityPage28):
    """Native layout for growth.personal_reflections; data remains source-traceable."""
    expected_route = 'growth.personal_reflections'


class ProjectsProjectOverviewPage28(FidelityPage28):
    """Native layout for projects.project_overview; data remains source-traceable."""
    expected_route = 'projects.project_overview'


class ProjectsProjectCharterPage28(FidelityPage28):
    """Native layout for projects.project_charter; data remains source-traceable."""
    expected_route = 'projects.project_charter'


class ProjectsProjectCommandPage28(FidelityPage28):
    """Native layout for projects.project_command; data remains source-traceable."""
    expected_route = 'projects.project_command'


class ProjectsProjectTimelinePage28(FidelityPage28):
    """Native layout for projects.project_timeline; data remains source-traceable."""
    expected_route = 'projects.project_timeline'


class ProjectsProjectTasksPage28(FidelityPage28):
    """Native layout for projects.project_tasks; data remains source-traceable."""
    expected_route = 'projects.project_tasks'


class ProjectsProjectDecisionsPage28(FidelityPage28):
    """Native layout for projects.project_decisions; data remains source-traceable."""
    expected_route = 'projects.project_decisions'


class ProjectsProjectRisksPage28(FidelityPage28):
    """Native layout for projects.project_risks; data remains source-traceable."""
    expected_route = 'projects.project_risks'


class ProjectsProjectDeliverablesPage28(FidelityPage28):
    """Native layout for projects.project_deliverables; data remains source-traceable."""
    expected_route = 'projects.project_deliverables'


class ProjectsProjectEvidencePage28(FidelityPage28):
    """Native layout for projects.project_evidence; data remains source-traceable."""
    expected_route = 'projects.project_evidence'


class ProjectsProjectErrorsPage28(FidelityPage28):
    """Native layout for projects.project_errors; data remains source-traceable."""
    expected_route = 'projects.project_errors'


class ProjectsProjectReflectionsPage28(FidelityPage28):
    """Native layout for projects.project_reflections; data remains source-traceable."""
    expected_route = 'projects.project_reflections'


class ProjectsCrossProjectExperiencePage28(FidelityPage28):
    """Native layout for projects.cross_project_experience; data remains source-traceable."""
    expected_route = 'projects.cross_project_experience'


class AutonomousTaskCenterPage28(FidelityPage28):
    """Native layout for autonomous.task_center; data remains source-traceable."""
    expected_route = 'autonomous.task_center'


class AutonomousAiEmployeesPage28(FidelityPage28):
    """Native layout for autonomous.ai_employees; data remains source-traceable."""
    expected_route = 'autonomous.ai_employees'


class AutonomousWorkflowDesignerPage28(FidelityPage28):
    """Native layout for autonomous.workflow_designer; data remains source-traceable."""
    expected_route = 'autonomous.workflow_designer'


class AutonomousLiveExecutionPage28(FidelityPage28):
    """Native layout for autonomous.live_execution; data remains source-traceable."""
    expected_route = 'autonomous.live_execution'


class AutonomousExecutionTracePage28(FidelityPage28):
    """Native layout for autonomous.execution_trace; data remains source-traceable."""
    expected_route = 'autonomous.execution_trace'


class AutonomousQualityRecoveryPage28(FidelityPage28):
    """Native layout for autonomous.quality_recovery; data remains source-traceable."""
    expected_route = 'autonomous.quality_recovery'


class AutonomousDeliveryCenterPage28(FidelityPage28):
    """Native layout for autonomous.delivery_center; data remains source-traceable."""
    expected_route = 'autonomous.delivery_center'


class KnowledgeDataKnowledgeOverviewPage28(FidelityPage28):
    """Native layout for knowledge_data.knowledge_overview; data remains source-traceable."""
    expected_route = 'knowledge_data.knowledge_overview'


class KnowledgeDataDataSourceCatalogPage28(FidelityPage28):
    """Native layout for knowledge_data.data_source_catalog; data remains source-traceable."""
    expected_route = 'knowledge_data.data_source_catalog'


class KnowledgeDataIngestionWorkbenchPage28(FidelityPage28):
    """Native layout for knowledge_data.ingestion_workbench; data remains source-traceable."""
    expected_route = 'knowledge_data.ingestion_workbench'


class KnowledgeDataLibraryPage28(FidelityPage28):
    """Native layout for knowledge_data.library; data remains source-traceable."""
    expected_route = 'knowledge_data.library'


class KnowledgeDataTheoryHistoryPage28(FidelityPage28):
    """Native layout for knowledge_data.theory_history; data remains source-traceable."""
    expected_route = 'knowledge_data.theory_history'


class KnowledgeDataEvidenceCenterPage28(FidelityPage28):
    """Native layout for knowledge_data.evidence_center; data remains source-traceable."""
    expected_route = 'knowledge_data.evidence_center'


class KnowledgeDataLineageQualityPage28(FidelityPage28):
    """Native layout for knowledge_data.lineage_quality; data remains source-traceable."""
    expected_route = 'knowledge_data.lineage_quality'


class SkillsSkillOverviewPage28(FidelityPage28):
    """Native layout for skills.skill_overview; data remains source-traceable."""
    expected_route = 'skills.skill_overview'


class SkillsSkillRegistryPage28(FidelityPage28):
    """Native layout for skills.skill_registry; data remains source-traceable."""
    expected_route = 'skills.skill_registry'


class SkillsSkillWorkshopPage28(FidelityPage28):
    """Native layout for skills.skill_workshop; data remains source-traceable."""
    expected_route = 'skills.skill_workshop'


class SkillsSkillSandboxPage28(FidelityPage28):
    """Native layout for skills.skill_sandbox; data remains source-traceable."""
    expected_route = 'skills.skill_sandbox'


class SkillsSkillQualityPage28(FidelityPage28):
    """Native layout for skills.skill_quality; data remains source-traceable."""
    expected_route = 'skills.skill_quality'


class SkillsSkillErrorsPage28(FidelityPage28):
    """Native layout for skills.skill_errors; data remains source-traceable."""
    expected_route = 'skills.skill_errors'


class SkillsSkillReflectionsPage28(FidelityPage28):
    """Native layout for skills.skill_reflections; data remains source-traceable."""
    expected_route = 'skills.skill_reflections'


class SkillsSkillVersionsPage28(FidelityPage28):
    """Native layout for skills.skill_versions; data remains source-traceable."""
    expected_route = 'skills.skill_versions'


class RsiRsiOverviewPage28(FidelityPage28):
    """Native layout for rsi.rsi_overview; data remains source-traceable."""
    expected_route = 'rsi.rsi_overview'


class RsiCrossDomainFeedbackPage28(FidelityPage28):
    """Native layout for rsi.cross_domain_feedback; data remains source-traceable."""
    expected_route = 'rsi.cross_domain_feedback'


class RsiRootCausePage28(FidelityPage28):
    """Native layout for rsi.root_cause; data remains source-traceable."""
    expected_route = 'rsi.root_cause'


class RsiCandidateLabPage28(FidelityPage28):
    """Native layout for rsi.candidate_lab; data remains source-traceable."""
    expected_route = 'rsi.candidate_lab'


class RsiEvolutionTracksPage28(FidelityPage28):
    """Native layout for rsi.evolution_tracks; data remains source-traceable."""
    expected_route = 'rsi.evolution_tracks'


class RsiIndependentEvalPage28(FidelityPage28):
    """Native layout for rsi.independent_eval; data remains source-traceable."""
    expected_route = 'rsi.independent_eval'


class RsiReleaseRollbackPage28(FidelityPage28):
    """Native layout for rsi.release_rollback; data remains source-traceable."""
    expected_route = 'rsi.release_rollback'


class SettingsSystemStatusPage28(FidelityPage28):
    """Native layout for settings.system_status; data remains source-traceable."""
    expected_route = 'settings.system_status'


class SettingsModelGatewayPage28(FidelityPage28):
    """Native layout for settings.model_gateway; data remains source-traceable."""
    expected_route = 'settings.model_gateway'


class SettingsToolConnectorsPage28(FidelityPage28):
    """Native layout for settings.tool_connectors; data remains source-traceable."""
    expected_route = 'settings.tool_connectors'


class SettingsDeviceSyncPage28(FidelityPage28):
    """Native layout for settings.device_sync; data remains source-traceable."""
    expected_route = 'settings.device_sync'


class SettingsPrivacyPage28(FidelityPage28):
    """Native layout for settings.privacy; data remains source-traceable."""
    expected_route = 'settings.privacy'


class SettingsStorageBackupPage28(FidelityPage28):
    """Native layout for settings.storage_backup; data remains source-traceable."""
    expected_route = 'settings.storage_backup'


class SettingsSystemLogsPage28(FidelityPage28):
    """Native layout for settings.system_logs; data remains source-traceable."""
    expected_route = 'settings.system_logs'


PAGE_CLASSES_28 = {
    'growth.growth_map': GrowthGrowthMapPage28,
    'growth.profile': GrowthProfilePage28,
    'growth.life_timeline': GrowthLifeTimelinePage28,
    'growth.work_experience': GrowthWorkExperiencePage28,
    'growth.experience_detail': GrowthExperienceDetailPage28,
    'growth.strengths': GrowthStrengthsPage28,
    'growth.growth_experiment': GrowthGrowthExperimentPage28,
    'growth.code': GrowthCodePage28,
    'growth.knowledge_methods': GrowthKnowledgeMethodsPage28,
    'growth.personal_errors': GrowthPersonalErrorsPage28,
    'growth.personal_reflections': GrowthPersonalReflectionsPage28,
    'projects.project_overview': ProjectsProjectOverviewPage28,
    'projects.project_charter': ProjectsProjectCharterPage28,
    'projects.project_command': ProjectsProjectCommandPage28,
    'projects.project_timeline': ProjectsProjectTimelinePage28,
    'projects.project_tasks': ProjectsProjectTasksPage28,
    'projects.project_decisions': ProjectsProjectDecisionsPage28,
    'projects.project_risks': ProjectsProjectRisksPage28,
    'projects.project_deliverables': ProjectsProjectDeliverablesPage28,
    'projects.project_evidence': ProjectsProjectEvidencePage28,
    'projects.project_errors': ProjectsProjectErrorsPage28,
    'projects.project_reflections': ProjectsProjectReflectionsPage28,
    'projects.cross_project_experience': ProjectsCrossProjectExperiencePage28,
    'autonomous.task_center': AutonomousTaskCenterPage28,
    'autonomous.ai_employees': AutonomousAiEmployeesPage28,
    'autonomous.workflow_designer': AutonomousWorkflowDesignerPage28,
    'autonomous.live_execution': AutonomousLiveExecutionPage28,
    'autonomous.execution_trace': AutonomousExecutionTracePage28,
    'autonomous.quality_recovery': AutonomousQualityRecoveryPage28,
    'autonomous.delivery_center': AutonomousDeliveryCenterPage28,
    'knowledge_data.knowledge_overview': KnowledgeDataKnowledgeOverviewPage28,
    'knowledge_data.data_source_catalog': KnowledgeDataDataSourceCatalogPage28,
    'knowledge_data.ingestion_workbench': KnowledgeDataIngestionWorkbenchPage28,
    'knowledge_data.library': KnowledgeDataLibraryPage28,
    'knowledge_data.theory_history': KnowledgeDataTheoryHistoryPage28,
    'knowledge_data.evidence_center': KnowledgeDataEvidenceCenterPage28,
    'knowledge_data.lineage_quality': KnowledgeDataLineageQualityPage28,
    'skills.skill_overview': SkillsSkillOverviewPage28,
    'skills.skill_registry': SkillsSkillRegistryPage28,
    'skills.skill_workshop': SkillsSkillWorkshopPage28,
    'skills.skill_sandbox': SkillsSkillSandboxPage28,
    'skills.skill_quality': SkillsSkillQualityPage28,
    'skills.skill_errors': SkillsSkillErrorsPage28,
    'skills.skill_reflections': SkillsSkillReflectionsPage28,
    'skills.skill_versions': SkillsSkillVersionsPage28,
    'rsi.rsi_overview': RsiRsiOverviewPage28,
    'rsi.cross_domain_feedback': RsiCrossDomainFeedbackPage28,
    'rsi.root_cause': RsiRootCausePage28,
    'rsi.candidate_lab': RsiCandidateLabPage28,
    'rsi.evolution_tracks': RsiEvolutionTracksPage28,
    'rsi.independent_eval': RsiIndependentEvalPage28,
    'rsi.release_rollback': RsiReleaseRollbackPage28,
    'settings.system_status': SettingsSystemStatusPage28,
    'settings.model_gateway': SettingsModelGatewayPage28,
    'settings.tool_connectors': SettingsToolConnectorsPage28,
    'settings.device_sync': SettingsDeviceSyncPage28,
    'settings.privacy': SettingsPrivacyPage28,
    'settings.storage_backup': SettingsStorageBackupPage28,
    'settings.system_logs': SettingsSystemLogsPage28,
}
assert len(PAGE_CLASSES_28)==59
assert len(set(PAGE_CLASSES_28.values()))==59

__all__ = ['FidelityPage28','PAGE_CLASSES_28','PAGE_BLUEPRINTS','VISUAL_QSS','EvidenceNodes28']
