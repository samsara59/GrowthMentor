"""Small presentation-only widgets for the P1 unified desktop workbench."""
from __future__ import annotations

from app.core.sqlite_utils import readonly_sqlite
import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from app.desktop.workbench_contract import RSI_LOOP


class StatusCard(QFrame):
    def __init__(self, title: str, value: str = "—", detail: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("statusCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(5)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("cardTitle")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("cardValue")
        self.detail_label = QLabel(detail)
        self.detail_label.setObjectName("cardDetail")
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.detail_label)

    def set_value(self, value: str | int, detail: str | None = None) -> None:
        self.value_label.setText(str(value))
        if detail is not None:
            self.detail_label.setText(detail)


# GM_RSI_LOOP_LIVE_V1: all status reads are SQLite read-only.
# GM_RSI_GUI_TEXT_V2_ASCII_SAFE
# GM_RSI_LOOP_LIVE_V1: all status reads are SQLite read-only.
def _gm_read_live_rsi(root):
    """Read existing P5, P10 and monitor logs. No writes or model requests."""
    import json
    import sqlite3
    from pathlib import Path
    from datetime import datetime, timezone

    root = Path(root)
    result = {
        'phase': -1, 'active': False, 'detail': '无可验证的运行阶段',
        'phase_name': '未确认', 'run_state': '无执行证据',
        'candidate_name': '无', 'candidate_id': '', 'candidate_category': '',
        'baseline_name': '未确认原始策略', 'baseline_instruction': '基线内容未取得',
        'problem': '没有关联的真实反馈信息',
        'change': '暂无可展示的候选策略内容',
        'feedback_count': 0, 'generated': 0, 'scored': 0, 'total': 0,
        'experiment_id': '', 'latest_decision': '尚无可用的完成评价',
        'p10': {}, 'note': '观察与诊断阶段暂无逐节点运行记录，不能推测其进度。',
    }
    p10_db = root / 'data' / 'superagent_engine.db'
    if p10_db.is_file():
        try:
            with readonly_sqlite(p10_db, timeout=2, row_factory=None) as con:
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                mapping = {
                    'lineage': 'gm_p10_lineage_v1',
                    'freezes': 'gm_p10_dataset_freezes_v1',
                    'candidates': 'gm_p10_candidates_v1',
                    'evaluations': 'gm_p10_evaluations_v1',
                    'approvals': 'gm_p10_approvals_v1',
                    'rollouts': 'gm_p10_rollouts_v1',
                }
                result['p10'] = {k: con.execute('SELECT COUNT(*) FROM "' + table + '"').fetchone()[0]
                                 if table in tables else None for k, table in mapping.items()}
        except (OSError, sqlite3.Error) as exc:
            result['p10'] = {'error': type(exc).__name__}

    db_path = root / 'data' / 'superagent_rsi.db'
    if not db_path.is_file():
        result['detail'] = 'P5 数据库不存在，无法显示实时进化阶段'
        result['run_state'] = '缺少数据库'
        return result

    def brief(value, length=170):
        if value is None:
            return ''
        value = ' '.join(str(value).split())
        return value[:length] + ('…' if len(value) > length else '')

    try:
        with readonly_sqlite(db_path, timeout=3, query_only=True) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required = {'rsi_experiments_v1','rsi_candidates_v1','rsi_blind_outputs_v1'}
            if not required.issubset(tables):
                result['detail'] = 'P5 评价数据表尚未就绪'
                result['run_state'] = '数据结构缺失'
                return result
            pending = db.execute(
                "SELECT * FROM rsi_experiments_v1 "
                "WHERE status IN ('running','awaiting_blind_review') ORDER BY rowid DESC"
            ).fetchall()
            if len(pending) > 1:
                result['detail'] = '异常：存在多个未完成实验；禁止把它们合并为一轮进度'
                result['run_state'] = '多实验冲突'
                return result

            latest = db.execute(
                "SELECT * FROM rsi_experiments_v1 WHERE status='completed' "
                "ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if latest is not None:
                latest = dict(latest)
                try:
                    m = json.loads(latest.get('result_json') or '{}')
                    verdict = m.get('status')
                    decision = ('通过' if verdict == 'evaluated_pass'
                                else '拒绝' if verdict == 'evaluated_fail' else '结果待核验')
                    gain = m.get('gain')
                    result['latest_decision'] = '实验 ' + brief(latest['experiment_id'], 28) + '：' + decision
                    if isinstance(gain, (int,float)):
                        result['latest_decision'] += ' · 增益 ' + format(gain, '+.3f')
                    result['latest_decision'] += '（仅表示盲评决定，非发布证明）'
                except (ValueError, TypeError):
                    result['latest_decision'] = '最近完成实验的评价数据无法解析'

            if pending:
                exp = dict(pending[0])
                result['experiment_id'] = str(exp.get('experiment_id') or '')
                result['total'] = int(exp.get('case_count') or 0)
                scores = db.execute(
                    "SELECT COUNT(*) AS generated, "
                    "SUM(CASE WHEN COALESCE(reviewed_at,'')<>'' THEN 1 ELSE 0 END) AS scored "
                    "FROM rsi_blind_outputs_v1 WHERE experiment_id=?",
                    (result['experiment_id'],)
                ).fetchone()
                result['generated'] = int(scores['generated'] or 0)
                result['scored'] = int(scores['scored'] or 0)
                cid = str(exp.get('candidate_id') or '')
                result['phase'] = 3 if exp.get('status') == 'running' else 4
                result['phase_name'] = '沙箱 A/B 回答生成' if result['phase'] == 3 else '独立盲评'
                result['detail'] = (f"A/B 输出 {result['generated']}/{result['total']} 组"
                                    if result['phase']==3 else
                                    f"已评分 {result['scored']}/{result['total']} 组；未完成不能发布")
            else:
                row = db.execute(
                    "SELECT * FROM rsi_candidates_v1 WHERE status IN ('draft','evaluation_failed') "
                    "ORDER BY rowid LIMIT 1"
                ).fetchone()
                if row is not None:
                    cid = str(dict(row).get('candidate_id') or '')
                    result['phase'] = 2
                    result['phase_name'] = '候选待实验'
                    result['detail'] = '有候选尚未完成 A/B；等待既有自动调度'
                elif latest is not None:
                    cid = str(latest.get('candidate_id') or '')
                    result['phase'] = 5
                    result['phase_name'] = '最近一次评价已经结束'
                    result['detail'] = '当前没有正在执行的 A/B；不显示虚假动画'
                else:
                    cid = ''
                    result['detail'] = '没有待处理实验或完成评价；观察和诊断暂无可验证的实时事件'
            result['candidate_id'] = cid
            # Name and instruction for the EXACT baseline tied to the selected A/B experiment.
            # Do not substitute a random current active candidate if baseline ID is absent.
            selected_exp = dict(pending[0]) if pending else latest
            baseline_id = str((selected_exp or {}).get('baseline_candidate_id') or '')
            if baseline_id:
                base = db.execute('SELECT * FROM rsi_candidates_v1 WHERE candidate_id=?',
                                  (baseline_id,)).fetchone()
                if base is None:
                    result['baseline_name'] = '基线候选记录未找到：' + baseline_id
                    result['baseline_instruction'] = '不能凭空重建原始策略'
                else:
                    base = dict(base)
                    result['baseline_name'] = brief(base.get('name') or baseline_id, 72)
                    result['baseline_instruction'] = brief(
                        base.get('instruction') or base.get('prompt') or base.get('rationale')
                        or '该候选没有可用的策略说明', 220)
            else:
                result['baseline_name'] = 'Brain 默认基线（未绑定候选 ID）'
                result['baseline_instruction'] = '本表未存储完整默认提示词；不能猜测原始规则'
            if cid:
                row = db.execute('SELECT * FROM rsi_candidates_v1 WHERE candidate_id=?',(cid,)).fetchone()
                if row is not None:
                    cand = dict(row)
                    result['candidate_category'] = str(cand.get('category') or '')
                    result['candidate_name'] = brief(cand.get('name') or cand.get('title') or cid, 75)
                    result['change'] = brief(cand.get('instruction') or cand.get('prompt')
                        or cand.get('rationale') or '候选无明确指令字段，需人工检查原始记录', 220)
                    ids = []
                    try:
                        ids = json.loads(cand.get('source_feedback_ids_json') or '[]')
                    except (ValueError, TypeError):
                        pass
                    if isinstance(ids, list):
                        result['feedback_count'] = len(ids)
                        if ids and 'rsi_feedback_v1' in tables:
                            feedback = db.execute('SELECT * FROM rsi_feedback_v1 WHERE feedback_id=?',
                                                  (str(ids[0]),)).fetchone()
                            if feedback is not None:
                                obj = dict(feedback)
                                text = obj.get('observation') or obj.get('actual_behavior')
                                result['problem'] = brief(text or '关联反馈没有填写具体问题', 155)
                    if result['problem'] == '没有关联的真实反馈信息':
                        result['problem'] = brief(cand.get('rationale') or '没有关联的反馈内容，不能推断改进原因', 155)
    except (OSError, sqlite3.Error) as exc:
        result['phase'] = -1
        result['active'] = False
        result['detail'] = '读取 P5 数据失败：' + type(exc).__name__
        result['run_state'] = '读取失败'
        return result

    # The P5 queued status alone does not prove a Gateway is actively running.
    if result['phase'] in (3, 4):
        result['run_state'] = '待继续 / 未确认正在运行'
        log = root / 'reports' / 'rsi_auto_watch' / 'monitor.jsonl'
        try:
            if log.is_file():
                with log.open('rb') as fh:
                    fh.seek(max(0, log.stat().st_size - 98304))
                    records = fh.read().decode('utf-8',errors='replace').splitlines()
                latest_heartbeat = None
                last_stop = None
                for line in records:
                    try:
                        event = json.loads(line)
                        ts = str(event.get('timestamp') or '')
                        when = datetime.fromisoformat(ts.replace('Z','+00:00'))
                        if when.tzinfo is None:
                            when = when.replace(tzinfo=timezone.utc)
                        name = event.get('event')
                        if name == 'blind_review_heartbeat':
                            latest_heartbeat = when
                        elif name in ('iteration_finished','iteration_failed'):
                            last_stop = when
                    except (ValueError,TypeError,KeyError):
                        pass
                if latest_heartbeat:
                    age = (datetime.now(timezone.utc) - latest_heartbeat).total_seconds()
                    if 0 <= age <= 45 and (last_stop is None or latest_heartbeat > last_stop):
                        result['active'] = True
                        result['run_state'] = '检测到新鲜 Gateway 心跳（不代表本案例已完成）'
        except (OSError,ValueError):
            pass
    elif result['phase'] == 2:
        result['run_state'] = '等待既有定时任务'
    elif result['phase'] == 5:
        result['run_state'] = '已结束，非当前运行阶段'
    return result


class _GMRsiCircularCanvas(QWidget):
    """A directed 7-stage CLOSED loop. Orange is an evidenced stage, not proof of activity."""
    # GM_RSI_CIRCULAR_V6
    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSizePolicy
        self.phase = -1
        self.live = False
        self.pulse = 0.0
        self.setMinimumSize(290, 295)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setObjectName('rsiCycleRing')

    def set_state(self, phase, live, pulse):
        self.phase = int(phase)
        self.live = bool(live)
        self.pulse = float(pulse)
        self.update()

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QBrush
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor('#F7FAF7'))
        cx,cy=w/2.0,h/2.0
        n=len(RSI_LOOP)
        if n != 7:
            p.setPen(QColor('#B45309'))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'RSI 阶段数量不符合预期')
            p.end()
            return
        box_w = min(105.0, max(76.0, w*.25))
        box_h = 34.0
        radius = min((w-box_w-28)/2.0, (h-box_h-55)/2.0, 148.0)
        radius = max(radius, 50.0)
        nodes=[]
        for i in range(n):
            angle=math.radians(-90.0+360.0*i/n)
            nodes.append(QPointF(cx+radius*math.cos(angle),cy+radius*math.sin(angle)))

        # EXACTLY seven directed links, including last -> first: a real closed cycle.
        for i in range(n):
            a,b=nodes[i],nodes[(i+1)%n]
            dx,dy=b.x()-a.x(),b.y()-a.y()
            d=max(math.hypot(dx,dy),1)
            ux,uy=dx/d,dy/d
            border_x=(box_w/2.0)/max(abs(ux),1e-5)
            border_y=(box_h/2.0)/max(abs(uy),1e-5)
            trim=min(min(border_x,border_y)+5.0,d*.39)
            start=QPointF(a.x()+ux*trim,a.y()+uy*trim)
            end=QPointF(b.x()-ux*trim,b.y()-uy*trim)
            current = ((i+1)%n)==self.phase
            c=QColor('#168A5A' if current else '#B9CABE')
            p.setPen(QPen(c,2.5 if current else 1.6))
            p.drawLine(start,end)
            p.setPen(QPen(c,1))
            p.setBrush(QBrush(c))
            p.drawPolygon(QPolygonF([end,
                QPointF(end.x()-ux*8-uy*3.5,end.y()-uy*8+ux*3.5),
                QPointF(end.x()-ux*8+uy*3.5,end.y()-uy*8-ux*3.5)]))
            if current and self.live:
                t=min(1.0,max(0.0,self.pulse))
                moving=QPointF(start.x()*(1-t)+end.x()*t,
                               start.y()*(1-t)+end.y()*t)
                p.setBrush(QColor('#E6F5EB'))
                p.setPen(QPen(QColor('#A8D5B9'),1))
                p.drawEllipse(moving,4.6,4.6)

        font=QFont()
        font.setPointSize(9)
        font.setBold(True)
        p.setFont(font)
        for i,pt in enumerate(nodes):
            active=i==self.phase
            rect=QRectF(pt.x()-box_w/2.0,pt.y()-box_h/2.0,box_w,box_h)
            p.setBrush(QColor('#E9F6ED' if active and self.live else
                              '#E4F2E8' if active else '#FFFFFF'))
            p.setPen(QPen(QColor('#168A5A' if active else '#C9D9CE'),
                          2.2 if active else 1.2))
            p.drawRoundedRect(rect,7.0,7.0)
            p.setPen(QColor('#1C5A3C' if active else '#526B5D'))
            p.drawText(rect,Qt.AlignmentFlag.AlignCenter,str(RSI_LOOP[i]))

        p.setPen(QColor('#244638'))
        titlefont=QFont()
        titlefont.setPointSize(10)
        titlefont.setBold(True)
        p.setFont(titlefont)
        p.drawText(QRectF(cx-87,cy-24,174,24),
                   Qt.AlignmentFlag.AlignCenter,'自主 RSI 闭环')
        infofont=QFont()
        infofont.setPointSize(8)
        infofont.setBold(False)
        p.setFont(infofont)
        p.setPen(QColor('#7B8F84'))
        p.drawText(QRectF(cx-104,cy+4,208,22),
                   Qt.AlignmentFlag.AlignCenter,
                   '正在执行' if self.live else '等待真实运行事件')
        p.end()

class RSILoopWidget(QWidget):
    """Compact RSI state and strategy comparison; all data are read-only."""
    # GM_RSI_CIRCULAR_V6
    def __init__(self, parent=None):
        super().__init__(parent)
        from pathlib import Path
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import (
            QLabel, QFrame, QHBoxLayout, QVBoxLayout, QProgressBar,
            QPushButton, QPlainTextEdit, QSizePolicy, QBoxLayout,
        )
        from app.desktop.data import ROOT

        self.root = Path(ROOT)
        self.setObjectName('rsiLoop')
        self.setMinimumWidth(570)
        self.setMinimumHeight(410)
        self.setMaximumHeight(490)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._gm_state = {'phase': -1, 'active': False, 'detail': '读取中'}
        self._gm_pulse = 0.0
        self._gm_tick = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        # 1. Primary object + verifiable execution state
        heading = QHBoxLayout()
        heading.setSpacing(12)
        self.object_title = QLabel('改进对象：Mentor 回答策略')
        self.object_title.setStyleSheet('color:#244638;font-size:14px;font-weight:700;')
        self.object_title.setWordWrap(False)
        heading.addWidget(self.object_title, 2)
        self.state_title = QLabel('读取中')
        self.state_title.setStyleSheet('color:#8B6C22;font-weight:600;')
        self.state_title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        heading.addWidget(self.state_title, 3)
        outer.addLayout(heading)

        # 2. Directed, closed circular 7-node graph; right-side evidence panel.
        self.main_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.main_row.setSpacing(14)
        self.ring = _GMRsiCircularCanvas(self)
        self.main_row.addWidget(self.ring, 4)
        self.evidence_panel = QWidget(self)
        right_col = QVBoxLayout(self.evidence_panel)
        right_col.setContentsMargins(4, 3, 4, 3)
        right_col.setSpacing(5)
        self.main_row.addWidget(self.evidence_panel, 6)
        outer.addLayout(self.main_row, 1)

        # 3. Current verifiable progress
        progress_row = QHBoxLayout()
        self.progress_title = QLabel('实验进度：无记录')
        self.progress_title.setStyleSheet('color:#526B5D;font-size:12px;')
        progress_row.addWidget(self.progress_title, 2)
        self.execution_hint = QLabel('只根据真实事件显示运行状态')
        self.execution_hint.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.execution_hint.setStyleSheet('color:#87988D;font-size:11px;')
        progress_row.addWidget(self.execution_hint, 3)
        right_col.addLayout(progress_row)
        self.bar = QProgressBar()
        self.bar.setMinimum(0)
        self.bar.setMaximum(1)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(9)
        self.bar.setStyleSheet(
            'QProgressBar {background:#E8F0EA;border:0;border-radius:4px;}'
            'QProgressBar::chunk {background:#168A5A;border-radius:4px;}'
        )
        right_col.addWidget(self.bar)

        # 4. Symmetric baseline and candidate cards
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self._baseline_card, self.baseline_name, self.baseline_summary = self._make_card(
            'Baseline · 原始策略', '#87988D', QFrame, QLabel, QVBoxLayout)
        self._candidate_card, self.candidate_name, self.candidate_summary = self._make_card(
            'Candidate · 改进候选', '#168A5A', QFrame, QLabel, QVBoxLayout)
        cards.addWidget(self._baseline_card, 1)
        cards.addWidget(self._candidate_card, 1)
        right_col.addLayout(cards)

        self.diff_title = QLabel('策略差异：等待读取')
        self.diff_title.setWordWrap(True)
        self.diff_title.setStyleSheet('font-size:12px;color:#8B6C22;')
        self.diff_title.setMaximumHeight(43)
        right_col.addWidget(self.diff_title)
        self.problem_title = QLabel('修改依据：等待读取')
        self.problem_title.setWordWrap(True)
        self.problem_title.setMaximumHeight(36)
        self.problem_title.setStyleSheet('font-size:11px;color:#74887D;')
        right_col.addWidget(self.problem_title)
        self.outcome_title = QLabel('最近完成实验：等待读取')
        self.outcome_title.setWordWrap(True)
        self.outcome_title.setMaximumHeight(40)
        self.outcome_title.setStyleSheet('font-size:12px;color:#355B47;font-weight:600;')
        right_col.addWidget(self.outcome_title)

        # 5. Full text on demand, NOT in the dashboard by default
        controls = QHBoxLayout()
        self.details_button = QPushButton('查看完整策略和证据')
        self.details_button.setStyleSheet(
            'QPushButton {color:#526B5D;background:#F2F7F3;border:1px solid #D8E5DC;'
            'border-radius:5px;padding:5px 10px;text-align:left;}'
        )
        self.details_button.clicked.connect(self._toggle_details)
        controls.addWidget(self.details_button)
        controls.addStretch(1)
        right_col.addLayout(controls)
        self.details_text = QPlainTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setMaximumHeight(128)
        self.details_text.setStyleSheet('background:#FBFDFC;color:#526B5D;border:1px solid #DCE8DF;')
        self.details_text.setVisible(False)
        right_col.addWidget(self.details_text)
        right_col.addStretch(1)

        self._gm_poll_timer = QTimer(self)
        self._gm_poll_timer.setInterval(5000)
        self._gm_poll_timer.timeout.connect(self._gm_poll)
        self._gm_anim_timer = QTimer(self)
        self._gm_anim_timer.setInterval(360)
        self._gm_anim_timer.timeout.connect(self._gm_animate)
        # Status is refreshed only when the user opens the RSI workspace or
        # explicitly requests a refresh; construction never starts polling.
        self._gm_state["detail"] = "点击“刷新 RSI 总状态”读取"
        self._show_state()

    def refresh_state(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._gm_poll()

    def _make_card(self, heading, accent, QFrame, QLabel, QVBoxLayout):
        card = QFrame(self)
        card.setStyleSheet('QFrame {background:#F8FBF9;border:1px solid #E1EBE4;border-radius:7px;}')
        body = QVBoxLayout(card)
        body.setContentsMargins(10, 7, 10, 7)
        body.setSpacing(3)
        title = QLabel(heading)
        title.setStyleSheet('color:'+accent+';font-size:11px;border:0;')
        body.addWidget(title)
        name = QLabel('未读取')
        name.setWordWrap(True)
        name.setMaximumHeight(35)
        name.setStyleSheet('color:#2D4F3E;font-weight:700;font-size:12px;border:0;')
        body.addWidget(name)
        summary = QLabel('尚无可核验规则')
        summary.setWordWrap(True)
        summary.setMaximumHeight(53)
        summary.setStyleSheet('color:#7B8D82;font-size:11px;border:0;')
        body.addWidget(summary)
        return card, name, summary

    @staticmethod
    def _short(value, limit=110):
        s = ' '.join(str(value or '').split())
        return s[:limit] + ('…' if len(s)>limit else '')

    @staticmethod
    def _rules(value):
        s=str(value or '').replace('【失败证据驱动的修订】', '\n【失败证据驱动的修订】')
        s=s.replace('[Failed A/B remediation v1]', '\n[Failed A/B remediation v1]')
        return [x.strip() for x in s.splitlines() if x.strip()]

    def _real_diff(self, base, candidate):
        b=self._rules(base)
        c=self._rules(candidate)
        add=[x for x in c if x not in b]
        remove=[x for x in b if x not in c]
        if not b or not c:
            return '策略差异：原文不完整，不能推测规则变化'
        if not add and not remove:
            return '策略差异：没有检测到可区别的规则文本'
        pieces=[]
        if add:
            pieces.append('新增/调整：'+self._short(add[-1],78))
        if remove:
            pieces.append('注意：'+str(len(remove))+' 条基线规则没有在新候选中完整保留')
        else:
            pieces.append('原有规则已保留')
        return '策略差异：'+'；'.join(pieces)

    def _gm_poll(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        try:
            state = _gm_read_live_rsi(self.root)
        except Exception as exc:
            state = {'phase':-1,'active':False,'phase_name':'无法读取','run_state':type(exc).__name__,
                     'detail':'状态读取错误'}
        self._gm_state=state
        self._show_state()
        if bool(state.get('active')):
            if not self._gm_anim_timer.isActive():
                self._gm_anim_timer.start()
        else:
            self._gm_anim_timer.stop()
            self._gm_tick=0

    def _gm_animate(self):
        if self._gm_state.get('active'):
            self._gm_tick += 1
            self._show_steps()

    def _show_steps(self):
        self.ring.set_state(self._gm_state.get('phase', -1),
                            self._gm_state.get('active', False),
                            (self._gm_tick % 12)/12.0)

    def _show_state(self):
        state=self._gm_state
        cat=str(state.get('candidate_category') or '').upper()
        self.object_title.setText('进化对象：Mentor 回答策略'+(' · '+cat if cat else ''))
        phase=str(state.get('phase_name') or '未确认')
        live=bool(state.get('active'))
        self.state_title.setText(('执行中 · ' if live else '等待/静止 · ')+phase)
        self.state_title.setStyleSheet('color:'+('#168A5A' if live else '#8B6C22')+';font-weight:600;')
        self._show_steps()
        phase_no=int(state.get('phase',-1))
        total=int(state.get('total') or 0)
        scored=int(state.get('scored') or 0)
        generated=int(state.get('generated') or 0)
        if phase_no == 4 and total:
            count=min(scored,total)
            self.progress_title.setText('独立盲评：'+str(count)+' / '+str(total)+' 组已评分')
            self.bar.setMaximum(total)
            self.bar.setValue(count)
        elif phase_no == 3 and total:
            count=min(generated,total)
            self.progress_title.setText('A/B 生成：'+str(count)+' / '+str(total)+' 组已保存')
            self.bar.setMaximum(total)
            self.bar.setValue(count)
        else:
            self.progress_title.setText(self._short(state.get('detail') or '未发现活动实验',94))
            self.bar.setMaximum(1)
            self.bar.setValue(0)
        self.execution_hint.setText('已检测到新鲜执行心跳' if live else
                                    '没有新鲜执行心跳，不显示模拟进度')
        self.baseline_name.setText(self._short(state.get('baseline_name') or '未确认',65))
        self.candidate_name.setText(self._short(state.get('candidate_name') or '尚无候选',65))
        base=str(state.get('baseline_instruction') or '')
        proposed=str(state.get('change') or '')
        self.baseline_summary.setText(self._short(base,128))
        self.candidate_summary.setText(self._short(proposed,128))
        self.baseline_summary.setToolTip(base)
        self.candidate_summary.setToolTip(proposed)
        self.diff_title.setText(self._short(self._real_diff(base,proposed),180))
        self.problem_title.setText('修改依据：'+self._short(state.get('problem') or '缺少真实反馈记录',130))
        last=str(state.get('latest_decision') or '尚无完成盲评')
        self.outcome_title.setText('最近完成的实验：'+self._short(last,135))
        if '增益 -' in last or '拒绝' in last:
            self.outcome_title.setStyleSheet('font-size:12px;color:#B45309;font-weight:700;')
        else:
            self.outcome_title.setStyleSheet('font-size:12px;color:#355B47;font-weight:600;')
        self.details_text.setPlainText(
            '当前实验：'+str(state.get('experiment_id') or '无')+'\n'
            '原始策略：'+str(state.get('baseline_name') or '未知')+'\n'+base+'\n\n'
            '改进候选：'+str(state.get('candidate_name') or '未知')+'\n'+proposed+'\n\n'
            '真实反馈：'+str(state.get('problem') or '未知')+'\n'
            '实验状态：'+str(state.get('run_state') or '未知')+'\n'
            '当前阶段：'+phase+'\n'
            '最近完成实验：'+last
        )

    def _toggle_details(self):
        expanded = not self.details_text.isVisible()
        self.details_text.setVisible(expanded)
        narrow = self.width() < 850
        self.setMaximumHeight((920 if expanded else 755) if narrow else
                              (650 if expanded else 490))
        self.details_button.setText('收起完整策略和证据' if expanded else '查看完整策略和证据')

    def resizeEvent(self, event):
        from PySide6.QtWidgets import QBoxLayout
        super().resizeEvent(event)
        narrow = self.width() < 850
        self.main_row.setDirection(QBoxLayout.Direction.TopToBottom if narrow else
                                   QBoxLayout.Direction.LeftToRight)
        expanded = self.details_text.isVisible()
        self.setMinimumHeight(580 if narrow else 410)
        self.setMaximumHeight((920 if expanded else 755) if narrow else
                              (650 if expanded else 490))
        self.ring.setMinimumHeight(285 if narrow else 350)
        self.ring.setMaximumHeight(335 if narrow else 470)
