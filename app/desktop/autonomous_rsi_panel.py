"""GUI for event-driven, policy-bounded autonomous RSI."""
from __future__ import annotations

import json
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QPlainTextEdit, QVBoxLayout, QWidget,
)

from app.desktop.data import ROOT
from app.desktop.gateway_jobs import CopiedPayloadQThread
from app.desktop.gateway_protocol import invoke_gateway
from app.desktop.signoff_mode import p8_signoff_mode
from app.desktop.rsi_history_widget import RSIHistoryWidget

MARKER = "GM_AUTONOMOUS_RSI_JSON:"


class AutonomousRSIJob(CopiedPayloadQThread):
    error_limit = 1200

    def execute(self):
        data = invoke_gateway(
            "app.desktop.autonomous_rsi_gateway", MARKER, self.payload,
            timeout=45 if self.payload.get('operation') == 'status' else 900, error_limit=1200,
            missing="自主 RSI 没有返回结构化结果", failure="自主 RSI 操作失败",
            hide_window=True, stdout_fallback=False,
        )
        return {"operation": self.payload.get("operation"), "data": data}


class AutonomousRSIPanel(QWidget):
    """Runs low-risk P5 improvement cycles automatically when policy allows."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: AutonomousRSIJob | None = None
        self.busy = False
        self.refresh_pending = False
        self.signoff = p8_signoff_mode()
        self.policy = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

        root = QVBoxLayout(self)
        intro = QLabel(
            "自动闭环：读取 GrowthMentor 自身对话 → 独立本地模型评估 → 形成反馈 → "
            "生成固定模板策略 → 真实 Brain A/B → 独立盲评 → 策略门控 → 低风险策略自动发布。"
            "在线 API 自动实验默认关闭，必须在策略文件中明确授权；不修改 Python 源码、模型权重、权限、生产拓扑或 ScholarRSI。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        controls = QHBoxLayout()
        self.enabled = QCheckBox("启用策略驱动的自动 RSI")
        self.enabled.setChecked(False)
        self.run_button = QPushButton("立即运行一轮")
        self.refresh_button = QPushButton("刷新状态")
        controls.addWidget(self.enabled)
        controls.addStretch(1)
        controls.addWidget(self.run_button)
        controls.addWidget(self.refresh_button)
        root.addLayout(controls)

        self.status_label = QLabel("尚未读取 RSI 状态；点击“刷新状态”后读取本地策略和运行记录。")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)
        self.history_metrics = RSIHistoryWidget(ROOT)
        root.addWidget(self.history_metrics)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("自动观察、评估、候选、实验、发布和回滚记录")
        root.addWidget(self.log, 1)
        self.boundary = QLabel(
            "自动发布范围：仅限通过独立盲评的 P5 低风险策略覆盖。"
            "P6 模型权重、P7 架构热切换、权限变更、代码修改和外部项目写入始终阻断并要求人工决策。"
        )
        self.boundary.setWordWrap(True)
        root.addWidget(self.boundary)

        self.enabled.toggled.connect(self.set_enabled)
        self.run_button.clicked.connect(self.run_cycle)
        self.refresh_button.clicked.connect(self.refresh)
        if self.signoff:
            self.enabled.setEnabled(False)
            self.run_button.setEnabled(False)
            self.boundary.setText(self.boundary.text() + " 当前 P8 人工签收模式：自动 RSI 已冻结，只允许读取状态。")

    def _start(self, operation: str, **payload):
        if getattr(self, "_gm_shutting_down", False):
            return
        if self.busy:
            return
        self.busy = True
        self.refresh_button.setEnabled(False)
        self.run_button.setEnabled(
            operation == "status" and not self.signoff
            and bool(self.policy.get("enabled", False))
        )
        self.enabled.setEnabled(False if self.signoff else True)
        self.status_label.setText(
            "\u6b63\u5728\u8bfb\u53d6 RSI \u72b6\u6001\uff1b\u53ef\u70b9\u51fb\u7acb\u5373\u8fd0\u884c\u4e00\u8f6e\uff0c\u67e5\u8be2\u5b8c\u6210\u540e\u81ea\u52a8\u542f\u52a8\u3002"
            if operation == "status" else
            "\u81ea\u4e3b RSI \u6b63\u5728\u6267\u884c\uff1b\u8bf7\u67e5\u770b\u672c\u8f6e\u8fd0\u884c\u7ed3\u679c\u3002"
        )
        self.job = AutonomousRSIJob({"operation": operation, **payload}, self)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _done(self, event):
        operation, data = event["operation"], event["data"]
        if operation == "status":
            self._render_status(data)
        elif operation == "set_enabled":
            self.policy = data.get("policy", {})
            self.log.appendPlainText("自动 RSI 已" + ("启用" if self.policy.get("enabled") else "暂停"))
            self.refresh_pending = True
        else:
            self.log.appendPlainText(json.dumps(data, ensure_ascii=False, indent=2))
            self.log.appendPlainText("周期结束：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            self.refresh_pending = True

    def _failed(self, error: str):
        self.log.appendPlainText("自动 RSI 未完成：" + error)
        self.status_label.setText("自动 RSI 本轮停止；未报告发布成功。请检查模型服务和日志。")
        if self.timer.isActive():
            self.timer.setInterval(min(max(self.timer.interval() * 2, 600000), 3600000))

    def _finished(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self.busy = False
        self.refresh_button.setEnabled(True)
        self.run_button.setEnabled(not self.signoff and bool(self.policy.get("enabled", False)))
        self.enabled.setEnabled(not self.signoff)
        if getattr(self, "_gm_pending_manual_run", False):
            self._gm_pending_manual_run = False
            self.refresh_pending = False
            if not self.signoff and self.policy.get("enabled", False):
                QTimer.singleShot(0, self.run_cycle)
        elif self.refresh_pending and not self.signoff:
            self.refresh_pending = False
            QTimer.singleShot(0, self.refresh)

    def _render_status(self, data: dict):
        if getattr(self, "_gm_shutting_down", False):
            return
        self.policy = data.get("policy", {})
        ledger = data.get("ledger", {})
        p5 = data.get("p5", {})
        self.enabled.blockSignals(True)
        self.enabled.setChecked(bool(self.policy.get("enabled")))
        self.enabled.blockSignals(False)
        if self.signoff:
            self.enabled.setChecked(False)
            self.timer.stop()
        elif self.policy.get("enabled"):
            self.timer.start(int(self.policy.get("interval_seconds", 600)) * 1000)
        else:
            self.timer.stop()
        self.status_label.setText(
            f"自动 RSI：{'启用' if self.policy.get('enabled') and not self.signoff else '暂停'}"
            f"  · 观察 {ledger.get('observations', 0)} 条"
            f"  · 周期 {ledger.get('cycles', 0)} 次"
            f"  · 自动发布 {ledger.get('rollouts', 0)} 次"
            f"  · 回滚 {ledger.get('rollbacks', 0)} 次"
            f"  · 待人工判断 {ledger.get('open_attention', 0)} 项"
            f"  · P5 未处理反馈 {p5.get('open_feedback', 0)}"
            f"  · 独立评估模型 {self.policy.get('judge_model', '未配置')}"
        )
        self.history_metrics.reload()
        if ledger.get("last_cycle"):
            self.log.appendPlainText(
                "最近周期：" + json.dumps(ledger["last_cycle"], ensure_ascii=False, indent=2)
            )

    def refresh(self):
        if getattr(self, "_gm_shutting_down", False):
            return
        self._start("status")

    def set_enabled(self, enabled: bool):
        if self.signoff:
            return
        self._start("set_enabled", enabled=bool(enabled))

    def run_cycle(self):
        # GM_RSI_BUTTON_STATUS_SEPARATION_V7
        if self.signoff:
            self.status_label.setText("\u5f53\u524d\u4e3a\u53ea\u8bfb\u6a21\u5f0f\uff0c\u4e0d\u80fd\u542f\u52a8 RSI\u3002")
            return
        if not self.policy.get("enabled", False):
            self.status_label.setText("\u81ea\u52a8 RSI \u5c1a\u672a\u542f\u7528\uff1b\u8bf7\u5148\u68c0\u67e5\u7b56\u7565\u72b6\u6001\u3002")
            return
        if self.busy:
            operation = getattr(getattr(self, "job", None), "payload", {}).get("operation")
            if operation == "status":
                self._gm_pending_manual_run = True
                self.run_button.setEnabled(False)
                self.status_label.setText("\u5df2\u8bf7\u6c42\u624b\u52a8\u8fd0\u884c\uff1b\u72b6\u6001\u67e5\u8be2\u5b8c\u6210\u540e\u5c06\u81ea\u52a8\u6267\u884c\u4e00\u8f6e\u3002")
            else:
                self.status_label.setText("\u5f53\u524d\u5df2\u6709 RSI \u64cd\u4f5c\u6b63\u5728\u8fdb\u884c\uff0c\u672a\u91cd\u590d\u542f\u52a8\u3002")
            return
        self._start("cycle")
