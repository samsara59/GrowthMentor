"""Mao Zedong / Selected Works research panel nested under historical sources."""
from __future__ import annotations

import json
import math

from app.desktop.signoff_mode import p8_signoff_mode

from PySide6.QtCore import QThread, QTimer, Signal, Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from app.desktop.data import ROOT
from app.mao_rsi.engine import MaoRSIService


class RSICycleRing(QWidget):
    """Shows true observable stages, not a simulated timer/progress bar."""

    STAGES = (
        ("观察", "observe"), ("检索", "retrieve"),
        ("假设", "hypothesis"), ("实践", "practice"),
        ("评估", "evaluate"), ("更新", "update"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stage = "idle"
        self.setMinimumSize(340, 250)

    def set_stage(self, stage):
        self.stage = str(stage)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() * .5, self.height() * .5
        radius = min(self.height() * .32, self.width() * .34)
        node_radius = 29.0
        pts = []
        for i in range(len(self.STAGES)):
            a = -math.pi / 2 + 2 * math.pi * i / len(self.STAGES)
            pts.append(QPointF(cx + radius * math.cos(a), cy + radius * math.sin(a)))
        painter.setPen(QPen(QColor("#AFC4B6"), 2))
        painter.setBrush(QColor("#AFC4B6"))
        for i, start in enumerate(pts):
            end = pts[(i + 1) % len(pts)]
            dx, dy = end.x()-start.x(), end.y()-start.y()
            length = max(1., math.hypot(dx, dy))
            ux, uy = dx/length, dy/length
            a = QPointF(start.x()+ux*(node_radius+2), start.y()+uy*(node_radius+2))
            b = QPointF(end.x()-ux*(node_radius+5), end.y()-uy*(node_radius+5))
            painter.drawLine(a, b)
            tip = QPolygonF([
                b, QPointF(b.x()-ux*10-uy*4, b.y()-uy*10+ux*4),
                QPointF(b.x()-ux*10+uy*4, b.y()-uy*10-ux*4)
            ])
            painter.drawPolygon(tip)
        painter.setPen(QColor("#244638"))
        painter.setFont(QFont("Microsoft YaHei", 15, QFont.Weight.Bold))
        painter.drawText(QRectF(cx-55, cy-24, 110, 48), Qt.AlignmentFlag.AlignCenter, "认知 RSI")
        for p, (label, key) in zip(pts, self.STAGES):
            color = "#17875B" if self.stage == key else "#EAF2EC"
            if self.stage == "done" and key == "update":
                color = "#15803d"
            painter.setBrush(QBrush(QColor(color)))
            painter.setPen(QPen(QColor("#9CCFB0") if self.stage == key else QColor("#CAD8CF"), 2))
            painter.drawEllipse(p, node_radius, node_radius)
            painter.setFont(QFont("Microsoft YaHei", 10, QFont.Weight.DemiBold))
            painter.setPen(QColor("#315343"))
            painter.drawText(QRectF(p.x()-node_radius, p.y()-node_radius, node_radius*2, node_radius*2),
                             Qt.AlignmentFlag.AlignCenter, label)
        painter.end()


class MaoRSIJob(QThread):
    completed = Signal(dict)
    failed = Signal(str)
    phase = Signal(str)

    def __init__(self, operation: str, payload: dict | None = None, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.payload = payload or {}
        self.setObjectName(f"MaoRSIJob:{operation}")

    def run(self):
        try:
            service = MaoRSIService(ROOT)
            # GM_MAO_IMPORT_GUI_V1
            if self.operation == "sync_sources":
                result = {"status": "corpus_indexed", "sync": service.sync_sources(), "message": "\u539f\u8457\u7d22\u5f15\u5df2\u5237\u65b0"}
            elif self.operation == "manual":
                result = service.run_from_text(self.payload.get("text", ""), progress=self.phase.emit)
            elif self.operation == "auto":
                result = service.run_from_latest_interaction(progress=self.phase.emit)
            elif self.operation == "approve":
                result = service.approve_candidate(self.payload.get("cycle_id", ""),
                                                   self.payload.get("note", ""))
            elif self.operation == "rollback":
                result = service.rollback_latest_method()
            else:
                raise ValueError("未知毛选 RSI 操作")
            result["status_snapshot"] = service.status()
            result["history_snapshot"] = service.history(8)
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {str(exc)[:700]}")


class MaoRSIPanel(QWidget):
    """One problem box, one run action, one opt-in auto-cycle switch."""

    AUTO_INTERVAL_MS = 10 * 60 * 1000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: MaoRSIJob | None = None
        self.busy = False
        self.current_cycle_id = ""
        self.last_status: dict = {}
        self.signoff = p8_signoff_mode()

        self.timer = QTimer(self)
        self.timer.setInterval(self.AUTO_INTERVAL_MS)
        self.timer.timeout.connect(self._auto_tick)

        root = QVBoxLayout(self)
        intro = QLabel(
            "本专题归属于“历史人物与史料 / 毛泽东”人物档案。毛选原文只读索引；模型只生成有出处的方法假设。"
            "真实实践反馈由你补充，独立评估通过后仍需人工采纳，才形成有效方法版本。"
            "专题运行账本独立保存，不修改原 PDF、个人记忆或通用 P5/P6/P7。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        self.loop_ring = RSICycleRing(self)
        root.addWidget(self.loop_ring)

        self.source_status = QLabel("毛选资料库：读取状态中…")
        self.source_status.setWordWrap(True)
        root.addWidget(self.source_status)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "输入当前真实问题；完成实践后，以“实践反馈：……”开头输入实际结果。\n"
            "留空则读取 GrowthMentor 最近保存的一轮对话。"
        )
        self.input.setMaximumHeight(105)
        root.addWidget(self.input)

        controls = QHBoxLayout()
        self.run_button = QPushButton("运行一轮")
        self.import_button = QPushButton("\u5bfc\u5165\u4e66\u7c4d\u539f\u6587")
        self.import_button.clicked.connect(lambda: self._start_job("sync_sources"))
        self.auto_toggle = QCheckBox("自动循环（每 10 分钟检查新对话）")
        self.run_button.clicked.connect(self.run_once)
        self.auto_toggle.toggled.connect(self.set_auto)
        controls.addWidget(self.run_button)
        controls.addWidget(self.import_button)
        controls.addWidget(self.auto_toggle)
        controls.addStretch(1)
        root.addLayout(controls)

        self.status_label = QLabel("等待运行。自动循环默认关闭。")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.result_view = QPlainTextEdit()
        self.result_view.setReadOnly(True)
        self.result_view.setPlaceholderText("本轮流程、原文出处、方法假设、实践反馈和独立评估将在这里显示。")
        root.addWidget(self.result_view, 3)

        review_controls = QHBoxLayout()
        self.approve_button = QPushButton("采纳本轮改进")
        self.rollback_button = QPushButton("回滚最近版本")
        self.approve_button.setVisible(False)
        self.rollback_button.setVisible(False)
        self.approve_button.clicked.connect(self.approve_current)
        self.rollback_button.clicked.connect(self.rollback_latest)
        review_controls.addWidget(self.approve_button)
        review_controls.addWidget(self.rollback_button)
        review_controls.addStretch(1)
        root.addLayout(review_controls)

        self.history_view = QPlainTextEdit()
        self.history_view.setReadOnly(True)
        self.history_view.setMaximumHeight(125)
        self.history_view.setPlaceholderText("历史 RSI 轮次与方法版本")
        root.addWidget(self.history_view)

        self._set_busy(False)
        self.refresh_status()
        if self.signoff:
            self.run_button.setEnabled(False)
            self.import_button.setEnabled(False)
            self.auto_toggle.setEnabled(False)
            self.approve_button.setEnabled(False)
            self.rollback_button.setEnabled(False)
            self.input.setReadOnly(True)
            self.status_label.setText("只读签收模式：不执行索引、模型调用或数据库更新。")

    def refresh_status(self):
        try:
            service = MaoRSIService(ROOT)
            status = service.status()
            history = service.history(8)
            self._render_status(status)
            self._render_history(history)
        except Exception as exc:
            self.source_status.setText(f"毛选 RSI 状态读取失败：{type(exc).__name__}: {exc}")

    def _render_status(self, status: dict):
        # Chinese UI labels; backend IDs remain unchanged.
        status = dict(status)
        status["person_id"] = "\u6bdb\u6cfd\u4e1c"
        status["knowledge_category"] = "\u5386\u53f2\u4eba\u7269\u539f\u8457\u4e0e\u65b9\u6cd5\u7814\u7a76"
        status["source_dir"] = str(MaoRSIService(ROOT).source_dir)
        self.last_status = status
        source_count = status.get("sources", 0)
        chunk_count = status.get("chunks", 0)
        active = status.get("active_methods", 0)
        pending = status.get("awaiting_practice", 0)
        review = status.get("pending_review", 0)
        self.source_status.setText(
            f"人物归属：{status.get('person_id', 'mao_zedong')} · "
            f"知识类别：{status.get('knowledge_category', 'historical_figures_sources')}\n"
            f"资料目录：{status.get('source_dir', '')}\n"
            f"当前来源 {status.get('current_sources', 0)} · 历史来源版本 {source_count} · 原文片段 {chunk_count} · "
            f"等待实践反馈 {pending} · 待采纳候选 {review} · 有效方法版本 {active}"
        )
        self.rollback_button.setVisible(active > 0)

    def _render_history(self, history: dict):
        lines = ["最近 RSI 轮次："]
        for item in history.get("cycles", []):
            candidate = item.get("candidate") or {}
            name = candidate.get("method_name") or "未形成方法候选"
            lines.append(
                f"{item.get('created_at','')} | {item.get('status','')} | "
                f"{name} | {str(item.get('question',''))[:70]}"
            )
        lines.append("\n方法版本：")
        for item in history.get("methods", []):
            lines.append(
                f"{item.get('method_name','')} v{item.get('version_no','?')} "
                f"[{item.get('status','')}] | {item.get('created_at','')}"
            )
        self.history_view.setPlainText("\n".join(lines))

    def _set_busy(self, busy: bool):
        self.busy = busy
        self.run_button.setEnabled(not busy)
        self.auto_toggle.setEnabled(not busy or self.auto_toggle.isChecked())
        self.input.setReadOnly(busy)
        self.approve_button.setEnabled(not busy)
        self.rollback_button.setEnabled(not busy)
        if busy:
            self.status_label.setText("正在执行本轮毛选认知 RSI；不会写入原文或个人记忆数据库。")

    def _start_job(self, operation: str, payload: dict | None = None):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self.busy:
            return
        self._set_busy(True)
        self.job = MaoRSIJob(operation, payload, self)
        self.job.phase.connect(self.loop_ring.set_stage)
        self.job.completed.connect(self._job_completed)
        self.job.failed.connect(self._job_failed)
        self.job.finished.connect(self._job_finished)
        self.job.start()

    def run_once(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self.signoff: return
        self.loop_ring.set_stage("observe")
        self._start_job("manual", {"text": self.input.toPlainText()})

    def set_auto(self, enabled: bool):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self.signoff:
            self.timer.stop()
            return
        if enabled:
            self.timer.start()
            self.status_label.setText("自动循环已开启：每 10 分钟只检查新对话；不会自动采纳候选。")
            self._start_job("auto")
        else:
            self.timer.stop()
            self.status_label.setText("自动循环已暂停。")

    def _auto_tick(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        if not self.signoff and not self.busy and self.auto_toggle.isChecked():
            self._start_job("auto")

    def approve_current(self):
        if self.signoff or not self.current_cycle_id or self.busy:
            return
        answer = QMessageBox.question(
            self, "采纳毛选方法候选",
            "独立评估已通过。是否将本轮候选保存为新的有效方法版本？\n"
            "原版本会保留，可在回滚时恢复。",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_job("approve", {"cycle_id": self.current_cycle_id})

    def rollback_latest(self):
        if self.signoff or self.busy:
            return
        answer = QMessageBox.question(
            self, "回滚毛选方法版本",
            "是否回滚最近采纳的方法版本？如果存在上一版本，将恢复上一版本。",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_job("rollback")

    def _job_completed(self, result: dict):
        status = result.get("status", "unknown")
        cycle_id = result.get("cycle_id") or result.get("cycle_id", "")
        if cycle_id:
            self.current_cycle_id = cycle_id
        if status == "evaluated_ready":
            self.loop_ring.set_stage("update")
            self.status_label.setText("独立评估通过：候选等待你采纳；尚未修改有效方法版本。")
            self.approve_button.setVisible(True)
        elif status == "accepted":
            self.loop_ring.set_stage("done")
            self.status_label.setText("已采纳：新方法版本已保存，可追溯并可回滚。")
            self.approve_button.setVisible(False)
        elif status == "awaiting_practice":
            self.loop_ring.set_stage("practice")
            self.status_label.setText("已形成方法假设，等待你在真实任务中实践并提交“实践反馈：…”。")
            self.approve_button.setVisible(False)
        elif status == "evaluated_revise":
            self.loop_ring.set_stage("evaluate")
            self.status_label.setText("实践结果不支持当前假设；已保留失败证据，未采纳。")
            self.approve_button.setVisible(False)
        elif status == "evaluated_insufficient":
            self.status_label.setText("实践证据不足；候选保留为待补充，不允许采纳。")
            self.approve_button.setVisible(False)
        elif status == "not_applicable":
            self.status_label.setText("本轮判断为不适用：系统没有强行套用毛选方法。")
            self.approve_button.setVisible(False)
        elif status == "no_evidence":
            self.status_label.setText("没有检索到足够相关的原文证据；本轮不生成方法建议。")
            self.approve_button.setVisible(False)
        elif status == "duplicate":
            self.status_label.setText("最近一轮对话已经处理过，没有重复运行。")
            self.approve_button.setVisible(False)
        elif status == "no_new_input":
            self.status_label.setText("没有发现新的 GrowthMentor 对话；可输入当前问题后运行。")
            self.approve_button.setVisible(False)
        elif status == "rolled_back":
            self.loop_ring.set_stage("done")
            self.status_label.setText("已回滚最近版本；上一有效版本已恢复（若存在）。")
            self.approve_button.setVisible(False)
        elif status == "generation_failed":
            self.status_label.setText("候选生成失败；错误已记录，本轮没有采纳任何改进。")
            self.approve_button.setVisible(False)
        elif status == "evaluation_failed":
            self.status_label.setText("独立评估失败；本轮不允许采纳。")
            self.approve_button.setVisible(False)
        else:
            self.status_label.setText(str(result.get("message") or status))

        self.result_view.setPlainText(self._format_result(result))
        status_snapshot = result.get("status_snapshot")
        history_snapshot = result.get("history_snapshot")
        if status_snapshot:
            self._render_status(status_snapshot)
        else:
            self.refresh_status()
        if history_snapshot:
            self._render_history(history_snapshot)
        else:
            self.refresh_status()
        if status == "accepted":
            self.approve_button.setVisible(False)

    def _format_result(self, result: dict) -> str:
        lines = ["【RSI 流程】观察 → 原文检索 → 方法假设 → 真实实践 → 独立评估 → 版本更新/回滚"]
        lines.append(f"【状态】{result.get('status', 'unknown')}")
        if result.get("message"):
            lines.append(f"【说明】{result['message']}")
        if result.get("error"):
            lines.append(f"【错误】{result['error']}")
        candidate = result.get("candidate") or {}
        if candidate:
            lines.extend([
                "", "【方法候选】", f"方法：{candidate.get('method_name','')}",
                f"问题重构：{candidate.get('problem_reframing','')}",
                f"原文思想：{candidate.get('source_grounded_principle','')}",
                f"迁移假设：{candidate.get('transfer_hypothesis','')}",
                f"实践动作：{candidate.get('practice_action','')}",
                f"预期观察：{candidate.get('expected_observation','')}",
                f"适用条件：{'；'.join(candidate.get('conditions', []))}",
                f"适用边界：{'；'.join(candidate.get('limitations', []))}",
                f"提醒：{candidate.get('caution','')}",
            ])
        evidence = result.get("evidence") or candidate.get("evidence_refs") or []
        if evidence:
            lines.extend(["", "【原文出处】"])
            for item in evidence:
                page = item.get("page_number", 0)
                page_text = f"第 {page} 页" if page else "文本"
                lines.append(f"- {item.get('file_name','')} · {page_text} · {item.get('evidence_id','')}")
                lines.append(f"  {item.get('excerpt','')}")
        evaluation = result.get("evaluation") or {}
        if evaluation:
            lines.extend([
                "", "【独立评估】", f"结论：{evaluation.get('outcome','')}",
                f"评分：{evaluation.get('score','')}/5", f"理由：{evaluation.get('reason','')}",
                f"优点：{'；'.join(evaluation.get('strengths', []))}",
                f"不足：{'；'.join(evaluation.get('weaknesses', []))}",
                f"回归风险：{'；'.join(evaluation.get('regression_risks', []))}",
                f"与旧版本比较：{evaluation.get('comparison_to_previous','')}",
                f"下一步测试：{evaluation.get('next_test','')}",
                str(evaluation.get("scope_note", "")),
            ])
        if result.get("version_id"):
            lines.extend(["", "【版本更新】", f"版本：v{result.get('version_no')}",
                          f"版本 ID：{result.get('version_id')}"])
        if result.get("restored_version_id") is not None:
            lines.extend(["", "【回滚】", f"恢复版本：{result.get('restored_version_id') or '无上一版本'}"])
        sync = result.get("sync") or {}
        if sync:
            lines.extend(["", "【资料同步】",
                          f"新增索引：{sync.get('indexed', 0)} · 未变化：{sync.get('unchanged', 0)} · "
                          f"新增片段：{sync.get('chunks_added', 0)}"])
            for item in sync.get("errors", []):
                lines.append(f"索引失败：{item.get('file')}: {item.get('error')}")
        return "\n".join(lines)

    def _job_failed(self, error: str):
        self.status_label.setText("毛选 RSI 操作失败；未采纳候选。")
        QMessageBox.warning(self, "毛选 RSI 失败", error)

    def _job_finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._set_busy(False)
        if self.job is not None:
            self.job.deleteLater()
            self.job = None
        if self.auto_toggle.isChecked() and not self.timer.isActive():
            self.timer.start()
