"""Native PySide6 renderers for the 14 Growth & Experience sub-pages.

Presentation only: widgets read structured records from the existing workspace
provider. No HTML, web view, generated image, fake metric, database or model call.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable
import math

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from app.desktop.desktop_v2_widgets import GrowthFlywheelWidget

BG = "#F7F8F3"
CARD = "#FFFFFF"
INK = "#18382D"
MUTED = "#718278"
GREEN = "#087A55"
GREEN_2 = "#22A879"
BORDER = "#E2EAE3"
MINT = "#EAF5EE"
BLUE = "#EAF3F8"
PURPLE = "#F1ECFA"
AMBER = "#FBF2E5"
RED = "#FCEDEC"


def _text(value: Any, limit: int = 220) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return str(value)[:limit]
    return str(value).strip()[:limit]


def _first(record: Any, keys: Iterable[str], default: str = "") -> str:
    if not isinstance(record, dict):
        return default
    for key in keys:
        value = record.get(key)
        if value not in (None, "", [], {}):
            return _text(value)
    return default


def _date(record: Any) -> str:
    # Timeline position must use event time, never import/record creation time.
    return _first(record, ("occurred_at", "event_date", "event_time", "date", "start_date", "started_at"), "发生时间待核验")


def _parse_event_date(record: Any):
    raw = _first(record, ("occurred_at", "event_date", "event_time", "date", "start_date", "started_at"), "")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except Exception:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except Exception:
            return None


def _card(title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("gmNativeCard")
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 13, 15, 14)
    layout.setSpacing(9)
    heading = QLabel(title)
    heading.setObjectName("gmNativeCardTitle")
    layout.addWidget(heading)
    if subtitle:
        desc = QLabel(subtitle)
        desc.setObjectName("gmNativeMuted")
        desc.setWordWrap(True)
        layout.addWidget(desc)
    body = QVBoxLayout()
    body.setSpacing(8)
    layout.addLayout(body, 1)
    return frame, body


def _page(route: str, title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout]:
    host = QWidget()
    host.setObjectName(f"gmNativePage_{route}")
    root = QVBoxLayout(host)
    root.setContentsMargins(12, 12, 12, 16)
    root.setSpacing(12)
    head = QHBoxLayout()
    title_box = QVBoxLayout()
    title_label = QLabel(title)
    title_label.setObjectName("gmNativePageTitle")
    detail = QLabel(subtitle)
    detail.setObjectName("gmNativeMuted")
    detail.setWordWrap(True)
    title_box.addWidget(title_label)
    title_box.addWidget(detail)
    head.addLayout(title_box, 1)
    state = QLabel("只读视图 · 不生成演示数据")
    state.setObjectName("gmNativeState")
    head.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
    root.addLayout(head)
    return host, root


def _scroll(host: QWidget) -> QWidget:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setObjectName("gmNativeScroll")
    area.setWidget(host)
    return area


def _empty(title: str, detail: str) -> QFrame:
    frame = QFrame()
    frame.setObjectName("gmNativeEmpty")
    box = QVBoxLayout(frame)
    box.setContentsMargins(14, 18, 14, 18)
    label = QLabel(title)
    label.setObjectName("gmNativeEmptyTitle")
    body = QLabel(detail)
    body.setObjectName("gmNativeMuted")
    body.setWordWrap(True)
    box.addWidget(label)
    box.addWidget(body)
    box.addStretch(1)
    return frame


def _stat(title: str, value: str, note: str = "") -> QFrame:
    frame = QFrame()
    frame.setObjectName("gmNativeStat")
    box = QVBoxLayout(frame)
    box.setContentsMargins(12, 10, 12, 10)
    box.setSpacing(3)
    name = QLabel(title); name.setObjectName("gmNativeMuted")
    val = QLabel(value); val.setObjectName("gmNativeStatValue")
    box.addWidget(name); box.addWidget(val)
    if note:
        hint = QLabel(note); hint.setObjectName("gmNativeMuted"); hint.setWordWrap(True)
        box.addWidget(hint)
    return frame


class NativeRecordPanel(QFrame):
    """Native list/detail panel; refreshable by GrowthExperienceWorkspace."""
    def __init__(self, title: str, empty_detail: str, keys: tuple[str, ...] = (), parent=None):
        super().__init__(parent)
        self.setObjectName("gmNativeRecordPanel")
        self._empty_detail = empty_detail or "当前来源没有可展示的结构化记录。"
        self._records: list[Any] = []
        self._keys = keys
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.list = QListWidget()
        self.list.setObjectName("gmNativeRecordList")
        self.list.setMinimumWidth(210)
        self.list.setMaximumWidth(360)
        self.detail_host = QFrame()
        self.detail_host.setObjectName("gmNativeDetailHost")
        self.detail_layout = QVBoxLayout(self.detail_host)
        self.detail_layout.setContentsMargins(14, 12, 14, 12)
        self.detail_layout.setSpacing(8)
        self.detail_title = QLabel(title)
        self.detail_title.setObjectName("gmNativeDetailTitle")
        self.detail_subtitle = QLabel(self._empty_detail)
        self.detail_subtitle.setObjectName("gmNativeMuted")
        self.detail_subtitle.setWordWrap(True)
        self.detail_layout.addWidget(self.detail_title)
        self.detail_layout.addWidget(self.detail_subtitle)
        self.detail_layout.addStretch(1)
        row.addWidget(self.list, 1)
        row.addWidget(self.detail_host, 2)
        self.list.currentRowChanged.connect(self._show_row)

    @property
    def _records_view(self):
        return self._records

    def set_records(self, records: Iterable[Any]) -> None:
        self._records = list(records or [])
        self.list.clear()
        if not self._records:
            self.list.addItem(QListWidgetItem("暂无记录"))
            self.list.setEnabled(False)
            self._render_empty()
            return
        self.list.setEnabled(True)
        for i, record in enumerate(self._records):
            label = _first(record, ("title", "name", "label", "event", "question", "goal", "method", "summary"), f"记录 {i + 1:02d}")
            meta = _first(record, ("status", "stage", "category", "type"), "")
            item = QListWidgetItem(f"{label}" + (f"   ·   {meta}" if meta else ""))
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def show_record(self, record: Any) -> None:
        self.set_records([record])

    def _clear_detail(self):
        while self.detail_layout.count():
            item = self.detail_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _render_empty(self):
        self._clear_detail()
        title = QLabel("尚无可展示记录")
        title.setObjectName("gmNativeDetailTitle")
        body = QLabel(self._empty_detail)
        body.setObjectName("gmNativeMuted")
        body.setWordWrap(True)
        self.detail_layout.addWidget(title)
        self.detail_layout.addWidget(body)
        self.detail_layout.addStretch(1)

    def _show_row(self, row: int):
        if not (0 <= row < len(self._records)):
            return
        record = self._records[row]
        self._clear_detail()
        title = QLabel(_first(record, ("title", "name", "label", "event", "question", "goal", "method", "summary"), f"记录 {row + 1}"))
        title.setObjectName("gmNativeDetailTitle")
        self.detail_layout.addWidget(title)
        meta = QLabel("  ·  ".join(x for x in (
            _first(record, ("status", "state", "stage")),
            _first(record, ("category", "type", "kind")),
            _date(record),
        ) if x))
        meta.setObjectName("gmNativeMuted")
        self.detail_layout.addWidget(meta)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        fields = (
            ("角色/职责", ("role", "responsibilities", "duties", "collaborators", "tools")),
            ("内容", ("content", "description", "summary", "detail", "observation")),
            ("预期", ("expected", "expected_result", "expected_outcome")),
            ("实际", ("actual", "actual_result", "actual_outcome")),
            ("差异", ("difference", "gap", "deviation")),
            ("目标", ("goal", "objective")),
            ("结果", ("result", "outcome", "achievement")),
            ("证据/来源", ("evidence", "source", "source_ref", "evidence_ref", "source_id", "original_path", "page", "line")),
            ("原因/判断", ("cause", "reason", "judgement", "analysis")),
            ("反例/反证", ("counterexample", "counter_evidence", "counterevidence", "limitations")),
            ("修复/调整", ("fix", "repair", "correction", "adjustment")),
            ("验证状态", ("verification", "regression_result", "validation", "confidence_status", "review_status")),
            ("下一步", ("next_action", "next_step", "action")),
        )
        shown = 0
        if isinstance(record, dict):
            for label, keys in fields:
                value = _first(record, keys)
                if value:
                    key_label = QLabel(label); key_label.setObjectName("gmNativeFieldLabel")
                    value_label = QLabel(value); value_label.setObjectName("gmNativeFieldValue"); value_label.setWordWrap(True)
                    form.addRow(key_label, value_label)
                    shown += 1
        if shown:
            self.detail_layout.addLayout(form)
        else:
            body = QLabel(_text(record, 1200) or "记录未提供可识别的详情字段。")
            body.setObjectName("gmNativeMuted"); body.setWordWrap(True)
            self.detail_layout.addWidget(body)
        self.detail_layout.addStretch(1)


class NativeTimeline(QWidget):
    record_selected = Signal(object)
    PERIOD_TOKENS = {
        "每日": ("daily", "day", "每日", "日反思"),
        "每周": ("weekly", "week", "每周", "周反思"),
        "每月": ("monthly", "month", "每月", "月反思"),
        "阶段": ("phase", "stage", "阶段", "milestone"),
    }

    def __init__(self, empty_text: str, parent=None):
        super().__init__(parent)
        self._all_records: list[Any] = []
        self._records: list[Any] = []
        self._period_filter = "全部"
        self.empty_text = empty_text
        self.setMinimumHeight(260)
        self.setObjectName("gmNativeTimeline")

    def set_records(self, records):
        self._all_records = list(records or [])
        self._apply_filter()

    def set_period_filter(self, value: str):
        self._period_filter = value or "全部"
        self._apply_filter()

    def _apply_filter(self):
        if self._period_filter == "全部" or self._period_filter == "全部年份":
            self._records = list(self._all_records)
        elif self._period_filter in ("近一年", "近三年"):
            from datetime import date, timedelta
            days = 365 if self._period_filter == "近一年" else 365 * 3
            cutoff = date.today() - timedelta(days=days)
            self._records = [rec for rec in self._all_records if (_parse_event_date(rec) is not None and _parse_event_date(rec) >= cutoff)]
        elif self._period_filter == "待核验时间":
            self._records = [rec for rec in self._all_records if _parse_event_date(rec) is None]
        else:
            tokens = self.PERIOD_TOKENS.get(self._period_filter, ())
            self._records = [
                rec for rec in self._all_records
                if isinstance(rec, dict) and any(
                    token.casefold() in " ".join(
                        str(rec.get(key, "")) for key in
                        ("reflection_type", "period", "type", "frequency")
                    ).casefold()
                    for token in tokens
                )
            ]
        self.setMinimumHeight(max(260, 62 * min(len(self._records), 30) + 28))
        self.update()

    def mousePressEvent(self, event):
        if not self._records:
            return
        r = self.rect().adjusted(12, 10, -12, -10)
        step = max(58, min(96, (r.height() - 26) / max(1, min(len(self._records), 30))))
        index = round((event.position().y() - 28) / step)
        if 0 <= index < min(len(self._records), 30):
            self.record_selected.emit(self._records[index])
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(12, 10, -12, -10)
        if not self._records:
            p.setPen(QColor(MUTED)); p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.empty_text)
            return
        x = 112
        p.setPen(QPen(QColor("#C8DED0"), 2)); p.drawLine(x, 22, x, r.height() - 10)
        count = len(self._records)
        step = max(58, min(96, (r.height() - 26) / max(1, count)))
        for i, rec in enumerate(self._records[:30]):
            y = 28 + i * step
            p.setPen(QColor(MUTED)); p.setFont(QFont("Microsoft YaHei UI", 8))
            p.drawText(QRectF(0, y - 11, 94, 22), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, _date(rec)[:18])
            p.setPen(QPen(QColor(GREEN_2), 2)); p.setBrush(QColor("#FFFFFF")); p.drawEllipse(QPointF(x, y), 6, 6)
            p.setPen(QPen(QColor(BORDER), 1)); p.setBrush(QColor(CARD)); p.drawRoundedRect(QRectF(132, y - 23, max(160, r.width() - 145), 48), 8, 8)
            title = _first(rec, ("title", "name", "event", "label", "summary"), "未命名事件")
            detail = _first(rec, ("summary", "description", "result", "content"), "")
            p.setPen(QColor(INK)); p.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.DemiBold))
            p.drawText(QRectF(146, y - 17, r.width() - 170, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title[:70])
            p.setPen(QColor(MUTED)); p.setFont(QFont("Microsoft YaHei UI", 8))
            p.drawText(QRectF(146, y + 1, r.width() - 170, 17), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, detail[:90])
        p.end()


class NativeRadar(QWidget):
    AXES = ("兴趣", "能力", "结果价值", "能量", "迁移性")
    VALUE_KEYS = (
        ("interest_norm", "interest_score_norm"),
        ("ability_norm", "ability_score_norm"),
        ("value_norm", "result_value_norm"),
        ("energy_norm", "energy_score_norm"),
        ("transferability_norm", "transfer_norm"),
    )
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: list[float] = []
        self.setMinimumHeight(250)
    def set_values(self, values):
        self.values = [max(0.0, min(1.0, float(v))) for v in values[:5]] if values else []
        self.update()
    def set_records(self, records):
        values = []
        for keys in self.VALUE_KEYS:
            found = None
            for record in records or []:
                if not isinstance(record, dict):
                    continue
                for key in keys:
                    value = record.get(key)
                    if isinstance(value, (int, float)) and 0.0 <= float(value) <= 1.0:
                        found = float(value)
                        break
                if found is not None:
                    break
            if found is None:
                self.set_values([])
                return
            values.append(found)
        self.set_values(values)
    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height(); cx, cy = w/2, h/2; radius = min(w*.28, h*.32, 92)
        angles = [-math.pi/2 + i*2*math.pi/5 for i in range(5)]
        for level in (0.25, 0.5, 0.75, 1.0):
            pts = [QPointF(cx+radius*level*math.cos(a), cy+radius*level*math.sin(a)) for a in angles]
            p.setPen(QPen(QColor(BORDER), 1)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPolygon(QPolygonF(pts))
        for a, label in zip(angles, self.AXES):
            end = QPointF(cx+radius*math.cos(a), cy+radius*math.sin(a))
            p.setPen(QPen(QColor("#B7CFC0"), 1)); p.drawLine(QPointF(cx,cy), end)
            p.setPen(QColor(MUTED)); p.setFont(QFont("Microsoft YaHei UI", 8))
            tx, ty = cx+(radius+20)*math.cos(a), cy+(radius+20)*math.sin(a)
            p.drawText(QRectF(tx-42, ty-10, 84, 20), Qt.AlignmentFlag.AlignCenter, label)
        if len(self.values) == 5:
            pts = [QPointF(cx+radius*v*math.cos(a), cy+radius*v*math.sin(a)) for a,v in zip(angles,self.values)]
            p.setPen(QPen(QColor(GREEN), 2)); p.setBrush(QColor(34,168,121,55)); p.drawPolygon(QPolygonF(pts))
        else:
            p.setPen(QColor(MUTED)); p.setFont(QFont("Microsoft YaHei UI", 8))
            p.drawText(QRectF(cx-radius, cy-12, radius*2, 24), Qt.AlignmentFlag.AlignCenter, "暂无经过验证的量化评分")
        p.end()


class NativeGoalTree(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self.items=[]; self.setMinimumHeight(240)
    def set_records(self, records): self.items=list(records or []); self.update()
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r=self.rect().adjusted(12,12,-12,-12)
        linked = [item for item in self.items if isinstance(item, dict) and item.get("parent_id")]
        roots = [item for item in self.items if isinstance(item, dict) and not item.get("parent_id")]
        if not self.items or not linked or not roots:
            p.setPen(QColor(MUTED)); p.drawText(r,Qt.AlignmentFlag.AlignCenter,"尚无明确目标层级关系；接入 parent_id 后绘制真实目标树"); return
        root_item = roots[0]
        root=QRectF(r.center().x()-110,r.top()+5,220,38)
        p.setPen(QPen(QColor(GREEN),1.2)); p.setBrush(QColor(MINT)); p.drawRoundedRect(root,9,9)
        p.setPen(QColor(INK)); p.drawText(root,Qt.AlignmentFlag.AlignCenter,_first(root_item,("title","name","goal"),"长期目标")[:24])
        children=[item for item in linked if str(item.get("parent_id")) == str(root_item.get("id"))][:6]
        if not children:
            p.setPen(QColor(MUTED)); p.drawText(r.adjusted(0,60,0,0),Qt.AlignmentFlag.AlignCenter,"当前目标没有直接子节点"); return
        width=min(150,(r.width()-20)/len(children))
        for i,item in enumerate(children):
            x=r.left()+10+i*width+width/2
            start=QPointF(root.center().x(),root.bottom()); end=QPointF(x,r.top()+116)
            p.setPen(QPen(QColor("#B9D9C6"),1.5)); p.drawLine(start,end)
            box=QRectF(x-width*.43,r.top()+116,width*.86,62)
            p.setBrush(QColor(CARD)); p.setPen(QPen(QColor(BORDER),1)); p.drawRoundedRect(box,8,8)
            p.setPen(QColor(INK)); p.setFont(QFont("Microsoft YaHei UI",8,QFont.Weight.DemiBold))
            p.drawText(box.adjusted(5,5,-5,-5),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,_first(item,("title","name","objective","milestone"),"目标节点")[:32])
        p.end()


class NativeKanban(QWidget):
    COLUMNS=("待开始","进行中","已完成","待核验")
    def __init__(self, parent=None):
        super().__init__(parent); self._records=[]; self._lists={}
        grid=QGridLayout(self); grid.setContentsMargins(0,0,0,0); grid.setSpacing(10)
        for i,name in enumerate(self.COLUMNS):
            col=QFrame(); col.setObjectName("gmNativeKanbanColumn"); box=QVBoxLayout(col); box.setContentsMargins(9,9,9,9)
            label=QLabel(name); label.setObjectName("gmNativeColumnTitle"); listing=QListWidget(); listing.setObjectName("gmNativeKanbanList")
            box.addWidget(label); box.addWidget(listing,1); self._lists[name]=listing; grid.addWidget(col,0,i)
    def set_records(self,records):
        self._records=list(records or [])
        for name,listing in self._lists.items(): listing.clear()
        for rec in self._records:
            status=_first(rec,("status","state","stage","progress_status"),"").lower()
            if any(x in status for x in ("done","complete","completed","已完成","完成")): col="已完成"
            elif any(x in status for x in ("doing","progress","进行","active")): col="进行中"
            elif any(x in status for x in ("todo","planned","待开始","计划")): col="待开始"
            else: col="待核验"
            title=_first(rec,("title","name","action","task","summary"),"未命名行动")
            self._lists[col].addItem(QListWidgetItem(title))


class NativeMethodCards(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self._records=[]; self._selected=None
        root=QHBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)
        self.list=QListWidget(); self.list.setMinimumWidth(220); self.detail=QFrame(); self.detail.setObjectName("gmNativeDetailHost")
        self.detail_box=QVBoxLayout(self.detail); self.detail_box.setContentsMargins(14,12,14,12)
        root.addWidget(self.list,1); root.addWidget(self.detail,2); self.list.currentRowChanged.connect(self._show)
    def set_records(self,records):
        self._records=list(records or []); self.list.clear()
        for i,r in enumerate(self._records): self.list.addItem(QListWidgetItem(_first(r,("title","name","method","label"),f"方法 {i+1}")))
        if self._records: self.list.setCurrentRow(0)
        else: self._render_empty()
    def _render_empty(self):
        while self.detail_box.count():
            it=self.detail_box.takeAt(0); w=it.widget()
            if w: w.deleteLater()
        label=QLabel("方法库尚无记录"); label.setObjectName("gmNativeDetailTitle"); self.detail_box.addWidget(label)
        body=QLabel("原始理论和方法继续归属于统一知识与数据中心；此处只展示已关联的个人实践方法。"); body.setObjectName("gmNativeMuted"); body.setWordWrap(True); self.detail_box.addWidget(body); self.detail_box.addStretch(1)
    def _show(self,row):
        if not 0<=row<len(self._records): return
        while self.detail_box.count():
            it=self.detail_box.takeAt(0); w=it.widget()
            if w: w.deleteLater()
        rec=self._records[row]; title=QLabel(_first(rec,("title","name","method"),"未命名方法")); title.setObjectName("gmNativeDetailTitle"); self.detail_box.addWidget(title)
        for label,keys in (("解决的问题",("problem","purpose","question")),("适用情境",("context","when_to_use","applicability")),("执行步骤",("steps","procedure","process")),("判断标准",("criteria","decision_rule","standard")),("失败条件",("failure_conditions","limitations","counterexamples")),("来源",("source","source_ref","evidence"))):
            value=_first(rec,keys)
            if value:
                h=QLabel(label); h.setObjectName("gmNativeFieldLabel"); v=QLabel(value); v.setObjectName("gmNativeFieldValue"); v.setWordWrap(True); self.detail_box.addWidget(h); self.detail_box.addWidget(v)
        self.detail_box.addStretch(1)


class NativeRelationshipGraph(QWidget):
    """Draw relationships only when records contain explicit related ids/names."""
    def __init__(self, parent=None):
        super().__init__(parent); self._records=[]; self.setMinimumHeight(250)
    def set_records(self, records): self._records=list(records or []); self.update()
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r=self.rect().adjusted(16,16,-16,-16)
        nodes=[]; links=[]
        for rec in self._records:
            if not isinstance(rec,dict): continue
            name=_first(rec,("title","name","label","pattern"),"")
            if not name: continue
            nodes.append(name)
            related=rec.get("related_to", rec.get("related_entities", rec.get("links", [])))
            if isinstance(related,(list,tuple)):
                for target in related:
                    target_name=_text(target.get("name",target.get("id",""))) if isinstance(target,dict) else _text(target)
                    if target_name: links.append((name,target_name))
        nodes=list(dict.fromkeys(nodes + [b for _,b in links]))
        if not nodes or not links:
            p.setPen(QColor(MUTED)); p.drawText(r,Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,"尚无明确关系边；来源记录提供 related_to / links 后绘制关系网络")
            return
        cx,cy=r.center().x(),r.center().y(); radius=min(r.width()*.34,r.height()*.34,105)
        positions={name:QPointF(cx+radius*math.cos(-math.pi/2+i*2*math.pi/len(nodes)),cy+radius*math.sin(-math.pi/2+i*2*math.pi/len(nodes))) for i,name in enumerate(nodes)}
        p.setPen(QPen(QColor("#B8DCC5"),1.5))
        for a,b in links:
            if a in positions and b in positions: p.drawLine(positions[a],positions[b])
        for i,name in enumerate(nodes):
            pt=positions[name]; rect=QRectF(pt.x()-47,pt.y()-18,94,36)
            p.setPen(QPen(QColor("#CDE3D3"),1)); p.setBrush(QColor(MINT if i%2==0 else BLUE)); p.drawRoundedRect(rect,9,9)
            p.setPen(QColor(INK)); p.setFont(QFont("Microsoft YaHei UI",8,QFont.Weight.DemiBold)); p.drawText(rect,Qt.AlignmentFlag.AlignCenter,name[:16])
        p.end()


class NativeExperimentComparison(QWidget):
    """Compare real baseline/candidate measurements when both are present."""
    def __init__(self,parent=None): super().__init__(parent); self.items=[]; self.setMinimumHeight(210)
    def set_records(self,records):
        parsed=[]
        for rec in records or []:
            if not isinstance(rec,dict): continue
            name=_first(rec,("metric_name","metric","name","title"),"")
            base=next((rec.get(k) for k in ("baseline","baseline_score","baseline_value") if isinstance(rec.get(k),(int,float))),None)
            cand=next((rec.get(k) for k in ("candidate","candidate_score","candidate_value") if isinstance(rec.get(k),(int,float))),None)
            if name and base is not None and cand is not None: parsed.append((name,float(base),float(cand)))
        self.items=parsed[:8]; self.update()
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r=self.rect().adjusted(12,12,-12,-12)
        if not self.items:
            p.setPen(QColor(MUTED)); p.drawText(r,Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,"尚无同时包含 baseline 与 candidate 的真实实验指标")
            return
        maxv=max(max(a,b) for _,a,b in self.items) or 1.0; rowh=max(28,min(40,r.height()/len(self.items)))
        for i,(name,base,cand) in enumerate(self.items):
            y=r.top()+i*rowh
            p.setPen(QColor(INK)); p.setFont(QFont("Microsoft YaHei UI",8)); p.drawText(QRectF(r.left(),y,110,rowh),Qt.AlignmentFlag.AlignVCenter,name[:16])
            x=r.left()+116; width=max(60,r.width()-220)
            for j,(val,color) in enumerate(((base,QColor("#9BAAA0")),(cand,QColor(GREEN_2)))):
                yy=y+4+j*12; bar=QRectF(x,yy,width*max(0,min(1,val/maxv)),8)
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(color); p.drawRoundedRect(bar,4,4)
            p.setPen(QColor(MUTED)); p.drawText(QRectF(x+width+8,y,78,rowh),Qt.AlignmentFlag.AlignVCenter,f"{base:g} / {cand:g}")
        p.end()


class NativeEvidencePairView(QWidget):
    """Side-by-side support and counter-evidence view for one selected hypothesis."""
    def __init__(self,parent=None):
        super().__init__(parent); self._records=[]
        root=QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(7)
        self.selector=QComboBox(); self.selector.currentIndexChanged.connect(self._render)
        root.addWidget(self.selector)
        cols=QHBoxLayout(); cols.setSpacing(8)
        self.support=QListWidget(); self.support.setObjectName("gmNativeEvidenceList")
        self.counter=QListWidget(); self.counter.setObjectName("gmNativeEvidenceList")
        for title,listing in (("支持证据",self.support),("反例 / 反证",self.counter)):
            card=QFrame(); card.setObjectName("gmNativeEvidenceCard"); box=QVBoxLayout(card); box.setContentsMargins(9,9,9,9)
            label=QLabel(title); label.setObjectName("gmNativeColumnTitle"); box.addWidget(label); box.addWidget(listing,1); cols.addWidget(card,1)
        root.addLayout(cols,1)
        self.status=QLabel("尚无可核验的证据对"); self.status.setObjectName("gmNativeMuted"); root.addWidget(self.status)
    def set_records(self,records):
        self._records=list(records or []); self.selector.blockSignals(True); self.selector.clear()
        for i,rec in enumerate(self._records):
            self.selector.addItem(_first(rec,("title","name","label","pattern"),f"记录 {i+1}"),i)
        self.selector.blockSignals(False)
        self._render()
    def _items(self, value):
        if value in (None, "", [], {}): return []
        if isinstance(value,(list,tuple)):
            result=[]
            for item in value:
                result.append(_first(item,("title","name","label","summary","content"),_text(item)))
            return [x for x in result if x]
        return [_text(value)]
    def _render(self,*_):
        self.support.clear(); self.counter.clear()
        index=self.selector.currentData()
        if index is None or not (0<=int(index)<len(self._records)):
            self.status.setText("尚无可核验的证据对")
            return
        rec=self._records[int(index)]
        if not isinstance(rec,dict):
            self.status.setText("该记录没有结构化证据字段")
            return
        support=[]; counter=[]
        for key in ("supporting_evidence","supporting_cases","evidence","evidence_refs","support"):
            support.extend(self._items(rec.get(key)))
        for key in ("counterexamples","counter_evidence","counterevidence","limitations","failure_conditions"):
            counter.extend(self._items(rec.get(key)))
        for item in dict.fromkeys(support): self.support.addItem(QListWidgetItem(item))
        for item in dict.fromkeys(counter): self.counter.addItem(QListWidgetItem(item))
        confidence=_first(rec,("confidence_status","confidence","verification_status","review_status"),"可信状态待核验")
        self.status.setText(f"状态：{confidence}   ·   支持证据 {len(set(support))} 条   ·   反例/反证 {len(set(counter))} 条")
        if not support: self.support.addItem(QListWidgetItem("尚无支持证据"))
        if not counter: self.counter.addItem(QListWidgetItem("尚无反例 / 反证"))


class NativeCodeLifeModel(QWidget):
    """Four-dimension CODE life-management model from the product contract."""
    ITEMS=(
        ("认知与知识", "信息、理解、经验", "#D9F1E2"),
        ("目标管理", "方向、关键结果", "#DDEFF7"),
        ("时间管理", "规划、投入、复盘", "#F5E7D4"),
        ("能量管理", "精力、负荷、恢复", "#EAE2F7"),
    )
    def __init__(self,parent=None): super().__init__(parent); self.setMinimumHeight(280)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); w,h=self.width(),self.height(); cx,cy=w/2,h/2; rad=min(w*.19,h*.23,82)
        offsets=[(-rad*.52,-rad*.52),(rad*.52,-rad*.52),(-rad*.52,rad*.52),(rad*.52,rad*.52)]
        for (title,detail,color),(ox,oy) in zip(self.ITEMS,offsets):
            center=QPointF(cx+ox,cy+oy); p.setPen(QPen(QColor("#BFD8C8"),1)); p.setBrush(QColor(color)); p.drawEllipse(center,rad*.72,rad*.72)
            p.setPen(QColor(INK)); p.setFont(QFont("Microsoft YaHei UI",9,QFont.Weight.DemiBold)); p.drawText(QRectF(center.x()-58,center.y()-12,116,20),Qt.AlignmentFlag.AlignCenter,title)
            p.setPen(QColor(MUTED)); p.setFont(QFont("Microsoft YaHei UI",7)); p.drawText(QRectF(center.x()-62,center.y()+8,124,18),Qt.AlignmentFlag.AlignCenter,detail)
        p.setPen(QPen(QColor("#FFFFFF"),2)); p.setBrush(QColor(GREEN)); p.drawEllipse(QPointF(cx,cy),rad*.48,rad*.48)
        p.setPen(QColor("#FFFFFF")); p.setFont(QFont("Microsoft YaHei UI",10,QFont.Weight.Bold)); p.drawText(QRectF(cx-rad*.46,cy-14,rad*.92,28),Qt.AlignmentFlag.AlignCenter,"CODE")
        p.end()


def _bind(workspace, route, widget, keys=None):
    workspace._register_browser(route, widget, keys)
    return widget


def build_native_growth_page(workspace, route: str) -> QWidget:
    """Build one of the 14 individually composed native Qt sub-pages."""
    titles = {p["id"]: (p["title"], p["description"]) for p in __import__("app.desktop.growth_experience_workspace", fromlist=["GROWTH_PAGES"]).GROWTH_PAGES}
    title, subtitle = titles.get(route, ("成长与经验", "个人经历、证据、目标与反思"))
    host, root = _page(route, title, subtitle)

    if route == "growth_overview":
        top=QGridLayout(); top.setSpacing(10)
        fly,fb=_card("个人成长飞轮","认识自己 → 提炼经验 → 发现优势 → 规划行动 → 沉淀复利")
        fb.addWidget(GrowthFlywheelWidget(),1)
        indicators,ib=_card("成长关键指标","只显示结构化来源中的实际记录数量")
        statgrid=QGridLayout(); statgrid.setSpacing(8)
        for i,(key,label) in enumerate((("life_timeline","人生经历"),("history_evidence","历史证据"),("strength_evidence","优势线索"),("growth_experiments","成长实验"))):
            value=QLabel("待接入"); value.setObjectName("gmNativeStatValue"); workspace._stat_values[key]=value
            card=_stat(label,"待接入","来自真实记录"); card.findChild(QLabel,"gmNativeStatValue").setText("待接入")
            # Bind the count label for refresh without inventing values.
            workspace._stat_values[key]=card.findChild(QLabel,"gmNativeStatValue")
            statgrid.addWidget(card,i//2,i%2)
        ib.addLayout(statgrid); top.addWidget(fly,0,0,2,1); top.addWidget(indicators,0,1,1,1)
        leads,lb=_card("成长线索与下一步","候选判断必须关联原始经历、支持证据和反例")
        lb.addWidget(_empty("尚无已验证成长线索","读取个人档案与经历后，在这里展示待验证优势、证据缺口和下一项行动。"))
        top.addWidget(leads,1,1); top.setColumnStretch(0,2); top.setColumnStretch(1,1); root.addLayout(top,2)
        timeline,tlb=_card("最近成长事件","按真实发生时间排列，不把导入时间当作事件时间")
        tlb.addWidget(_bind(workspace,route,NativeTimeline("尚无可展示的成长事件"),("experiences","life_events","personal_timeline","timeline")),1)
        root.addWidget(timeline,2)

    elif route == "personal_profile":
        sections=(
            ("身份与背景",("profile","identity","background")),
            ("兴趣与价值观",("interests","values","motivations")),
            ("工作偏好与约束",("preferences","constraints","work_preferences")),
            ("能力与技能",("skills","capabilities","competencies")),
            ("目标与方向",("goals","directions","aspirations")),
            ("来源与可信状态",("sources","provenance","confidence","verification")),
        )
        grid=QGridLayout(); grid.setSpacing(10)
        for i,(name,keys) in enumerate(sections):
            card,box=_card(name,"明确表达、来源事实与模型推断分开记录")
            panel=_bind(workspace,route,NativeRecordPanel(name,"该档案分区尚无结构化记录。",keys),keys)
            box.addWidget(panel,1); grid.addWidget(card,i//2,i%2)
        root.addLayout(grid,1)

    elif route == "life_timeline":
        # The chat discussion trajectory is a different data class from the
        # authoritative real-world life-event timeline. Keep both views.
        from PySide6.QtWidgets import QTabWidget
        from app.desktop.chat_trajectory_panel import ChatTrajectoryPanel
        from app.desktop.data import ROOT
        tabs = QTabWidget()
        tabs.setObjectName("gmLifeTimelineModes")
        chat_panel = ChatTrajectoryPanel(ROOT)
        workspace._chat_trajectory_panel = chat_panel
        tabs.addTab(chat_panel, "聊天与实践轨迹")
        life_host = QWidget()
        life_root = QVBoxLayout(life_host)
        life_root.setContentsMargins(2, 8, 2, 8)
        filters=QHBoxLayout(); filters.addWidget(QLabel("时间范围")); period=QComboBox(); period.addItems(("全部年份","近一年","近三年","待核验时间")); filters.addWidget(period); filters.addStretch(1); life_root.addLayout(filters)
        card,box=_card("人生事件时间轴","发生时间、记录时间和导入时间分别保留；缺少发生时间的记录进入待核验区")
        timeline=_bind(workspace,route,NativeTimeline("尚无结构化人生事件；接入经历记录后自动绘制时间轴。"))
        period.currentTextChanged.connect(timeline.set_period_filter)
        box.addWidget(timeline,1)
        detail,db=_card("事件详情","点击时间轴节点查看原始记录与来源字段")
        detail_panel=_bind(workspace,route,NativeRecordPanel("事件详情","选择一个真实事件查看详情。"))
        timeline.record_selected.connect(detail_panel.show_record)
        db.addWidget(detail_panel,1)
        row=QHBoxLayout(); row.addWidget(card,2); row.addWidget(detail,1); life_root.addLayout(row,1)
        tabs.addTab(life_host, "现实人生事件（权威来源）")
        root.addWidget(tabs, 1)

    elif route == "work_experience":
        career,cb=_card("职业阶段路径","按真实履历日期展示阶段、岗位变化和工作成果")
        timeline=_bind(workspace,route,NativeTimeline("尚无工作经历记录；不会生成虚构的任职时间。"),("work_experiences","jobs","roles","work_history","career"))
        cb.addWidget(timeline,1)
        detail,db=_card("岗位职责与成果","选择真实履历记录后展示职责、协作对象、工具和可验证成果")
        browser=_bind(workspace,route,NativeRecordPanel("岗位详情","等待工作经历来源。"),("work_experiences","jobs","roles","work_history","career"))
        timeline.record_selected.connect(browser.show_record)
        db.addWidget(browser,1)
        row=QHBoxLayout(); row.addWidget(career,1); row.addWidget(detail,1); root.addLayout(row,1)

    elif route == "history_evidence":
        grid=QGridLayout(); grid.setSpacing(10)
        sources=(("个人原始记录",("personal_records","notes","captures"),MINT),("项目真实事件",("project_events","project_actions"),BLUE),("外部反馈",("external_feedback","reviews","mentor_comments"),PURPLE),("客观成果",("deliverables","artifacts","outcomes"),AMBER))
        for i,(name,keys,color) in enumerate(sources):
            card,box=_card(name,"保留来源定位和原始记录关系")
            panel=_bind(workspace,route,NativeRecordPanel(name,"当前来源没有可展示的证据。",keys),keys)
            box.addWidget(panel,1); grid.addWidget(card,i//2,i%2)
        root.addLayout(grid,1)
        note=QLabel("证据规则：原始来源优先；模型归纳必须保留来源、置信状态和反例。")
        note.setObjectName("gmNativeMuted"); root.addWidget(note)

    elif route == "repeated_patterns":
        left,lb=_card("重复模式候选","必须由多个独立经历支持，不能从单个案例直接推断")
        panel=_bind(workspace,route,NativeRecordPanel("模式详情","尚无重复模式候选。",("patterns","repeated_patterns","behavior_patterns","clusters")))
        lb.addWidget(panel,1)
        right,rb=_card("模式关系与证据","只绘制显式关系，并并列展示支持案例与反例")
        graph=_bind(workspace,route,NativeRelationshipGraph(),("patterns","repeated_patterns","behavior_patterns","clusters"))
        pair=_bind(workspace,route,NativeEvidencePairView(),("patterns","repeated_patterns","behavior_patterns","clusters"))
        rb.addWidget(graph,1); rb.addWidget(pair,1)
        row=QHBoxLayout(); row.addWidget(left,2); row.addWidget(right,1); root.addLayout(row,1)

    elif route == "strength_evidence":
        left,lb=_card("优势假设清单","每项优势均需有独立经历、可观察结果和时间跨度")
        panel=_bind(workspace,route,NativeRecordPanel("优势详情","尚无优势假设。",("strengths","capabilities","ability_hypotheses","strength_evidence")))
        lb.addWidget(panel,1)
        right,rb=_card("能力观察雷达","兴趣、能力、结果价值、能量与迁移性；没有评分时不绘制多边形")
        radar=_bind(workspace,route,NativeRadar(),("strengths","capabilities","ability_hypotheses","strength_evidence")); rb.addWidget(radar,1)
        evidence,eb=_card("支持证据与反例","区分已验证事实、待验证假设和不适用条件")
        pair=_bind(workspace,route,NativeEvidencePairView(),("strengths","capabilities","ability_hypotheses","strength_evidence"))
        eb.addWidget(pair,1)
        row=QHBoxLayout(); row.addWidget(left,2); row.addWidget(right,1); root.addLayout(row,2); root.addWidget(evidence,1)

    elif route == "long_term_goals":
        tree, tb=_card("长期目标树","长期方向 → 年度目标 → 阶段关键结果 → 可验收里程碑")
        goals=_bind(workspace,route,NativeGoalTree())
        tb.addWidget(goals,1)
        listcard,lb=_card("目标与里程碑明细","进度只能由真实验收记录计算，不使用手工虚构百分比")
        lb.addWidget(_bind(workspace,route,NativeRecordPanel("目标详情","尚未从目标 Repository 读取到目标记录。",("goals","long_term_goals","objectives","milestones"))),1)
        row=QHBoxLayout(); row.addWidget(tree,1); row.addWidget(listcard,1); root.addLayout(row,1)

    elif route == "growth_practice":
        board,bb=_card("成长实践看板","行动必须关联目标、开始时间、完成标准和真实反馈")
        bb.addWidget(_bind(workspace,route,NativeKanban(),("practices","actions","practice_records","growth_actions")),1)
        detail,db=_card("执行反馈与结果","记录实际投入、困难、调整、结果证据和下一步")
        db.addWidget(_bind(workspace,route,NativeRecordPanel("行动详情","尚无真实行动反馈。",("practices","actions","practice_records","growth_actions"))),1)
        row=QHBoxLayout(); row.addWidget(board,2); row.addWidget(detail,1); root.addLayout(row,1)

    elif route == "growth_experiments":
        stages, sb=_card("成长实验协议","假设 → 设计 → 行动 → 观察 → 结果 → 复盘")
        strip=QHBoxLayout()
        for i,name in enumerate(("假设","设计","行动","观察","结果","复盘")):
            chip=QLabel(name); chip.setObjectName("gmNativeStageChip"); chip.setAlignment(Qt.AlignmentFlag.AlignCenter); strip.addWidget(chip)
        sb.addLayout(strip)
        sb.addWidget(_empty("实验阶段状态待接入","阶段状态必须来自实验记录，不以静态流程图表示真实进度。"),1)
        records, rb=_card("实验记录与结果对比","只绘制真实 baseline / candidate 指标")
        compare=_bind(workspace,route,NativeExperimentComparison(),("experiments","growth_experiments","experiment_records"))
        rb.addWidget(compare,1)
        rb.addWidget(_bind(workspace,route,NativeRecordPanel("实验详情","尚无成长实验计划或观察记录。",("experiments","growth_experiments","experiment_records"))),2)
        row=QHBoxLayout(); row.addWidget(stages,1); row.addWidget(records,1); root.addLayout(row,1)

    elif route == "personal_errors":
        left,lb=_card("个人错题本","个人经验域权威记录；项目、Skill 和 RSI 只引用 error_id")
        panel=_bind(workspace,route,NativeRecordPanel("错误详情","尚未读取到权威错误记录。",("personal_errors","errors","error_cases","mistakes","errorbook")))
        lb.addWidget(panel,1)
        right,rb=_card("错误分析结构","预期 / 实际 / 差异 / 证据 / 原因假设 / 反证 / 修复 / 独立验证")
        rb.addWidget(_empty("等待选择错误案例","选择左侧案例后，展示完整错误链；没有证据时不自动给出根因结论。"),1)
        row=QHBoxLayout(); row.addWidget(left,2); row.addWidget(right,1); root.addLayout(row,1)

    elif route == "personal_reflections":
        filterrow=QHBoxLayout(); filterrow.addWidget(QLabel("复盘周期")); period=QComboBox(); period.addItems(("全部","每日","每周","每月","阶段")); filterrow.addWidget(period); filterrow.addStretch(1); root.addLayout(filterrow)
        timeline,tlb=_card("个人反思时间轴","事实、当时判断、实际结果、学习和下一步调整分别记录")
        panel=_bind(workspace,route,NativeTimeline("尚未读取到个人反思记录。"),("personal_reflections","reflections","reviews","retrospectives"))
        period.currentTextChanged.connect(panel.set_period_filter)
        tlb.addWidget(panel,1)
        links,llb=_card("反思详情与关联记录","通过 experience_id、project_id、error_id 和 reflection_id 关联，不复制权威记录")
        reflection_detail=_bind(workspace,route,NativeRecordPanel("反思详情","选择时间轴记录查看事实、判断、结果和下一步。"))
        panel.record_selected.connect(reflection_detail.show_record)
        llb.addWidget(reflection_detail,1)
        row=QHBoxLayout(); row.addWidget(timeline,2); row.addWidget(links,1); root.addLayout(row,1)

    elif route == "code_management":
        model,mb=_card("CODE 人生管理模型","四个相互关联的管理维度，不将模型结构当作个人评分")
        mb.addWidget(NativeCodeLifeModel(),1)
        details,db=_card("四维资产分布","分别读取认知与知识、目标、时间和能量的真实记录")
        grid=QGridLayout(); grid.setSpacing(8)
        dimensions=(("认知与知识",("cognition_assets","knowledge_assets","knowledge_records")),("目标",("goals","long_term_goals","objectives")),("时间",("time_records","time_logs","time_management")),("能量",("energy_records","energy_logs","energy_management")))
        for i,(name,keys) in enumerate(dimensions):
            tile,box=_card(name,"真实资产记录")
            box.addWidget(_bind(workspace,route,NativeRecordPanel(name,"该维度尚无可关联记录。",keys),keys),1)
            grid.addWidget(tile,i//2,i%2)
        db.addLayout(grid)
        row=QHBoxLayout(); row.addWidget(model,1); row.addWidget(details,2); root.addLayout(row,1)

    elif route == "knowledge_methods":
        library,lb=_card("个人方法库","个人实践方法与判断规则；原始书籍和理论继续归属于统一知识中心")
        panel=_bind(workspace,route,NativeMethodCards(),("methods","knowledge_methods","personal_methods","decision_rules"))
        lb.addWidget(panel,1)
        right,rb=_card("方法沉淀契约","问题 → 理论依据 → 可执行步骤 → 判断标准 → 失败条件 → 反思迁移")
        rb.addWidget(_empty("等待方法记录","选中一项方法后展示适用情境、输入输出、来源和反例。"),1)
        row=QHBoxLayout(); row.addWidget(library,2); row.addWidget(right,1); root.addLayout(row,1)

    else:
        root.addWidget(_empty("页面未配置", f"未知成长页面路由：{route}"))

    host.setStyleSheet(NATIVE_GROWTH_STYLE)
    return _scroll(host)


NATIVE_GROWTH_STYLE = r"""
QFrame#gmNativeCard, QFrame#gmNativeRecordPanel, QFrame#gmNativeDetailHost,
QFrame#gmNativeStat, QFrame#gmNativeProfileTile, QFrame#gmNativeKanbanColumn {
    background: #FFFFFF; border: 1px solid #E2EAE3; border-radius: 13px;
}
QLabel#gmNativePageTitle { color: #18382D; font-size: 19px; font-weight: 750; }
QLabel#gmNativeCardTitle, QLabel#gmNativeDetailTitle { color: #18382D; font-size: 13px; font-weight: 700; }
QLabel#gmNativeMuted, QLabel#gmNativeFieldLabel { color: #718278; font-size: 9pt; }
QLabel#gmNativeFieldValue { color: #29483B; font-size: 9pt; }
QLabel#gmNativeState { color: #087A55; background: #EAF5EE; border-radius: 9px; padding: 5px 9px; font-size: 8pt; }
QLabel#gmNativeStatValue { color: #087A55; font-size: 20px; font-weight: 750; }
QLabel#gmNativeColumnTitle { color: #244638; font-size: 10pt; font-weight: 650; }
QLabel#gmNativeEmptyTitle { color: #29483B; font-size: 10pt; font-weight: 650; }
QFrame#gmNativeEmpty { background: #F7F8F3; border: 1px dashed #CFDDD2; border-radius: 10px; }
QListWidget#gmNativeRecordList, QListWidget#gmNativeKanbanList, QListWidget#gmNativeEvidenceList { background: #F8FAF7; border: 1px solid #E4ECE5; border-radius: 9px; padding: 5px; outline: 0; }
QListWidget#gmNativeRecordList::item, QListWidget#gmNativeKanbanList::item, QListWidget#gmNativeEvidenceList::item { padding: 9px 8px; border-radius: 7px; color: #29483B; }
QListWidget#gmNativeRecordList::item:selected, QListWidget#gmNativeKanbanList::item:selected, QListWidget#gmNativeEvidenceList::item:selected { background: #E4F3E9; color: #075C42; }
QLabel#gmNativeStageChip { background: #EAF5EE; color: #087A55; border: 1px solid #CDE5D4; border-radius: 9px; padding: 8px; font-weight: 650; }
QFrame#gmNativeProfileTile, QFrame#gmNativeEvidenceCard { background: #FFFFFF; border: 1px solid #E2EAE3; border-radius: 10px; }
QLabel#gmNativeColumnTitle { padding: 2px 0; }
"""


NATIVE_GROWTH_ROUTES = (
    "growth_overview", "personal_profile", "life_timeline", "work_experience",
    "history_evidence", "repeated_patterns", "strength_evidence", "long_term_goals",
    "growth_practice", "growth_experiments", "personal_errors", "personal_reflections",
    "code_management", "knowledge_methods",
)

__all__ = ["build_native_growth_page", "NATIVE_GROWTH_ROUTES", "NativeRecordPanel", "NativeTimeline", "NativeRadar", "NativeGoalTree", "NativeKanban", "NativeMethodCards", "NativeRelationshipGraph", "NativeCodeLifeModel", "NativeExperimentComparison", "NativeEvidencePairView"]
