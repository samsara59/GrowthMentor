# -*- coding: utf-8 -*-
"""Sixty native Qt business pages, backed by the frozen GM61 V1.7 read-only contract.

UI: QWidget/QSplitter/QTreeWidget/QTableWidget/QGraphicsView only; no embedded HTML.
Business writes, Agent execution and permissions are intentionally not fabricated.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QLineEdit, QComboBox, QVBoxLayout,
    QHBoxLayout, QGridLayout, QSplitter, QTreeWidget, QTreeWidgetItem,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QTextEdit,
    QScrollArea, QListWidget, QListWidgetItem, QTabWidget, QProgressBar,
    QSizePolicy,
)
from app.desktop.gm61_page_data import load_page
from app.desktop.gm61_native20_graphics import NativeGraph


def fmt(x):
    if x is None:return '—'
    if isinstance(x,(dict,list)):
        return json.dumps(x,ensure_ascii=False)
    return str(x)


def record_title(row):
    return fmt(row.get('title') or row.get('name') or row.get('label') or row.get('id') or '未命名记录')


def date_title(row):
    return fmt(row.get('date_label') or row.get('start_date') or row.get('occurred_at') or row.get('created_at') or '时间待核验')


def label(text, role='body', wordwrap=False):
    x=QLabel(fmt(text))
    x.setObjectName('gm20_'+role)
    x.setWordWrap(wordwrap)
    x.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return x


def box(title: str, content: QWidget, stretch=1):
    outer=QFrame();outer.setObjectName('gm20Surface')
    layout=QVBoxLayout(outer);layout.setContentsMargins(12,12,12,12);layout.setSpacing(10)
    if title:layout.addWidget(label(title,'panelHeading'))
    layout.addWidget(content,stretch)
    return outer


class RecordInspector(QWidget):
    """Trust-aware source viewer, never silently upgrades a candidate to verified."""
    def __init__(self, title='证据 / 记录检查器',parent=None):
        super().__init__(parent)
        self.setObjectName('gm20Inspector')
        v=QVBoxLayout(self);v.setContentsMargins(13,12,13,12);v.setSpacing(8)
        v.addWidget(label(title,'panelHeading'))
        self.name=label('选择一个节点或记录','inspectorTitle',True);v.addWidget(self.name)
        self.origin=label('来源状态：尚未选择','muted',True);v.addWidget(self.origin)
        self.source=label('来源引用：—','muted',True);v.addWidget(self.source)
        v.addWidget(label('记录详情','fieldHeading'))
        self.text=QTextEdit();self.text.setObjectName('gm20DetailText');self.text.setReadOnly(True)
        self.text.setPlainText('点击图形节点、时间点或列表中的记录，查看真实来源和验证状态。')
        v.addWidget(self.text,1)

    def show_record(self,record:dict|None):
        if not record:
            self.name.setText('选择一个节点或记录')
            self.origin.setText('尚未选中记录')
            self.source.setText('来源引用：—')
            self.text.setPlainText('无可显示的记录。缺失数据源不代表业务记录数量为零。')
            return
        self.name.setText(record_title(record))
        self.origin.setText('数据层：'+fmt(record.get('_origin'))+'   |   状态：'+fmt(record.get('status','NOT_VERIFIED')))
        self.source.setText('来源引用：'+fmt(record.get('source_ref') or record.get('source_id') or record.get('id')))
        details=[]
        for k,v in record.items():
            if k.startswith('_'):continue
            details.append(f'{k}: {fmt(v)}')
        self.text.setPlainText('\n'.join(details))


class RecordList(QWidget):
    changed=Signal(int)
    def __init__(self, title='来源记录',parent=None):
        super().__init__(parent)
        v=QVBoxLayout(self);v.setContentsMargins(0,0,0,0);v.setSpacing(5)
        v.addWidget(label(title,'panelHeading'))
        self.list=QListWidget();self.list.setObjectName('gm20RecordList')
        self.list.currentRowChanged.connect(self.changed.emit)
        v.addWidget(self.list,1)
    def set_records(self, records):
        self.list.blockSignals(True)
        self.list.clear()
        for row in records:
            it=QListWidgetItem(record_title(row))
            it.setToolTip(f"{fmt(row.get('_origin'))} · {fmt(row.get('status'))}\n{fmt(row.get('source_ref'))}")
            self.list.addItem(it)
        self.list.blockSignals(False)


class NativePage(QWidget):
    """Single native QWidget page with a page-specific composition, not an HTML WebView."""
    route_requested=Signal(str)

    def __init__(self,root:Path,meta:dict,description:str='',parent=None):
        super().__init__(parent)
        self.root=Path(root)
        self.meta=dict(meta)
        self.page_id=meta['page_id']
        self.visualization_type=meta['visualization_type']
        self.setObjectName('gm20Page_'+self.page_id.replace('.','_'))
        self.description=description
        self.page_data={}
        self.rows=[]
        self.filtered=[]
        self.graph=None
        self.records_list=None
        self.inspector=None
        self.filter_edit=None
        self.origin_combo=None
        self._main=None
        self._body=None
        self._body_layout=None
        self._build_base()
        self.refresh()

    def _build_base(self):
        root=QVBoxLayout(self);root.setContentsMargins(18,14,18,16);root.setSpacing(10)
        head=QHBoxLayout()
        titlecol=QVBoxLayout();titlecol.setSpacing(4)
        titlecol.addWidget(label('GROWTHMENTOR  /  NATIVE QT WORKSPACE','kicker'))
        titlecol.addWidget(label(self.meta['title'],'pageTitle'))
        titlecol.addWidget(label(self.description,'subTitle',True))
        head.addLayout(titlecol,1)
        self.refresh_btn=QPushButton('刷新数据');self.refresh_btn.setObjectName('gm20PrimaryButton')
        self.refresh_btn.clicked.connect(self.refresh)
        head.addWidget(self.refresh_btn)
        root.addLayout(head)
        self.data_status=label('本机数据状态待确认','statusBanner',True)
        root.addWidget(self.data_status)
        self._body=QWidget();self._body_layout=QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0,0,0,0)
        self._body_layout.setSpacing(10)
        root.addWidget(self._body,1)
        root.setStretchFactor(self._body,1)

    def _load(self):
        page=load_page(self.root,self.page_id,domain_id=getattr(self, "domain_id", None))
        rows=[]
        # Preserve history and canonical separately; a snapshot is NOT verified by itself.
        for entity_type,section in (page.get('sections') or {}).items():
            for item in section.get('rows') or []:
                row=dict(item)
                row['_entity_type']=entity_type
                row['_origin']='历史候选（未核验）'
                rows.append(row)
        for entity_type,state in (page.get('live_authority') or {}).items():
            if state.get('provider_status')=='READY':
                for item in state.get('rows') or []:
                    row=dict(item)
                    row['_entity_type']=entity_type
                    row['_origin']='本人自述（未独立核验）' if row.get('status')=='SELF_REPORTED' else '本机权威记录'
                    rows.append(row)
        return page,rows

    def refresh(self, *_, if_changed=False):
        try:
            page, rows = self._load()
            if if_changed and page == self.page_data:
                return
            self.page_data, self.rows = page, rows
            deps=self.page_data.get('dependencies') or []
            ready=sum(d.get('canonical_provider_status')=='READY' for d in deps)
            hist=sum(len(v.get('rows') or []) for v in (self.page_data.get('sections') or {}).values())
            live=len(self.rows)-hist
            self.data_status.setText(
                f'历史候选：{hist} 条 · 本机记录：{live} 条 · 来源已连接：{ready}/{len(deps)}  '
                '｜ 候选不能自动视为已验证事实；未连接不等于零。'
            )
            self.setProperty('gm20LoadStatus','READY')
        except Exception as exc:
            self.page_data={}
            self.rows=[]
            self.data_status.setText(f'页面读取失败：{type(exc).__name__}: {exc}')
            self.setProperty('gm20LoadStatus','ERROR')
        self._rebuild_body()

    def _clear(self):
        while self._body_layout.count():
            item=self._body_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    sub=item.layout().takeAt(0)
                    if sub.widget():sub.widget().deleteLater()
        self.graph=None
        self.records_list=None
        self.inspector=None
        self.filter_edit=None
        self.origin_combo=None

    def _rebuild_body(self):
        self._clear()
        kind=self.visualization_type
        if kind=='repeated_pattern_network':self._pattern_page()
        elif kind=='multi_lane_life_timeline':self._timeline_page()
        elif kind=='strength_evidence_network':self._strength_page()
        elif kind=='library_reading_room':self._library_page()
        elif kind=='profile_evidence_sheet':self._profile_page()
        elif kind in {'personal_errorbook','project_errorbook','skill_errorbook'}:self._error_page()
        elif kind in {'source_directory_tree','project_evidence_file_tree','backup_storage_tree','method_taxonomy','skill_registry_details','asset_catalog_graph'}:self._tree_page()
        elif kind in {'charter_intake','skill_builder_workbench'}:self._builder_page()
        elif kind in {'personal_reflection_stream','reflection_stream','project_retrospective','skill_reflection_stream'}:self._reflection_page()
        elif kind in {'source_evidence_inspector','experience_evidence_inspector'}:self._evidence_page()
        elif kind in {'task_queue','skill_execution_metrics'}:self._table_page()
        else:self._graph_page()

    def _bar(self, captions):
        frame=QFrame();frame.setObjectName('gm20MetricBar')
        l=QHBoxLayout(frame);l.setContentsMargins(0,0,0,0);l.setSpacing(0)
        for i,(cap,val,note) in enumerate(captions):
            cell=QFrame();cell.setObjectName('gm20MetricCell')
            col=QVBoxLayout(cell);col.setContentsMargins(14,10,14,10);col.setSpacing(3)
            col.addWidget(label(cap,'statCaption'));col.addWidget(label(val,'statValue'))
            col.addWidget(label(note,'statNote',True))
            l.addWidget(cell,1)
        return frame

    def _tools(self, placeholder='搜索记录 / 来源 ID / 证据'):
        tools=QHBoxLayout()
        self.filter_edit=QLineEdit()
        self.filter_edit.setPlaceholderText(placeholder)
        self.filter_edit.setObjectName('gm20SearchInput')
        self.filter_edit.textChanged.connect(self._filter)
        tools.addWidget(self.filter_edit,1)
        self.origin_combo=QComboBox()
        self.origin_combo.addItem('全部记录','all')
        self.origin_combo.addItem('仅本机记录','live')
        self.origin_combo.addItem('仅历史候选','history')
        self.origin_combo.currentIndexChanged.connect(self._filter)
        tools.addWidget(self.origin_combo)
        self._body_layout.addLayout(tools)

    def _filter(self,*args):
        query=self.filter_edit.text().casefold() if self.filter_edit else ''
        source=self.origin_combo.currentData() if self.origin_combo else 'all'
        def permitted(row):
            if source=='live' and row.get('_origin')=='历史候选（未核验）':return False
            if source=='history' and row.get('_origin')!='历史候选（未核验）':return False
            if query and not any(query in fmt(row.get(k)).casefold() for k in ('title','name','id','source_ref','status','description')):
                return False
            return True
        self.filtered=[r for r in self.rows if permitted(r)]
        if self.graph:self.graph.set_records(self.filtered)
        if self.records_list:self.records_list.set_records(self.filtered)
        if self.inspector:self.inspector.show_record(self.filtered[0] if self.filtered else None)
        if hasattr(self,'table_widget') and self.table_widget is not None:
            self._fill_table()

    def _selected(self,index:int):
        if self.inspector and 0<=index<len(self.filtered):self.inspector.show_record(self.filtered[index])
        if self.records_list and self.records_list.list.currentRow()!=index:
            self.records_list.list.blockSignals(True)
            self.records_list.list.setCurrentRow(index)
            self.records_list.list.blockSignals(False)

    def _graph_and_inspector(self, heading='关系 / 时间 / 流程画布',inspector_title='详情检查器',add_list=False,ratio=(870,260)):
        split=QSplitter(Qt.Orientation.Horizontal)
        split.setObjectName('gm20CanvasSplit')
        self.graph=NativeGraph(self.visualization_type)
        self.graph.record_clicked.connect(self._selected)
        split.addWidget(box(heading,self.graph))
        detail=QFrame();detail.setObjectName('gm20RightPanel')
        detail_l=QVBoxLayout(detail);detail_l.setContentsMargins(0,0,0,0);detail_l.setSpacing(8)
        if add_list:
            self.records_list=RecordList('来源记录（可点击）')
            self.records_list.changed.connect(self._selected)
            detail_l.addWidget(self.records_list,1)
        self.inspector=RecordInspector(inspector_title)
        detail_l.addWidget(self.inspector,2)
        split.addWidget(detail)
        split.setSizes(list(ratio))
        self._body_layout.addWidget(split,1)
        self._tools()
        self._filter()

    def _pattern_page(self):
        self._body_layout.addWidget(self._bar([
            ('分析对象','跨经历','不同来源 · 等待归纳'),
            ('模式状态','候选','需要独立证据支持'),
            ('证据要求','可追溯','每条模式关联来源'),
            ('分析原则','含反例','记录不适用情境'),
        ]))
        self._graph_and_inspector('重复行为模式聚类网络','模式检查器',False,(940,290))

    def _timeline_page(self):
        self._body_layout.addWidget(self._bar([
            ('时间范围','按来源日期','不按聊天时间代替现实时间'),
            ('事件筛选','多轨','教育 / 项目 / 决策 / 知识'),
            ('可信状态','逐条核验','未来计划与已发生经历分离'),
        ]))
        self._graph_and_inspector('人生多轨时间线','事件来源与证据',True,(900,300))

    def _strength_page(self):
        tabs=QTabWidget()
        tabs.setObjectName('gm20StrengthTabs')
        for k in ['优势概览','优势理论','证据网络','组合优势','情境匹配','职业匹配','验证实验']:
            pane=QWidget();v=QVBoxLayout(pane);v.setContentsMargins(10,9,10,9)
            v.addWidget(label(f'{k}：来自本人历史候选与未来证据；只读呈现，不替代实际测评。','muted',True))
            tabs.addTab(pane,k)
        self._body_layout.addWidget(tabs)
        self._graph_and_inspector('优势候选与证据关系','优势证据检查器',False)

    def _library_page(self):
        split=QSplitter(Qt.Orientation.Horizontal)
        left=QFrame();left.setObjectName('gm20Surface');ll=QVBoxLayout(left)
        ll.addWidget(label('知识馆藏分类','panelHeading'))
        category=QTreeWidget();category.setHeaderHidden(True)
        for title in ['来源文件','书籍与论文','个人知识','研究方法','证据档案']:
            category.addTopLevelItem(QTreeWidgetItem([title]))
        ll.addWidget(category,1);split.addWidget(left)
        middle=QFrame();middle.setObjectName('gm20Surface');ml=QVBoxLayout(middle)
        ml.addWidget(label('书目 / 论文 / 笔记索引','panelHeading'))
        self.records_list=RecordList('历史候选与已连接资产')
        ml.addWidget(self.records_list,1);split.addWidget(middle)
        self.inspector=RecordInspector('阅读器 / 原文来源')
        self.records_list.changed.connect(self._selected)
        split.addWidget(self.inspector)
        split.setSizes([200,480,450])
        self._body_layout.addWidget(split,1)
        self._tools('检索文献、标题、来源')
        self._filter()

    def _profile_page(self):
        split=QSplitter(Qt.Orientation.Horizontal)
        left=QWidget();v=QVBoxLayout(left)
        for heading in ['基本情况与学习阶段','研究与项目实践','长期目标与约束']:
            card=QFrame();card.setObjectName('gm20Surface')
            cl=QVBoxLayout(card)
            cl.addWidget(label(heading,'panelHeading'))
            cl.addWidget(label('内容依据本人历史候选数据；个人隐私信息不从外部自动补全。','muted',True))
            v.addWidget(card)
        v.addStretch(1);split.addWidget(left)
        self.inspector=RecordInspector('个人档案证据检查器')
        split.addWidget(self.inspector)
        split.setSizes([770,340])
        self._body_layout.addWidget(split,1)
        self.records_list=RecordList('已有档案 / 经历证据')
        self.records_list.changed.connect(self._selected)
        self._body_layout.addWidget(self.records_list,1)
        self._tools('搜索档案、教育、经历、证据')
        self._filter()

    def _error_page(self):
        self._body_layout.addWidget(self._bar([
            ('问题来源','真实记录','历史候选和业务库分开显示'),
            ('闭环规范','症状 → 根因','修正 → 回归 → 防复发'),
            ('完成状态','凭测试证明','禁止把方案写成修复成功'),
        ]))
        flow=QFrame();flow.setObjectName('gm20Surface')
        v=QVBoxLayout(flow)
        v.addWidget(label('问题—根因—修复闭环','panelHeading'))
        h=QHBoxLayout()
        for i,k in enumerate(['记录症状','收集证据','定位根因','实施修复','独立回归']):
            node=QFrame();node.setObjectName('gm20FlowStage')
            nv=QVBoxLayout(node);nv.addWidget(label(f'{i+1:02d}  {k}','flowTitle'))
            nv.addWidget(label('阶段说明，不代表已执行','muted',True))
            h.addWidget(node)
        v.addLayout(h)
        self._body_layout.addWidget(flow,1)
        split=QSplitter(Qt.Orientation.Horizontal)
        self.records_list=RecordList('错题 / 问题记录')
        self.records_list.changed.connect(self._selected)
        split.addWidget(box('问题记录',self.records_list))
        self.inspector=RecordInspector('证据与回归检查器')
        split.addWidget(self.inspector);split.setSizes([680,460])
        self._body_layout.addWidget(split,2)
        self._tools()
        self._filter()

    def _tree_page(self):
        split=QSplitter(Qt.Orientation.Horizontal)
        left=QFrame();left.setObjectName('gm20Surface');lv=QVBoxLayout(left)
        lv.addWidget(label('来源 / 分类目录','panelHeading'))
        self._tree=QTreeWidget();self._tree.setObjectName('gm20SourceTree')
        self._tree.setHeaderLabels(['分类 / 对象','来源'])
        self._tree.setColumnWidth(0,310)
        for typ in (self.page_data.get('sections') or {}).keys():
            parent=QTreeWidgetItem([typ,''])
            self._tree.addTopLevelItem(parent)
            for i,r in enumerate(self.rows):
                if r.get('_entity_type')!=typ:continue
                child=QTreeWidgetItem([record_title(r),fmt(r.get('source_ref','—'))])
                child.setData(0,Qt.ItemDataRole.UserRole,i)
                parent.addChild(child)
            parent.setExpanded(True)
        def select(item,col):
            i=item.data(0,Qt.ItemDataRole.UserRole)
            if isinstance(i,int) and self.inspector:self.inspector.show_record(self.rows[i])
        self._tree.itemClicked.connect(select)
        lv.addWidget(self._tree,1)
        split.addWidget(left)
        self.inspector=RecordInspector('来源文件 / Manifest / 证据详情')
        split.addWidget(self.inspector);split.setSizes([750,350])
        self._body_layout.addWidget(split,1)
        self._body_layout.addWidget(label('目录按 V1.7 实体类型组织；已安装 Skill、已授权连接器等仅由其权威注册表确认。','muted',True))

    def _builder_page(self):
        self._body_layout.addWidget(self._bar([
            ('需求澄清','问题 / 目标','必须定义可验证输出'),
            ('约束检查','权限 / 范围','仅展示可阅读的已有记录'),
            ('验收证据','独立回归','本页面不发起写库或部署'),
        ]))
        flow=QFrame();flow.setObjectName('gm20Surface');vl=QVBoxLayout(flow)
        vl.addWidget(label('规格构建与审查路径','panelHeading'))
        h=QHBoxLayout()
        for name in ['提出问题','范围界定','依赖与权限','测试设计','评审与登记']:
            stage=QFrame();stage.setObjectName('gm20FlowStage')
            l=QVBoxLayout(stage);l.addWidget(label(name,'flowTitle'))
            h.addWidget(stage)
        vl.addLayout(h)
        self._body_layout.addWidget(flow,1)
        self.records_list=RecordList('可核对的需求与立项候选')
        self.inspector=RecordInspector('立项/构建依据')
        split=QSplitter(Qt.Orientation.Horizontal)
        self.records_list.changed.connect(self._selected)
        split.addWidget(self.records_list);split.addWidget(self.inspector)
        split.setSizes([650,450])
        self._body_layout.addWidget(split,2)
        self._tools();self._filter()

    def _reflection_page(self):
        self._body_layout.addWidget(label('反思时间流：事实 → 判断 → 改进行动 → 后续验证。未经核验的反思只作为候选，不升级为结论。','muted',True))
        split=QSplitter(Qt.Orientation.Horizontal)
        self.records_list=RecordList('按来源记录查看反思')
        self.records_list.changed.connect(self._selected)
        split.addWidget(box('反思/复盘轨迹',self.records_list))
        self.inspector=RecordInspector('原始反思与证据')
        split.addWidget(self.inspector)
        split.setSizes([750,340])
        self._body_layout.addWidget(split,1)
        self._tools();self._filter()

    def _evidence_page(self):
        split=QSplitter(Qt.Orientation.Horizontal)
        self.records_list=RecordList('原始经历 / 来源索引')
        self.records_list.changed.connect(self._selected)
        split.addWidget(box('原始事件与资料',self.records_list))
        self.inspector=RecordInspector('原文证据 · 来源锚点 · 可信状态')
        split.addWidget(self.inspector)
        split.setSizes([650,450])
        self._body_layout.addWidget(split,1)
        self._body_layout.addWidget(label('没有原始文件定位与来源哈希时，不能把候选摘要称为可验证原文。','muted'))
        self._tools();self._filter()

    def _table_page(self):
        self.table_widget=QTableWidget(0,5)
        self.table_widget.setHorizontalHeaderLabels(['记录 / 对象','类型','时间','状态','来源'])
        self.table_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_widget.setAlternatingRowColors(True)
        self.table_widget.verticalHeader().setVisible(False)
        self.table_widget.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        for j in range(1,5):self.table_widget.horizontalHeader().setSectionResizeMode(j,QHeaderView.ResizeMode.ResizeToContents)
        split=QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(box('任务 / 指标与来源表',self.table_widget))
        self.inspector=RecordInspector('行记录详细字段')
        split.addWidget(self.inspector);split.setSizes([820,290])
        def selected():
            rr=self.table_widget.currentRow()
            if 0<=rr<len(self.filtered):self.inspector.show_record(self.filtered[rr])
        self.table_widget.itemSelectionChanged.connect(selected)
        self._body_layout.addWidget(split,1)
        self._tools();self._filter()

    def _fill_table(self):
        if not hasattr(self,'table_widget') or self.table_widget is None:return
        t=self.table_widget
        t.blockSignals(True);t.setRowCount(len(self.filtered))
        for i,r in enumerate(self.filtered):
            columns=[record_title(r),fmt(r.get('_entity_type')),date_title(r),fmt(r.get('status','NOT_VERIFIED')),fmt(r.get('source_ref','—'))]
            for j,c in enumerate(columns):t.setItem(i,j,QTableWidgetItem(c))
        t.blockSignals(False)

    def _graph_page(self):
        title={
            'agent_org_tree':'AI 员工同级组织结构',
            'workflow_dag':'工作流 DAG / 节点依赖',
            'project_event_chronicle':'项目事实事件时间线',
            'task_milestone_gantt':'任务与里程碑甘特图',
            'data_lineage_graph':'数据血缘与来源追踪',
            'rsi_closed_loop':'RSI 观察→诊断→候选→评测→决策闭环',
            'model_routing_graph':'本地与云端模型路由',
            'evolution_tracks':'多轨进化时间轴',
            'cognition_relation_graph':'个人认知关系网络',
            'code_four_domains':'CODE 人生管理四域',
            'skill_capability_network':'Skill 与能力依赖网络',
        }.get(self.visualization_type,self.meta['title']+' · 专业视图')
        self._graph_and_inspector(title,'来源 / 权限 / 运行状态检查器',self.visualization_type in {
            'project_event_chronicle','run_trace_waterfall','feedback_timeline','skill_release_timeline',
            'release_rollback_timeline','model_routing_graph','project_portfolio','workflow_dag',
        })


__all__=['NativePage','RecordInspector','RecordList']
