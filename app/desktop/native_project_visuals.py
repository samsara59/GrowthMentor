"""Native, read-only visual project pages migrated from the approved HTML.

Three distinct views (event timeline, task Gantt and deliverable browser).
Data injection is explicit; no sample business records, DB creation or writes.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget,
)

INK, GREEN, MUTED, LINE = ("#204E38", "#208054", "#698578", "#D9E7DD")


def _date(raw: Any) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if raw is None:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except (ValueError, TypeError):
        return None


def _card(title: str, note: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("gmNativeVisualCard")
    frame.setStyleSheet(
        "QFrame#gmNativeVisualCard{background:white;border:1px solid #DCE9DF;border-radius:13px;}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 13, 15, 13)
    layout.setSpacing(9)
    heading = QLabel(title)
    heading.setStyleSheet("color:#20543B;font-size:14px;font-weight:700;border:none;")
    layout.addWidget(heading)
    if note:
        sub = QLabel(note)
        sub.setWordWrap(True)
        sub.setStyleSheet("color:#769184;font-size:10px;border:none;")
        layout.addWidget(sub)
    return frame, layout


def _item_label(row: dict[str, Any]) -> str:
    return str(row.get("title") or row.get("name") or row.get("changed_signals") or row.get("id") or "未命名记录")


class TimelineAxis(QWidget):
    """A true single-axis vertical timeline; each record shares one visual axis."""
    selected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.records: list[dict[str, Any]] = []
        self.setMinimumHeight(270)
        self.setMinimumWidth(440)

    def set_records(self, rows: Iterable[dict[str, Any]]) -> None:
        self.records = list(rows)
        self.setMinimumHeight(max(270, 100 + 92 * len(self.records)))
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.records:
            row = int((event.position().y() - 54) // 92)
            if 0 <= row < len(self.records):
                self.selected.emit(row)
        super().mousePressEvent(event)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))
        painter.setPen(QPen(QColor(LINE), 2))
        height = max(185, 40 + len(self.records) * 92)
        painter.drawLine(60, 40, 60, height)
        if not self.records:
            painter.setPen(QColor(MUTED))
            painter.drawText(QRectF(82, 60, max(210, self.width() - 100), 105),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             "尚无已记录的项目事件。\n阶段计划不代替真实发生的事件。")
        for index, row in enumerate(self.records):
            y = 54 + index * 92
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#DBF1E2"))
            painter.drawEllipse(QRectF(52, y + 8, 16, 16))
            painter.setBrush(QColor("#FFFFFF"))
            painter.setPen(QPen(QColor(LINE), 1))
            rect = QRectF(85, y, max(200, self.width() - 102), 72)
            painter.drawRoundedRect(rect, 11, 11)
            painter.setPen(QColor(INK))
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.DemiBold))
            painter.drawText(rect.adjusted(15, 5, -10, -37), Qt.AlignmentFlag.AlignVCenter,
                             _item_label(row)[:58])
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            painter.setPen(QColor(MUTED))
            stamp = str(row.get("created_at") or row.get("occurred_at") or "时间未记录")[:20]
            actor = str(row.get("actor") or "主体待记录")[:30]
            painter.drawText(rect.adjusted(15, 39, -9, -5), Qt.AlignmentFlag.AlignVCenter,
                             f"{stamp}  ·  {actor}")
        painter.end()


class ProjectTimelineWorkspace(QWidget):
    """Vertical events plus source inspector and event-type filter."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._project_id = ""
        root = QVBoxLayout(self)
        root.setContentsMargins(7, 7, 7, 7)
        root.setSpacing(11)
        header = QHBoxLayout()
        title = QLabel("项目时间线  ·  真实事件记录")
        title.setStyleSheet("color:#1B5138;font-size:18px;font-weight:700;")
        header.addWidget(title, 1)
        self.project_status = QLabel("未选择项目")
        self.project_status.setStyleSheet("color:#698779;")
        header.addWidget(self.project_status)
        self.filter = QComboBox()
        self.filter.addItems(["所有事件", "已观察", "已排队", "已完成"])
        self.filter.currentIndexChanged.connect(self._filter_records)
        header.addWidget(self.filter)
        root.addLayout(header)
        row = QHBoxLayout(); row.setSpacing(12)
        left, left_layout = _card("项目事件轴", "发生时间与记录时间分开保存；不拿任务计划冒充事件")
        self.axis = TimelineAxis()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.axis)
        left_layout.addWidget(scroll, 1)
        right, right_layout = _card("事件来源与证据", "点击事件以查看来源 ID、时间、变更信息和状态")
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一条真实事件。")
        self.detail.setStyleSheet("border:none;background:#F7FBF8;color:#315746;")
        right_layout.addWidget(self.detail, 1)
        row.addWidget(left, 3); row.addWidget(right, 2)
        root.addLayout(row, 1)
        self.axis.selected.connect(self._select)
        self._filter_records()

    def set_project(self, project_id: str, name: str = "") -> None:
        self._project_id = project_id
        self.project_status.setText(name or ("尚未选择项目" if not project_id else project_id[:36]))

    def set_events(self, rows: Iterable[dict[str, Any]]) -> None:
        self._rows = [dict(r) for r in rows if isinstance(r, dict)]
        self._rows.sort(key=lambda r: str(r.get("created_at") or r.get("occurred_at") or ""), reverse=True)
        self._filter_records()

    def _filter_records(self) -> None:
        current = self.filter.currentIndex()
        status = {1: "observed", 2: "queued", 3: "completed"}.get(current)
        filtered = [r for r in self._rows if status is None or str(r.get("state") or "").lower() == status]
        self.axis.set_records(filtered)
        self._visible_rows = filtered
        self.detail.setPlainText("当前没有匹配的真实事件；可从项目事件日志读取。" if not filtered else "选择事件节点查看原始信息。")

    def _select(self, index: int) -> None:
        row = self._visible_rows[index]
        lines = [f"{key}：{row.get(key, '')}" for key in ("id", "project_id", "created_at", "changed_signals", "state", "ticket_id", "source_ref") if key in row]
        self.detail.setPlainText("\n".join(lines) or _item_label(row))


class GanttCanvas(QWidget):
    """Date-scale Gantt for injected real tasks; no fabricated schedule bars."""
    selected = Signal(int)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict[str, Any]] = []
        self.origin = date.today()
        self.day_count = 35
        self.setMinimumSize(760, 310)

    def set_records(self, rows: Iterable[dict[str, Any]]) -> None:
        self.rows = list(rows)
        dated = [_date(r.get(k)) for r in self.rows for k in ("start_date", "due_date")]
        dated = [d for d in dated if d is not None]
        if dated:
            self.origin = min(dated) - timedelta(days=2)
            self.day_count = max(14, min(365, (max(dated) - self.origin).days + 6))
        else:
            self.origin = date.today()
            self.day_count = 35
        self.setMinimumHeight(max(310, 77 + len(self.rows) * 46))
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        index = int((event.position().y() - 77) // 46)
        if event.button() == Qt.MouseButton.LeftButton and 0 <= index < len(self.rows):
            self.selected.emit(index)
        super().mousePressEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#FFFFFF"))
        start_x = 232
        grid_width = max(self.width() - start_x - 14, 280)
        cell = grid_width / self.day_count
        p.setFont(QFont("Microsoft YaHei UI", 9))
        p.setPen(QColor(INK))
        p.drawText(QRectF(14, 13, 195, 35), Qt.AlignmentFlag.AlignVCenter, "任务 / 阶段")
        for i in range(self.day_count + 1):
            x = start_x + i * cell
            if i % 7 == 0:
                p.setPen(QColor("#CFE1D4"))
                p.drawLine(round(x), 51, round(x), max(120, self.height() - 14))
                d = self.origin + timedelta(days=i)
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(x + 3, 10, max(cell * 6, 38), 34), Qt.AlignmentFlag.AlignVCenter, d.strftime("%m-%d"))
        p.setPen(QColor(LINE))
        p.drawLine(13, 60, self.width()-8, 60)
        if not self.rows:
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(20, 105, max(260, self.width()-40), 110), Qt.AlignmentFlag.AlignCenter,
                       "当前项目没有可读取的真实任务与里程碑。\n甘特图按实际开始和截止日期绘制，不生成示例任务。")
        for idx, row in enumerate(self.rows):
            y = 77 + idx * 46
            p.setPen(QColor("#EFF5EF"))
            p.drawLine(10, y + 40, self.width()-10, y + 40)
            p.setPen(QColor(INK))
            p.drawText(QRectF(13, y, 207, 34), Qt.AlignmentFlag.AlignVCenter, _item_label(row)[:24])
            start = _date(row.get("start_date")); end = _date(row.get("due_date"))
            if not start or not end or end < start:
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(start_x+6, y, grid_width-10, 34), Qt.AlignmentFlag.AlignVCenter, "时间待记录")
                continue
            first = max(0, (start - self.origin).days)
            last = min(self.day_count, (end - self.origin).days + 1)
            if last <= first:continue
            x = start_x + first * cell; w = max(4, (last-first)*cell)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#77BF92" if row.get("status") not in ("blocked", "failed") else "#E5A18E"))
            p.drawRoundedRect(QRectF(x, y+5, w, 25), 5, 5)
        p.end()


class ProjectGanttWorkspace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict[str, Any]] = []
        root = QVBoxLayout(self); root.setContentsMargins(7, 7, 7, 7);root.setSpacing(11)
        head = QHBoxLayout()
        label = QLabel("任务与里程碑  ·  甘特时间表")
        label.setStyleSheet("color:#1B5138;font-size:18px;font-weight:700;")
        head.addWidget(label, 1)
        self.project_status = QLabel("未选择项目")
        head.addWidget(self.project_status)
        root.addLayout(head)
        primary, block = _card("任务计划与依赖", "只展示实际记录的开始、截止时间和任务状态；未接入的数据留空")
        self.canvas = GanttCanvas()
        scroll = QScrollArea();scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame);scroll.setWidget(self.canvas)
        block.addWidget(scroll, 1)
        root.addWidget(primary, 3)
        bottom = QHBoxLayout()
        milestone, m = _card("里程碑验收", "对应任务的实际交付条件和验证结果")
        self.milestone_list = QListWidget();self.milestone_list.setMinimumHeight(130)
        m.addWidget(self.milestone_list)
        inspector, r = _card("任务详情 / 证据")
        self.inspector = QPlainTextEdit();self.inspector.setReadOnly(True)
        self.inspector.setPlaceholderText("选择任务后查看关联信息。")
        r.addWidget(self.inspector)
        bottom.addWidget(milestone, 2);bottom.addWidget(inspector, 3)
        root.addLayout(bottom, 2)
        self.canvas.selected.connect(self._select)
        self.set_tasks([])

    def set_project(self, project_id: str, name: str = "") -> None:
        self.project_status.setText(name or project_id or "未选择项目")

    def set_tasks(self, records: Iterable[dict[str, Any]]) -> None:
        self.rows = [dict(r) for r in records if isinstance(r, dict)]
        self.canvas.set_records(self.rows)
        self.milestone_list.clear()
        for row in self.rows:
            if row.get("is_milestone") or row.get("type") == "milestone":
                self.milestone_list.addItem(_item_label(row))
        if not self.rows:
            self.milestone_list.addItem("当前没有可读取的里程碑")
            self.inspector.setPlainText("任务数据待接入权威 Repository。")
        else:
            self.inspector.setPlainText("点击图中任务条目，查看实际计划和验收信息。")

    def _select(self, index: int) -> None:
        row = self.rows[index]
        self.inspector.setPlainText("\n".join(f"{key}：{value}" for key, value in row.items()))


class ProjectDeliverableWorkspace(QWidget):
    """Category / artifact / detail layout matching the project HTML gallery."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list[dict[str, Any]] = []
        root = QVBoxLayout(self);root.setContentsMargins(7,7,7,7);root.setSpacing(11)
        heading = QLabel("成果与交付物  ·  可核验的项目产出")
        heading.setStyleSheet("color:#1B5138;font-size:18px;font-weight:700;")
        root.addWidget(heading)
        columns = QHBoxLayout();columns.setSpacing(12)
        category, cat = _card("成果类型")
        self.categories = QListWidget()
        self.categories.addItems(["全部", "论文", "模型", "代码", "数据", "报告", "系统", "其他"])
        self.categories.setCurrentRow(0)
        cat.addWidget(self.categories)
        listing, rec = _card("成果与版本", "只有已有索引记录才会出现在列表中")
        self.records = QListWidget()
        rec.addWidget(self.records, 1)
        inspector, detail = _card("预览、来源与验收", "只读查看成果元数据；不自动打开或执行交付物")
        self.preview = QLabel("尚未选择交付物")
        self.preview.setMinimumHeight(110)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet("background:#F1F7F2;border-radius:10px;color:#55826A;font-size:15px;font-weight:600;")
        detail.addWidget(self.preview)
        self.metadata = QPlainTextEdit()
        self.metadata.setReadOnly(True)
        detail.addWidget(self.metadata,1)
        columns.addWidget(category, 1);columns.addWidget(listing, 2);columns.addWidget(inspector, 2)
        root.addLayout(columns, 1)
        self.categories.currentRowChanged.connect(self._render)
        self.records.currentRowChanged.connect(self._show)
        self.set_deliverables([])

    def set_deliverables(self, rows: Iterable[dict[str, Any]]) -> None:
        self._all = [dict(r) for r in rows if isinstance(r, dict)]
        self._render()

    def _render(self) -> None:
        c = self.categories.currentItem()
        token = c.text() if c else "全部"
        self._visible = [r for r in self._all if token == "全部" or str(r.get("category") or r.get("type") or "其他") == token]
        self.records.clear()
        for r in self._visible:
            self.records.addItem(_item_label(r) + ("  ·  " + str(r.get("version")) if r.get("version") else ""))
        if not self._visible:
            self.preview.setText("尚无真实交付物")
            self.metadata.setPlainText("需要从项目交付物索引读取真实记录；不会编造文件。")

    def _show(self, index: int) -> None:
        if index < 0 or index >= len(self._visible):
            return
        row = self._visible[index]
        self.preview.setText(_item_label(row)[:50])
        self.metadata.setPlainText("\n".join(f"{key}：{value}" for key, value in row.items()))
