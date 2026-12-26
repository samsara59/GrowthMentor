# -*- coding: utf-8 -*-
"""Native Qt GraphicsScene visualizations; no Chromium/QWebEngine/HTML.

Every drawable data node carries its actual source-row index. Static workflow labels
are explicitly schematic; they never claim a workflow was executed.
"""
from __future__ import annotations

import math
import re
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QBrush, QPen, QFont, QPainter
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsItem, QFrame

COL = {
    "green": "#2C9C66", "dark": "#154B38", "muted": "#779185",
    "line": "#C5DCD0", "blue": "#56A4C4", "violet": "#9C81CB",
    "orange": "#E5A447", "white": "#FFFFFF", "pale": "#EFF8F2",
}


def _title(row: dict) -> str:
    return str(row.get('title') or row.get('name') or row.get('label') or row.get('id') or '未命名记录')


def _date(row: dict) -> str:
    return str(row.get('date_label') or row.get('start_date') or row.get('occurred_at') or row.get('created_at') or '时间待核验')


class NativeGraph(QGraphicsView):
    """QGraphicsView/QGraphicsScene: interactive graphs, timelines and diagrams."""
    record_clicked = Signal(int)

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.records: list[dict] = []
        self.scene_model = QGraphicsScene(self)
        self.setScene(self.scene_model)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setBackgroundBrush(QColor('#FFFFFF'))
        self.setObjectName('gm20NativeGraphics_' + re.sub(r'[^a-zA-Z0-9]', '_', kind))
        self.scene_model.selectionChanged.connect(self._selection)
        self._size = (1120, 625)
        self.redraw()

    def set_records(self, records: list[dict]):
        self.records = list(records)
        self.redraw()

    def _text(self, x, y, value, px=12, color='#274D3C', bold=False, width=None):
        t = self.scene_model.addText(str(value), QFont('Microsoft YaHei', max(7, int(px)), 700 if bold else 400))
        t.setDefaultTextColor(QColor(color))
        t.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        t.setPos(x, y)
        if width:
            t.setTextWidth(width)
        return t

    def _line(self, x1, y1, x2, y2, color='#B6D6BF', width=2, style=None):
        pen = QPen(QColor(color), width)
        if style:pen.setStyle(style)
        self.scene_model.addLine(x1, y1, x2, y2, pen)

    def _rect(self, x, y, w, h, fill='#FFFFFF', edge='#D9E9DD', radius=10, index=None, tip=None):
        item = self.scene_model.addRect(QRectF(x, y, w, h), QPen(QColor(edge)), QBrush(QColor(fill)))
        # QGraphicsRectItem is native, but does not have a rounded corner radius.
        item.setData(0, index)
        if index is not None:
            item.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
            item.setToolTip(tip or _title(self.records[index]))
        return item

    def _ellipse(self, x, y, w, h, fill='#EEF6F0', edge='#DAE9DF', index=None):
        item = self.scene_model.addEllipse(x,y,w,h,QPen(QColor(edge)),QBrush(QColor(fill)))
        item.setData(0,index)
        if index is not None:
            item.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
            item.setToolTip(_title(self.records[index]))
        return item

    def _node(self, x, y, title, index=None, w=170, h=48, fill='#FFFFFF', edge='#AFCFB9', sub=''):
        self._rect(x-w/2,y-h/2,w,h,fill,edge,9,index,tip=title)
        self._text(x-w/2+10,y-h/2+5,title[:23],11,'#245941',True,w-14)
        if sub:
            self._text(x-w/2+10,y+h/2-19,str(sub)[:24],8,'#819688',False,w-14)

    def _selection(self):
        for item in self.scene_model.selectedItems():
            index=item.data(0)
            if isinstance(index,int) and 0<=index<len(self.records):
                self.record_clicked.emit(index)
                break

    def resizeEvent(self,event):  # noqa: N802
        super().resizeEvent(event)
        self.fitInView(self.scene_model.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def redraw(self):
        self.scene_model.clear()
        kind=self.kind
        if kind=='repeated_pattern_network':self._pattern()
        elif kind in {'multi_lane_life_timeline','project_event_chronicle','feedback_timeline','system_log_timeline','skill_release_timeline','release_rollback_timeline'}:self._timeline()
        elif kind=='agent_org_tree':self._org()
        elif kind=='task_milestone_gantt':self._gantt()
        elif kind in {'workflow_dag','ingestion_pipeline','hypothesis_action_validation','recovery_state_machine'}:self._pipeline()
        elif kind=='rsi_closed_loop':self._rsi()
        elif kind=='code_four_domains':self._four_domains()
        elif kind in {'model_routing_graph','service_topology','device_sync_topology','connector_permission_graph'}:self._topology()
        elif kind in {'risk_issue_register','decision_tradeoff_matrix','champion_candidate_matrix','sandbox_test_matrix','permission_matrix','evaluation_lab'}:self._matrix()
        elif kind in {'run_trace_waterfall','live_run_console','skill_execution_metrics'}:self._waterfall()
        elif kind in {'project_portfolio','artifact_gallery','delivery_inbox','task_queue','project_command_center'}:self._portfolio()
        elif kind in {'evolution_tracks','skill_release_timeline'}:self._tracks()
        else:self._relationship()
        self.scene_model.setSceneRect(QRectF(0,0,*self._size))
        self.fitInView(self.scene_model.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def _heading(self,label,subtitle=''):
        self._text(25,14,label,13,'#1B5238',True)
        if subtitle:self._text(25,40,subtitle,9,'#7C9283')

    def _empty(self,text='权威数据未连接；此处不构造虚假业务记录'):
        self._text(65,300,text,13,'#849B8B')

    def _pattern(self):
        self._size=(1180,670)
        self._heading('重复行为模式聚类网络','图形结构依据 HTML 原型；记录节点仅为候选，关联关系待证据验证')
        centers=[(275,237),(835,237),(485,515),(960,515)]
        clusters=[('问题拆解','#5C9EBC','#EDF6F9'),('系统构建','#55B980','#F0F8F2'),('迭代优化','#9B83D1','#F6F2FA'),('经验沉淀','#E1A64E','#FCF7EE')]
        for i,((cx,cy),(name,color,pale)) in enumerate(zip(centers,clusters)):
            self._ellipse(cx-208,cy-166,416,310,pale,pale)
            self._text(cx-67,cy-180,name,15,color,True)
            rows=[(j,r) for j,r in enumerate(self.records[:20]) if j%4==i]
            if not rows:
                self._text(cx-94,cy-5,'待核验模式记录',10,'#93A69A')
            count=max(1,len(rows))
            locations=[]
            for n,(j,r) in enumerate(rows[:5]):
                ang=2*math.pi*n/max(4,count)-math.pi/2
                x=cx+115*math.cos(ang);y=cy+85*math.sin(ang)
                locations.append((x,y))
                self._ellipse(x-14,y-14,28,28,'#FFFFFF',color,j)
                self._ellipse(x-8,y-8,16,16,color,color,j)
                self._text(x-68,y+18,_title(r)[:12],8,'#637B6A',False,138)
            for n in range(len(locations)-1):
                self._line(*locations[n],*locations[n+1],color,1)
        self._line(380,295,697,332,'#AFCBBC',1,Qt.PenStyle.DashLine)
        self._line(600,520,784,488,'#AFCBBC',1,Qt.PenStyle.DashLine)

    def _relationship(self):
        self._size=(1120,630)
        self._heading('实体关系网络','只读候选记录与已连接权威记录；连线仅表示当前列表关联视图')
        if not self.records:
            self._empty()
            return
        cx,cy=548,320
        self._ellipse(cx-94,cy-65,188,130,'#E5F3E8','#B4D7C0')
        self._text(cx-75,cy-10,self.kind.replace('_',' ')[:21],10,'#246544',True,160)
        for i,r in enumerate(self.records[:18]):
            a=-math.pi/2+2*math.pi*i/max(1,min(18,len(self.records)))
            x=cx+370*math.cos(a);y=cy+218*math.sin(a)
            self._line(cx,cy,x,y,'#BEDAC7',1)
            self._node(x,y,_title(r),i,160,52,'#FFFFFF','#B7D4C0',str(r.get('_origin',''))[:16])

    def _timeline(self):
        self._size=(1180,620)
        self._heading('真实事件 / 历史候选时间轨迹','日期仅来自原始记录；缺少可核验时间不自动补齐')
        rows=self.records[:40]
        dated=[]
        for i,r in enumerate(rows):
            m=re.search(r'(19|20)\d{2}',_date(r))
            if m:dated.append((i,r,int(m.group(0))))
        if not dated:
            self._empty('没有可用的历史日期记录；空数据不等于事件未发生')
            return
        years=[x[2] for x in dated]
        lo,hi=min(years),max(years)
        if lo==hi:hi+=1
        lanes=['个人与教育','研究与项目','决策与反馈','知识与交付']
        for i,lbl in enumerate(lanes):
            y=120+i*112
            self._line(160,y,1125,y,'#D7E5DA',1)
            self._text(12,y-18,lbl,10,'#698575',True)
        for yr in range(lo,hi+1):
            x=172+(yr-lo)/(hi-lo)*925
            self._line(x,78,x,545,'#EDF2EE',1,Qt.PenStyle.DotLine)
            self._text(x-17,66,str(yr),9,'#748E7E')
        for j,(i,r,yr) in enumerate(dated[:30]):
            lane=0 if r.get('_entity_type') in ('person','experience') else 1 if r.get('_entity_type') in ('project','event','deliverable') else 2 if r.get('_entity_type') in ('decision','feedback','reflection') else 3
            y=120+lane*112
            x=172+(yr-lo)/(hi-lo)*925
            y+=(-1 if j%2 else 1)*12
            self._ellipse(x-7,y-7,14,14,'#55A97C','#FFFFFF',i)
            self._node(max(170,min(1020,x)),y+(31 if j%2==0 else -36),_title(r),i,155,37,'#FFFFFF','#D4E5D8')

    def _org(self):
        self._size=(1120,640)
        self._heading('AI 员工 · 同级组织树','员工是可配置专业角色；Skill/工具属于挂载能力，不是其组织下级')
        self._node(560,100,'实践任务 / 个人总控调度',None,290,65,'#DFF2E7','#A5CDB4')
        self._line(560,132,560,196)
        self._node(560,222,'任务编排与质量协调',None,290,62,'#F4F9F5','#C3DCCB')
        agents=[(j,r) for j,r in enumerate(self.records) if r.get('_entity_type')=='agent' and r.get('_origin')=='本机权威记录']
        if not agents:
            self._line(560,255,560,340)
            self._rect(210,342,700,93,'#F9FCFA','#DCECE1',10)
            self._text(250,368,'尚未连接真实 AgentRegistry',14,'#536D5C',True)
            self._text(250,397,'不使用原型角色充当已部署 AI 员工；可在权威注册表连接后显示。',10,'#849589')
            return
        n=min(7,len(agents));left=80;space=960/n
        self._line(560,253,560,330)
        self._line(left+space/2,330,left+(n-0.5)*space,330)
        for k,(i,r) in enumerate(agents[:n]):
            x=left+(k+.5)*space
            self._line(x,330,x,390)
            self._node(x,414,_title(r),i,min(164,space-18),60,'#FFFFFF','#B8D7C2',str(r.get('status','')))
        self._text(30,565,'点击专业员工查看授权、Skill 挂载与来源；未连接的信息显示为空。',9,'#778D7C')

    def _gantt(self):
        self._size=(1180,650)
        self._heading('任务依赖与里程碑甘特图','只显示具有权威开始/结束时间的任务，不制造虚假进度')
        rows=[(i,r) for i,r in enumerate(self.records) if r.get('_entity_type') in ('work_item','milestone')]
        if not rows:
            self._empty('项目任务/里程碑权威 Repository 尚未连接')
            return
        dated=[]
        for i,r in rows:
            a=re.search(r'(19|20)\d{2}-\d\d-\d\d',str(r.get('start_date') or ''))
            b=re.search(r'(19|20)\d{2}-\d\d-\d\d',str(r.get('end_date') or r.get('due_at') or ''))
            if a and b:dated.append((i,r,a.group(0),b.group(0)))
        if not dated:
            self._empty('有任务记录，但缺少可计算的起止日期；不绘制虚假甘特条')
            return
        from datetime import date
        ds=[date.fromisoformat(x) for _,_,a,b in dated for x in (a,b)]
        lo=min(ds);hi=max(ds);span=max(1,(hi-lo).days)
        for j,(i,r,a,b) in enumerate(dated[:12]):
            y=100+j*40
            self._text(20,y+6,_title(r)[:24],10,'#496C56',True,235)
            self._line(260,y+12,1120,y+12,'#EAF0EC',1)
            xa=260+(date.fromisoformat(a)-lo).days/span*850
            xb=260+(date.fromisoformat(b)-lo).days/span*850
            self._rect(xa,y-2,max(9,xb-xa),27,'#70BF8E','#5FAF7E',5,i)
        self._text(265,54,f'时间窗口：{lo} — {hi}',10,'#759284')

    def _pipeline(self):
        self._size=(1140,610)
        names={
            'workflow_dag':['任务输入','规划编排','工具选择','执行节点','质量检查','交付与回溯'],
            'ingestion_pipeline':['来源注册','安全扫描','格式解析','语义提取','质量审核','索引发布'],
            'hypothesis_action_validation':['提出假设','设计行动','执行观察','采集证据','独立验证'],
            'recovery_state_machine':['故障检测','隔离影响','定位根因','尝试修复','回归验证','发布恢复']
        }[self.kind]
        self._heading('流程与依赖画布','以下为流程阶段定义；并不表示后台已经执行')
        n=len(names);gap=16;cw=(1080-gap*(n-1))/n
        for i,name in enumerate(names):
            x=30+i*(cw+gap); y=205
            if i>0:self._line(x-16,y+65,x,y+65,'#95C9AA',2)
            self._rect(x,y,cw,128,'#F1F8F2' if i%2==0 else '#F5F8FC','#D4E7D9',10)
            self._text(x+11,y+20,f'{i+1:02d}',11,'#3B865D',True)
            self._text(x+11,y+56,name,12,'#32684A',True,cw-15)
            self._text(x+11,y+94,'未执行 / 待连接',8,'#879C8E')
        if self.records:self._text(40,410,f'关联来源候选：{len(self.records)} 条，点击右侧记录列表查看事实。',9,'#789081')

    def _rsi(self):
        self._size=(1120,640)
        stages=['观察','诊断','候选生成','独立评测','发布决策','监测恢复']
        self._heading('RSI 持续进化闭环','不是一次性通过测试：基于证据提出改进，独立验证后才允许发布')
        cx,cy=560,325
        self._ellipse(cx-125,cy-82,250,164,'#E5F4E9','#B1D8BE')
        self._text(cx-68,cy-14,'系统 RSI',21,'#247349',True)
        self._text(cx-88,cy+27,'按证据循环迭代',10,'#658E71')
        pts=[]
        for i,s in enumerate(stages):
            a=-math.pi/2+i*math.pi*2/6
            x=cx+355*math.cos(a);y=cy+242*math.sin(a)
            pts.append((x,y))
            self._node(x,y,s,None,145,63,'#F7FCF8','#BBDDC5')
        for i,(x,y) in enumerate(pts):
            nx,ny=pts[(i+1)%len(pts)]
            self._line(x,y,nx,ny,'#A5CEB2',2)
        self._text(30,590,'未接通 RSI 权威循环记录时，上方只表示流程契约，不显示虚假的进化成功。',9,'#84998B')

    def _four_domains(self):
        self._size=(1120,640)
        self._heading('CODE 人生管理 · 四域协同','同一事件和证据可跨域引用，避免重复记录')
        domains=[('C · Capture','捕捉经历 / 情境','#EAF4FD'),('O · Organize','分类整理 / 关联','#ECF7EF'),('D · Distill','提炼方法 / 反思','#F7F1FF'),('E · Express','行动实践 / 迁移','#FDF5E8')]
        for i,(name,sub,c) in enumerate(domains):
            x=64+(i%2)*516;y=112+(i//2)*214
            self._rect(x,y,454,168,c,'#D7E8DE',11)
            self._text(x+20,y+28,name,18,'#255B3D',True)
            self._text(x+20,y+80,sub,13,'#678376')
        self._line(510,195,580,195,'#9FCDB0',2)
        self._line(330,292,330,326,'#9FCDB0',2)
        self._line(870,292,870,326,'#9FCDB0',2)

    def _topology(self):
        self._size=(1120,610)
        if self.kind=='model_routing_graph':names=['本地模型 / GPU','模型路由与策略门','云端 API / 授权']
        elif self.kind=='device_sync_topology':names=['本机桌面','授权同步与冲突解决','其他设备 / 外部服务']
        elif self.kind=='connector_permission_graph':names=['工具与 MCP 注册','权限审核与作用域','执行日志 / 审计']
        else:names=['本机资源','系统服务与工作流','证据、状态与监控']
        self._heading('服务 / 资源关系拓扑','连接状态从真实权威记录读取；非真实部署图不表示服务已启动')
        for i,n in enumerate(names):
            x=188+i*370;y=290
            if i<2:self._line(x+97,y,x+273,y,'#9DCBB0',2)
            self._node(x,y,n,None,234,102,'#E8F6ED' if i==1 else '#F8FCF9','#BADCC3')
        if not self.records:self._text(295,475,'对应服务 / 连接器未连接；上图为系统结构定义。',12,'#8C9C92')
        else:self._text(300,475,f'当前读取来源记录：{len(self.records)} 条。',11,'#678778')

    def _matrix(self):
        self._size=(1120,600)
        headings={
            'risk_issue_register':['风险 / 问题','可能性','影响','负责人','处理状态'],
            'decision_tradeoff_matrix':['决策问题','候选方案','证据','取舍依据','状态'],
            'champion_candidate_matrix':['实验候选','Champion','Candidate','独立指标','质量门'],
            'sandbox_test_matrix':['Skill / 任务','权限检查','隔离环境','执行结果','审计证据'],
            'permission_matrix':['资源 / 主体','读取','写入','执行','审批'],
            'evaluation_lab':['评测对象','冻结数据','回归','Holdout','裁判完整性'],
        }[self.kind]
        self._heading('多维矩阵','表格中的空白或未连接不等于 PASS / 通过')
        for j,h in enumerate(headings):
            x=28+j*211
            self._rect(x,105,202,50,'#EAF4EC','#D5E9DC',5)
            self._text(x+9,119,h,11,'#416D51',True,188)
        if not self.records:
            self._text(40,225,'未连接权威矩阵记录，拒绝生成虚假评估结果。',13,'#8B9A90')
            return
        for i,r in enumerate(self.records[:10]):
            y=166+i*37
            self._rect(28,y,1048,32,'#FFFFFF' if i%2 else '#F9FCFA','#E8EFE9',3,i)
            self._text(38,y+6,_title(r)[:39],10,'#426750')
            self._text(910,y+7,str(r.get('status','NOT_VERIFIED'))[:17],9,'#879D8E')

    def _waterfall(self):
        self._size=(1120,610)
        self._heading('执行与时间瀑布图','仅根据已有来源记录展示，不把聊天轨迹冒充工具调用')
        items=[(i,r) for i,r in enumerate(self.records) if r.get('_entity_type') in ('workflow_run','evaluation','feedback')]
        if not items:
            self._empty('真实执行轨迹 / 时延统计尚未连接')
            return
        for k,(i,r) in enumerate(items[:12]):
            y=95+k*39
            self._text(26,y,_title(r)[:31],9,'#58745E',True,265)
            self._line(296,y+13,1070,y+13,'#EBF1ED',1)
            dur=r.get('duration_ms') or r.get('latency_ms')
            if isinstance(dur,(int,float)) and dur>=0:
                end=min(735,75+math.log1p(dur)*50)
                self._rect(300,y+5,end,16,'#7AC19A','#64B181',4,i)
            else:
                self._text(310,y+2,'时长未知',9,'#9DAA9D')

    def _portfolio(self):
        self._size=(1120,620)
        self._heading('项目 / 产物 / 任务组合','记录仅来自来源快照或已连接数据表')
        if not self.records:
            self._empty('没有可以核验的对象；不生成示例项目、任务或交付物')
            return
        cols=3
        for i,r in enumerate(self.records[:12]):
            x=25+(i%cols)*365;y=90+(i//cols)*126
            self._rect(x,y,347,110,'#FFFFFF','#D9EADF',9,i)
            self._text(x+15,y+15,_title(r)[:39],12,'#22573E',True,314)
            self._text(x+15,y+57,str(r.get('status','NOT_VERIFIED'))+' · '+str(r.get('_entity_type','记录')),9,'#7C9485',False,320)
            self._text(x+15,y+80,str(r.get('source_ref','来源待关联'))[:41],8,'#90A598')

    def _tracks(self):
        self._size=(1120,615)
        self._heading('多轨能力与进化记录','每一轨由同源记录组成，不把不同域的候选混为已完成版本')
        lanes=['数据/证据','Skill 与工具','模型与算法','工作流','系统 RSI']
        for k,l in enumerate(lanes):
            y=110+k*93
            self._text(30,y-5,l,10,'#62856F',True)
            self._line(160,y,1070,y,'#CFE4D5',2)
            subset=[(i,r) for i,r in enumerate(self.records) if i%len(lanes)==k][:4]
            for j,(i,r) in enumerate(subset):
                x=230+j*205
                self._node(x,y,_title(r),i,170,47)
        if not self.records:self._empty()
