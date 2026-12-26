"""Native Qt chronological conversation trail with provenance and evidence inspector.

Separate from the real-world life event timeline. No LLM, network, mutation,
Qt WebEngine or invented accomplishments. Imported messages are not facts.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from app.desktop.chat_trajectory_repository import load_trajectory
from app.desktop.chat_trajectory_enrichment import enrich, VALUE_CN

BG = '#F7F9F6'
INK = '#18382D'
GREEN = '#087A55'
MUTED = '#6D8075'


class MonthDensity(QWidget):
    """Time distribution ribbon; source conversation month, NOT event occurrence."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.counts: list[tuple[str,int]] = []
        self.setMinimumHeight(58)
        self.setMaximumHeight(72)

    def set_events(self, events: list[dict]) -> None:
        counts = Counter(str(x.get('chat_recorded_at',''))[:7] for x in events if x.get('chat_recorded_at'))
        self.counts = sorted(counts.items())[-20:]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor('#EEF6EF'))
        if not self.counts:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, '尚无聊天时间分布')
            p.end(); return
        w = max(1, self.width() - 26)
        left=13
        bw=max(5, w/len(self.counts))
        highest=max(1,*(n for _,n in self.counts))
        for index,(month,n) in enumerate(self.counts):
            height = 7 + 29*n/highest
            x = left+index*bw+3
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GREEN if index == len(self.counts)-1 else '#81BDA2'))
            p.drawRoundedRect(int(x), int(40-height), max(3,int(bw-6)), int(height),3,3)
            if index == 0 or index == len(self.counts)-1 or (len(self.counts) < 9):
                p.setPen(QColor(MUTED)); p.setFont(QFont('Microsoft YaHei UI',7))
                p.drawText(int(x)-4, 43, max(25,int(bw)), 15, Qt.AlignmentFlag.AlignLeft, month[2:])
        p.end()


def evidence_label(rec: dict) -> str:
    return rec.get('analysis',{}).get('value_label','待分类')


class ChatTrajectoryPanel(QWidget):
    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.events: list[dict] = []
        self.stat: dict = {}
        self._active: list[dict] = []
        self.setObjectName('gmChatTrajectoryPanel')
        self.setMinimumHeight(570)
        outer=QVBoxLayout(self); outer.setContentsMargins(8,8,8,8); outer.setSpacing(9)
        headline=QHBoxLayout()
        title=QLabel('聊天 → 实践 → 决策 → 测试 → 复盘 轨迹')
        title.setStyleSheet('font-size:15px;font-weight:700;color:#18382D')
        headline.addWidget(title)
        headline.addStretch(1)
        self.count_label=QLabel('记录加载中')
        self.count_label.setStyleSheet('color:#087A55;font-weight:650')
        headline.addWidget(self.count_label)
        self.reload_btn=QPushButton('刷新轨迹')
        self.reload_btn.clicked.connect(self.reload)
        headline.addWidget(self.reload_btn)
        outer.addLayout(headline)

        self.status=QLabel('来源仅代表可读取的聊天片段；不是账户全部历史，也不是已验证的个人经历。')
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color:#75857B;font-size:9pt')
        outer.addWidget(self.status)
        filters=QHBoxLayout()
        self.search=QLineEdit(); self.search.setPlaceholderText('搜索讨论主题、问题、项目或测试结果')
        self.search.textChanged.connect(self._render)
        self.search.setMinimumWidth(215)
        filters.addWidget(self.search,2)
        self.project_filter=QComboBox()
        self.project_filter.addItem('全部项目', None)
        self.project_filter.currentIndexChanged.connect(self._render)
        filters.addWidget(self.project_filter,1)
        self.kind_filter=QComboBox()
        self.kind_filter.addItem('全部来源', None)
        self.kind_filter.addItem('历史摘要', 'prior_conversation_context_summary')
        self.kind_filter.addItem('聊天原文片段', 'user_message_excerpt')
        self.kind_filter.addItem('已导出对话', 'exported_chat_message')
        self.kind_filter.currentIndexChanged.connect(self._render)
        filters.addWidget(self.kind_filter,1)
        self.value_filter=QComboBox()
        self.value_filter.addItem('全部价值',None)
        for code in ('HIGH','MEDIUM','LOW','UNCLASSIFIED'):
            self.value_filter.addItem(VALUE_CN[code],code)
        self.value_filter.currentIndexChanged.connect(self._render)
        filters.addWidget(self.value_filter,1)
        outer.addLayout(filters)

        self.ribbon=MonthDensity(); outer.addWidget(self.ribbon)
        split=QSplitter(Qt.Orientation.Horizontal)
        self.tree=QTreeWidget()
        self.tree.setHeaderLabels(['聊天时间 / 轨迹节点', '项目', '来源'])
        self.tree.setAlternatingRowColors(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(20)
        self.tree.setColumnWidth(0,430)
        self.tree.setColumnWidth(1,115)
        self.tree.setMinimumWidth(470)
        self.tree.itemSelectionChanged.connect(self._show_detail)
        split.addWidget(self.tree)
        right=QFrame()
        right.setStyleSheet('background:#FFFFFF;border:1px solid #E2EAE3;border-radius:8px')
        rl=QVBoxLayout(right)
        self.detail_title=QLabel('点击时间线节点查看来源与原始信息')
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet('font-size:12pt;color:#18382D;font-weight:700;border:0')
        rl.addWidget(self.detail_title)
        self.detail=QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setStyleSheet('background:white;border:0;color:#29483B;font-size:10pt')
        rl.addWidget(self.detail,1)
        split.addWidget(right)
        split.setStretchFactor(0,3);split.setStretchFactor(1,2)
        outer.addWidget(split,1)
        self.setStyleSheet('''
        QWidget#gmChatTrajectoryPanel { background:#F7F9F6; }
        QTreeWidget { border:1px solid #E2EAE3;background:#FFFFFF;color:#18382D; }
        QTreeWidget::item {padding:6px 5px;border:0;}
        QTreeWidget::item:selected {background:#E0F1E6;color:#06583D;}
        QLineEdit,QComboBox {background:white;border:1px solid #D4E1D8;border-radius:6px;padding:6px;}
        QPushButton {border:1px solid #CFE2D4;background:#F0F8F0;color:#087A55;border-radius:7px;padding:7px 10px;}
        ''')
        self.reload()

    def reload(self) -> None:
        try:
            old_events, self.stat = load_trajectory(self.root)
            self.events = [enrich(item) for item in old_events]
        except Exception as exc:
            self.events = []; self.stat={'errors':[str(exc)], 'event_count':0}
        previous=self.project_filter.currentData()
        self.project_filter.blockSignals(True)
        self.project_filter.clear(); self.project_filter.addItem('全部项目',None)
        for pid, label in sorted({(e.get('project_id',''),e.get('project_label','')) for e in self.events}):
            self.project_filter.addItem(label or pid, pid)
        i=self.project_filter.findData(previous)
        self.project_filter.setCurrentIndex(max(0,i))
        self.project_filter.blockSignals(False)
        self._render()

    def _render(self) -> None:
        query=self.search.text().strip().casefold()
        pid=self.project_filter.currentData()
        kind=self.kind_filter.currentData()
        value=self.value_filter.currentData()
        filtered=[]
        for e in self.events:
            if pid is not None and e.get('project_id') != pid:
                continue
            if kind is not None and e.get('source_kind') != kind:
                continue
            if value is not None and e.get('analysis',{}).get('value_level') != value:
                continue
            if query and query not in ' '.join(str(e.get(k,'')) for k in ('title','evidence','project_label','category')).casefold() and query not in ' '.join(e.get('analysis',{}).get('topics',[])).casefold():
                continue
            filtered.append(e)
        self._active=filtered
        self.tree.blockSignals(True); self.tree.clear()
        current_group=None; last=''
        for rec in filtered:
            at=str(rec.get('chat_recorded_at',''))
            month=at[:7] or '日期待核验'
            if month!=last:
                current_group=QTreeWidgetItem([f'{month} · 聊天记录', '', ''])
                current_group.setFlags(current_group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                bold=current_group.font(0); bold.setBold(True);current_group.setFont(0,bold)
                current_group.setForeground(0,QBrush(QColor('#087A55')))
                self.tree.addTopLevelItem(current_group)
                current_group.setExpanded(True)
                last=month
            title=str(rec.get('title','')).strip()
            label=f"●  {at[8:16].replace('T',' ') if len(at)>10 else at[8:10]}   [{evidence_label(rec)}] {title}"
            source={'user_message_excerpt':'原话片段','prior_conversation_context_summary':'历史摘要','exported_chat_message':'原始导出'}.get(rec.get('source_kind'),'来源')
            row=QTreeWidgetItem([label,str(rec.get('project_label','')),source])
            row.setData(0,Qt.ItemDataRole.UserRole,rec)
            row.setToolTip(0,str(rec.get('evidence',''))[:400])
            current_group.addChild(row)
        self.tree.blockSignals(False)
        self.ribbon.set_events(filtered)
        counts=f'{len(filtered)} 条显示 · {len(self.events)} 条可读取'
        from collections import Counter
        val_counts=Counter(r.get('analysis',{}).get('value_level','UNCLASSIFIED') for r in self.events)
        self.count_label.setText(counts)
        has_export=int(self.stat.get('exported_messages',0))
        tail=('已读取 %d 条导出消息' % has_export) if has_export else '尚无完整官方历史导入'
        self.status.setText(f"{tail}；高价值线索 {val_counts.get('HIGH',0)} / 一般价值 {val_counts.get('MEDIUM',0)} / 低增量 {val_counts.get('LOW',0)} / 待分类 {val_counts.get('UNCLASSIFIED',0)}。分类是候选，不等于已验证个人经验；聊天时间≠现实事件时间。")
        if not filtered:
            self.detail_title.setText('暂无符合条件的记录')
            self.detail.setPlainText('请清除筛选，或检查 data/storage/chat_history 与 V1.3 导入状态。')
        else:
            first=self.tree.topLevelItem(0).child(0)
            self.tree.setCurrentItem(first)
            self._show_detail()

    def _show_detail(self) -> None:
        items=self.tree.selectedItems()
        if not items:
            return
        rec=items[0].data(0,Qt.ItemDataRole.UserRole)
        if not isinstance(rec,dict):
            return
        self.detail_title.setText(str(rec.get('title','')))
        src_kind=rec.get('source_kind','')
        label={'prior_conversation_context_summary':'历史上下文摘要（非逐字聊天）',
               'user_message_excerpt':'用户原文片段',
               'exported_chat_message':'实际导出的聊天消息'}.get(src_kind,src_kind)
        evidence=str(rec.get('evidence','')).strip() or '此条没有可展示的原文。'
        a=rec.get('analysis',{})
        text='\n'.join([
            '【语义提炼 · 候选，尚未独立验证】',
            f"信息价值：{a.get('value_label','待分类')}",
            f"判断理由：{a.get('value_reason','尚未分类')}",
            f"可迁移规则（假设）：{a.get('suggested_principle') or '目前没有足够证据'}",
            f"下一步验证：{a.get('verification_step') or '结合原始消息与实际执行证据复核'}",
            f"提炼结论：{a.get('distilled_statement','暂无')}",
            f"提炼类型：{a.get('candidate_type','待分析')}",
            f"建议关联页面：{a.get('target_page','聊天与实践轨迹')}",
            f"跨事件主题：{', '.join(a.get('topics',[]))}",
            f"真实性边界：{a.get('limitation','缺独立证据')}",
            '',
            '【来源和原始依据】',
            f"聊天记录时间：{rec.get('chat_recorded_at') or '未知'}",
            f"现实事件时间：{rec.get('occurred_at') or '未核验 / 未提供'}",
            f"项目：{rec.get('project_label') or '未归类'}",
            f"来源类别：{label}",
            f"说话者：{rec.get('source_role','unknown')}",
            f"可信状态：{rec.get('fact_status','候选')}",
            f"来源引用：{rec.get('source_ref','')}",
            '\n原始文本 / 历史摘要：\n'+evidence,
            '\n说明：聊天记录仅用于重建讨论轨迹，未经独立确认不视为已完成的现实经历。',
        ])
        self.detail.setPlainText(text)

__all__ = ['ChatTrajectoryPanel']
