# -*- coding: utf-8 -*-
"""GrowthMentor native PySide6 visual-fidelity pilot: repeated-pattern page.

Rebuilds the approved HTML's graphic hierarchy using native QWidgets and
QGraphicsScene. No HTML, WebEngine, fake authority, or raster image UI.
The clusters and nodes are explanatory labels; they are not source records.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QGraphicsItem, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QVBoxLayout, QWidget, QAbstractItemView,
)
from app.desktop.gm61_native20_pages import NativePage, fmt, record_title
from app.desktop.gm61_native20_graphics import NativeGraph


PATTERN_CLUSTERS = (
    ('问题拆解', '#4A9FC1', '#EFF7FA', (
        ('界定问题', 168, 139), ('拆分子问题', 254, 199),
        ('寻找约束', 135, 261), ('明确验收', 280, 291))),
    ('系统构建', '#52B981', '#EFF8F2', (
        ('建立流程', 710, 146), ('模块化设计', 829, 197),
        ('定义接口', 758, 270), ('形成闭环', 895, 292))),
    ('迭代优化', '#967BD0', '#F5F1FB', (
        ('发现偏差', 429, 366), ('定位原因', 530, 419),
        ('修正方案', 387, 468), ('回归验证', 563, 503))),
    ('经验沉淀', '#E6A249', '#FBF6EE', (
        ('总结方法', 766, 405), ('提炼规则', 883, 442),
        ('迁移复用', 720, 493))),
)

PATTERN_DETAILS = {
    '界定问题': ('问题拆解', '明确范围、约束与可验证的目标。'),
    '拆分子问题': ('问题拆解', '把复杂问题拆成可单独判断的子问题。'),
    '寻找约束': ('问题拆解', '核对数据、权限、时间与资源约束。'),
    '明确验收': ('问题拆解', '将完成标准落到可检查证据。'),
    '建立流程': ('系统构建', '为输入、处理、输出建立明确流程。'),
    '模块化设计': ('系统构建', '拆分边界，减少组件相互影响。'),
    '定义接口': ('系统构建', '约定数据格式、错误处理和调用边界。'),
    '形成闭环': ('系统构建', '让反馈进入下一轮计划和验证。'),
    '发现偏差': ('迭代优化', '区分实际结果与原始假设。'),
    '定位原因': ('迭代优化', '寻找复现步骤和可验证根因。'),
    '修正方案': ('迭代优化', '限定修复范围并记录取舍。'),
    '回归验证': ('迭代优化', '使用独立测试确认是否有效。'),
    '总结方法': ('经验沉淀', '将一次实践组织为可说明的方法。'),
    '提炼规则': ('经验沉淀', '保留适用前提与失败边界。'),
    '迁移复用': ('经验沉淀', '在新场景重新核验而非直接套用。'),
}


class PatternNativeGraph21(NativeGraph):
    """True native editable scene with selectable conceptual nodes."""
    concept_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__('repeated_pattern_network', parent)
        self.setObjectName('gm21PatternGraph')
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QColor('#FFFFFF'))
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing |
            QPainter.RenderHint.TextAntialiasing |
            QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scene_model.selectionChanged.connect(self._on_select)
        self._rebuild()

    def redraw(self):
        # Invoked by NativeGraph.__init__; override its generic four-cluster
        # implementation with the approved fixed conceptual topology.
        self.scene_ = self.scene_model
        self._rebuild()

    def set_records(self, records):
        self.records = list(records)
        self._rebuild()

    def _text(self, x, y, text, color, size=10, bold=False, width=None, centered=False):
        item = self.scene_.addText(
            text, QFont('Microsoft YaHei', int(size), QFont.Weight.Bold if bold else QFont.Weight.Normal)
        )
        item.setDefaultTextColor(QColor(color))
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        if width is not None:
            item.setTextWidth(width)
        if centered:
            rect = item.boundingRect()
            item.setPos(x - rect.width() / 2, y)
        else:
            item.setPos(x, y)
        return item

    def _path(self, start, end, color, dashed=False):
        x1, y1 = start
        x2, y2 = end
        path = QPainterPath()
        path.moveTo(x1, y1)
        path.cubicTo(x1 + (x2 - x1) * .37, y1 - 45,
                     x1 + (x2 - x1) * .63, y2 - 45, x2, y2)
        pen = QPen(QColor(color), 1.7)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setDashPattern([4.0, 3.0])
        self.scene_.addPath(path, pen)

    def _node(self, caption, x, y, color, concept_group):
        # Click target extends beyond the visual disc. The data role holds
        # conceptual names, not indices into historical evidence records.
        border = QColor(color)
        outer = self.scene_.addEllipse(
            QRectF(x - 18, y - 18, 36, 36), QPen(Qt.PenStyle.NoPen),
            QBrush(QColor(color).lighter(168))
        )
        outer.setOpacity(.40)
        outer.setData(1, caption)
        outer.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        outer.setToolTip(caption + ' · 示例流程节点（非已验证的个人事实）')
        inner = self.scene_.addEllipse(
            QRectF(x - 9.5, y - 9.5, 19, 19), QPen(QColor('#FFFFFF'), 2), QBrush(border)
        )
        inner.setData(1, caption)
        inner.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        inner.setToolTip(outer.toolTip())
        self._text(x, y + 20, caption, '#8B9D91', 8, centered=True)

    def _rebuild(self):
        sc = self.scene_
        sc.clear()
        sc.setSceneRect(QRectF(0, 0, 1030, 600))
        # The four cluster axes match the 2026-11-21 HTML prototype.
        zones = (
            (216, 216, 155, 112), (794, 216, 157, 113),
            (479, 468, 154, 111), (794, 466, 163, 111)
        )
        for (title, accent, pale, coords), (cx, cy, rx, ry) in zip(PATTERN_CLUSTERS, zones):
            self.scene_.addEllipse(
                QRectF(cx-rx, cy-ry, rx*2, ry*2),
                QPen(Qt.PenStyle.NoPen), QBrush(QColor(pale))
            )
            self._text(cx, cy-ry-39, title, accent, 13, True, centered=True)
            # Thin native vector relationships between example nodes.
            pairs = [(0, 1), (0, 2), (1, 3)] if len(coords) > 3 else [(0, 1), (0, 2)]
            for a, b in pairs:
                self._path(coords[a][1:], coords[b][1:], QColor(accent).lighter(135).name())
            for caption, x, y in coords:
                self._node(caption, x, y, accent, title)
        # Cross-cluster schematic relationships are dashed on purpose.
        self._path((280,291),(710,146),'#9CB9A3', True)
        self._path((563,503),(766,405),'#9CB9A3', True)
        self._text(14, 573,
                   '每个簇代表一种跨经历的候选行为模式；连线示意“共用步骤”，未由个人历史自动推断为真实关系。',
                   '#A1B0A5', 8)
        self.fitInView(sc.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.fitInView(self.scene_.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _on_select(self):
        for item in self.scene_.selectedItems():
            name = item.data(1)
            if isinstance(name, str):
                self.concept_selected.emit(name)
                return


class PatternFidelityPage21(NativePage):
    """Native fidelity pilot: four metrics, graphic clustering and side inspector."""

    def _build_base(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 14, 20, 24)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(10)
        labels = QVBoxLayout()
        labels.setSpacing(2)
        kicker = QLabel('GROWTHMENTOR / PERSONAL WORKSPACE')
        kicker.setObjectName('gm21Kicker')
        labels.addWidget(kicker)
        title = QLabel('重复模式')
        title.setObjectName('gm21Title')
        labels.addWidget(title)
        desc = QLabel('跨经历识别反复出现的问题、行为方式、解决路径和适用情境。')
        desc.setObjectName('gm21Description')
        labels.addWidget(desc)
        header.addLayout(labels, 1)
        self.period = QComboBox()
        self.period.setObjectName('gm21Period')
        self.period.addItems(['全部经历','最近三年','最近一年'])
        self.period.currentIndexChanged.connect(self._filter_by_period)
        header.addWidget(self.period, 0, Qt.AlignmentFlag.AlignTop)
        self.evidence_button = QPushButton('模式聚类设置')
        self.evidence_button.setObjectName('gm21SecondaryButton')
        self.evidence_button.clicked.connect(self._open_record_dialog)
        header.addWidget(self.evidence_button, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)
        self.data_status = QLabel('')
        self.data_status.setObjectName('gm21SourceStatus')
        self.data_status.setVisible(False)
        root.addWidget(self.data_status)
        self._body = QWidget()
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0,0,0,0)
        self._body_layout.setSpacing(12)
        root.addWidget(self._body,1)
        self._body_root = root

    def _clear(self):
        super()._clear()
        self.graph = None

    def _metric(self, title, value, note, first=False):
        w = QWidget()
        w.setObjectName('gm21MetricCell')
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 7, 14, 7)
        v.setSpacing(1)
        for content, obj in ((title,'gm21MetricCaption'),(value,'gm21MetricValue'),(note,'gm21MetricNote')):
            label = QLabel(content)
            label.setObjectName(obj)
            v.addWidget(label)
        return w

    def _rebuild_body(self):
        self._clear()
        metrics = QFrame()
        metrics.setObjectName('gm21Metrics')
        m = QHBoxLayout(metrics)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(0)
        for title, value, note in (
            ('分析对象','跨经历','不是单一事件拆分'),
            ('模式状态','候选','需要独立证据支持'),
            ('证据要求','可追溯','每个模式关联来源'),
            ('分析原则','含反例','记录不适用情境'),
        ):
            m.addWidget(self._metric(title, value, note),1)
        metrics.setFixedHeight(76)
        self._body_layout.addWidget(metrics)

        content = QHBoxLayout()
        content.setSpacing(13)
        canvas = QFrame()
        canvas.setObjectName('gm21CanvasFrame')
        cv = QVBoxLayout(canvas)
        cv.setContentsMargins(12, 12, 12, 9)
        cv.setSpacing(5)
        top = QHBoxLayout()
        title = QLabel('✦  重复行为模式聚类网络')
        title.setObjectName('gm21SectionTitle')
        top.addWidget(title)
        top.addStretch()
        cv.addLayout(top)
        border = QFrame()
        border.setObjectName('gm21Line')
        border.setFixedHeight(1)
        cv.addWidget(border)
        legend = QLabel('● 问题拆解     ● 系统构建     ● 迭代优化     ● 经验沉淀')
        legend.setObjectName('gm21Legend')
        cv.addWidget(legend)
        self.graph = PatternNativeGraph21()
        self.graph.concept_selected.connect(self._choose_concept)
        cv.addWidget(self.graph, 1)
        content.addWidget(canvas, 1)

        side_wrap = QWidget()
        side_wrap.setMinimumWidth(256)
        side_wrap.setMaximumWidth(306)
        sw = QVBoxLayout(side_wrap)
        sw.setContentsMargins(0,0,0,0)
        sw.setSpacing(0)
        side = QFrame()
        side.setObjectName('gm21Inspector')
        self.inspector = side
        side.setMaximumHeight(298)
        sp = QVBoxLayout(side)
        sp.setContentsMargins(13, 14, 13, 14)
        sp.setSpacing(9)
        label = QLabel('✦  模式检查器')
        label.setObjectName('gm21SectionTitle')
        sp.addWidget(label)
        line = QFrame()
        line.setObjectName('gm21Line')
        line.setFixedHeight(1)
        sp.addWidget(line)
        kicker = QLabel('PATTERN INSPECTOR')
        kicker.setObjectName('gm21InspectorKicker')
        sp.addWidget(kicker)
        self.concept_title = QLabel('选择一个行为模式')
        self.concept_title.setWordWrap(True)
        self.concept_title.setObjectName('gm21InspectorTitle')
        sp.addWidget(self.concept_title)
        self.concept_description = QLabel('查看模式的定义、支撑经历、出现情境、反例和可迁移边界。')
        self.concept_description.setWordWrap(True)
        self.concept_description.setObjectName('gm21InspectorDescription')
        sp.addWidget(self.concept_description)
        hline = QFrame()
        hline.setObjectName('gm21Line')
        hline.setFixedHeight(1)
        sp.addWidget(hline)
        support_heading = QLabel('支持经历')
        support_heading.setObjectName('gm21InspectorSmallHeading')
        sp.addWidget(support_heading)
        self.evidence_value = QLabel('等待选择')
        self.evidence_value.setObjectName('gm21InspectorValue')
        sp.addWidget(self.evidence_value)
        limit_heading = QLabel('适用边界')
        limit_heading.setObjectName('gm21InspectorSmallHeading')
        sp.addWidget(limit_heading)
        self.limit_value = QLabel('必须核查模式是否依赖特定项目、团队、资源或任务类型。')
        self.limit_value.setObjectName('gm21InspectorDescription')
        self.limit_value.setWordWrap(True)
        sp.addWidget(self.limit_value)
        sp.addStretch(1)
        sw.addWidget(side)
        sw.addStretch(1)
        content.addWidget(side_wrap, 0)
        self._body_layout.addLayout(content, 1)
        self._source_candidate_count = len(self.rows)
        self.evidence_value.setText(f'历史及权威候选 {len(self.rows)} 条，尚未关联到选定概念')
        self.evidence_value.setWordWrap(True)
        self.evidence_value.setMaximumHeight(38)
        self._filter_by_period(self.period.currentIndex())

    def _choose_concept(self, name):
        group, description = PATTERN_DETAILS.get(name, ('尚未归类',''))
        self.concept_title.setText(name)
        self.concept_description.setText(description)
        self.evidence_value.setText('概念节点 · 尚未建立可核验来源映射')
        self.limit_value.setText('属于“'+group+'”方法簇；此关系图为设计示意，需要以独立记录和反例验证个人行为模式。')

    def _filter_by_period(self, index):
        self.period_rows = self.rows
        if index:
            today = date.today()
            try:
                start = today.replace(year=today.year - (3 if index == 1 else 1))
            except ValueError:  # Feb 29
                start = today.replace(year=today.year - (3 if index == 1 else 1), day=28)
            self.period_rows = []
            for row in self.rows:
                try:
                    when = date.fromisoformat(str(row.get('occurred_at') or row.get('start_date'))[:10])
                except ValueError:
                    continue
                if start <= when <= today:
                    self.period_rows.append(row)
        self.evidence_button.setToolTip(
            f'查看来源记录 {len(self.period_rows)}/{len(self.rows)} 条。日期不明的记录仅在全部经历中显示。'
        )

    def _open_record_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('本页来源与候选记录 · 只读')
        dialog.resize(850, 520)
        layout = QVBoxLayout(dialog)
        note = QLabel(self.period.currentText() + ' · ' + self.evidence_button.toolTip())
        note.setWordWrap(True)
        layout.addWidget(note)
        table = QTableWidget(len(self.period_rows), 4)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setHorizontalHeaderLabels(['记录标题','状态','来源 ID','数据层'])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i, row in enumerate(self.period_rows):
            for j, text in enumerate((
                record_title(row), fmt(row.get('status','NOT_VERIFIED')),
                fmt(row.get('source_ref') or row.get('source_id') or '—'),
                fmt(row.get('_origin'))
            )):
                table.setItem(i, j, QTableWidgetItem(text))
        layout.addWidget(table)
        close = QPushButton('关闭')
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()


PATTERN_QSS = r'''
QWidget#gm20NativeRoot {background:#F5F9F6;}
QLabel#gm21Kicker {font:700 9px 'Microsoft YaHei';color:#278C58;}
QLabel#gm21Title {font:800 21px 'Microsoft YaHei';color:#183D2D;}
QLabel#gm21Description {font:10px 'Microsoft YaHei';color:#779186;}
QComboBox#gm21Period,QPushButton#gm21SecondaryButton {background:white;border:1px solid #E6EEE9;border-radius:8px;padding:8px 10px;color:#627E6B;font-size:10px;}
QFrame#gm21Metrics {background:white;border:1px solid #E7EFE8;border-radius:13px;}
QWidget#gm21MetricCell {border-right:1px solid #EEF2EF;}
QLabel#gm21MetricCaption {color:#849A89;font-size:10px;}
QLabel#gm21MetricValue {color:#11643E;font-size:19px;font-weight:800;}
QLabel#gm21MetricNote {color:#A9BAAC;font-size:9px;}
QFrame#gm21CanvasFrame,QFrame#gm21Inspector {background:white;border:1px solid #E8F0EA;border-radius:15px;}
QLabel#gm21SectionTitle {font-size:11px;font-weight:750;color:#315F44;}
QFrame#gm21Line {background:#EEF2EF;border:none;}
QLabel#gm21Legend {color:#829989;font-size:9px;}
QLabel#gm21InspectorKicker {color:#79A083;font-size:9px;font-weight:750;}
QLabel#gm21InspectorTitle {font-size:16px;font-weight:750;color:#163E2D;}
QLabel#gm21InspectorDescription {color:#93A699;font-size:10px;}
QLabel#gm21InspectorSmallHeading {color:#6C9476;font-size:9px;font-weight:700;}
QLabel#gm21InspectorValue {color:#477E57;font-size:10px;}
'''

__all__ = ['PatternFidelityPage21','PatternNativeGraph21','PATTERN_QSS','PATTERN_CLUSTERS']
