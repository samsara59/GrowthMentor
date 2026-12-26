"""Native Qt organizational view: practice -> dispatch -> peer agents -> shared capabilities.

This is a **view**; it does not create or run an Agent or Skill. The six
planning roles are explicitly labelled as design roles until an authoritative
Agent registry is provided. UI data must be supplied through set_agents().
"""
from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

FOREST = QColor("#175F44")
INK = QColor("#244B3B")
MUTED = QColor("#71897B")
BORDER = QColor("#C7DDCF")
GREEN_PALE = QColor("#EDF7EF")

# The HTML reference's six **peer** roles. They are not registered employees.
PLANNED_ROLES = (
    ("planner", "任务规划员工", "需求、任务与阶段计划"),
    ("researcher", "研究分析员工", "文献、实验、论证"),
    ("engineer", "工程执行员工", "实现、架构、测试"),
    ("knowledge", "知识数据员工", "来源、证据与数据"),
    ("quality", "质量评测员工", "独立评测与质量门"),
    ("growth", "成长研究员工", "复盘、优势与成长实验"),
)


class AgentOrganizationCanvas(QWidget):
    """One task dispatcher with one row of six sibling roles; never two levels."""

    selected = Signal(str)
    CARD_WIDTH = 235
    CARD_GAP = 22
    CARD_Y = 226
    CARD_HEIGHT = 108

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._roles = [
            {"id": i, "name": title, "description": description,
             "registered": False, "skills": [], "tools": []}
            for i, title, description in PLANNED_ROLES
        ]
        self._selected = "planner"
        self.setMouseTracking(True)
        self.setMinimumHeight(370)
        self.setFixedWidth(6 * self.CARD_WIDTH + 5 * self.CARD_GAP + 64)

    def set_agents(self, agents: Iterable[dict[str, Any]]) -> None:
        """Replace planned roles with actual authoritative roster (never merge blindly)."""
        validated = []
        seen = set()
        for agent in agents:
            role_id = str(agent.get("id") or "").strip()
            name = str(agent.get("name") or "").strip()
            if not role_id or not name or role_id in seen:
                raise ValueError("Agent roster must use unique nonempty id and name")
            seen.add(role_id)
            validated.append({
                "id": role_id, "name": name,
                "description": str(agent.get("description") or ""),
                "registered": bool(agent.get("registered", False)),
                "skills": list(agent.get("skills") or []),
                "tools": list(agent.get("tools") or []),
            })
        self._roles = validated
        self._selected = validated[0]["id"] if validated else ""
        width = len(validated) * self.CARD_WIDTH + max(0, len(validated)-1) * self.CARD_GAP + 64
        self.setFixedWidth(max(720, width))
        self.update()

    def roster(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(x) for x in self._roles)

    def peer_y_coordinates(self) -> tuple[int, ...]:
        """Testable contract: every professional role occupies exactly one hierarchy level."""
        return (self.CARD_Y,) * len(self._roles)

    def _cards(self) -> list[QRectF]:
        return [QRectF(32 + i*(self.CARD_WIDTH+self.CARD_GAP), self.CARD_Y,
                       self.CARD_WIDTH, self.CARD_HEIGHT) for i in range(len(self._roles))]

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            for box, role in zip(self._cards(), self._roles):
                if box.contains(event.position()):
                    self._selected = role["id"]
                    self.update()
                    self.selected.emit(self._selected)
                    break
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))
        width = float(self.width())
        center = width / 2

        painter.setPen(QPen(BORDER, 2))
        def line(x1, y1, x2, y2):
            painter.drawLine(round(x1), round(y1), round(x2), round(y2))
        # Real practice is the origin of tasks; it is NOT a manager/employee level.
        painter.setBrush(QColor("#EAF5EE"))
        painter.drawRoundedRect(QRectF(center-168, 14, 336, 48), 13, 13)
        self._label(painter, QRectF(center-168, 14, 336, 48), "真实项目 / 任务来源", 12, bold=True)
        line(center, 62, center, 89)
        painter.setBrush(FOREST)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(center-147, 89, 294, 55), 14, 14)
        self._label(painter, QRectF(center-147, 89, 294, 55), "任务总控与调度", 14, bold=True, color=QColor("#FFFFFF"))
        cards = self._cards()
        if cards:
            first = cards[0].center().x(); last = cards[-1].center().x()
            painter.setPen(QPen(BORDER, 2))
            line(center, 144, center, 193)
            line(first, 193, last, 193)
            for card in cards:
                line(card.center().x(), 193, card.center().x(), self.CARD_Y)
        for rect, role in zip(cards, self._roles):
            chosen = role["id"] == self._selected
            painter.setPen(QPen(FOREST if chosen else BORDER, 2 if chosen else 1))
            painter.setBrush(GREEN_PALE if chosen else QColor("#FFFFFF"))
            painter.drawRoundedRect(rect, 13, 13)
            self._label(painter, QRectF(rect.x()+10, rect.y()+16, rect.width()-20, 30),
                        role["name"], 12, bold=True, color=INK)
            self._label(painter, QRectF(rect.x()+10, rect.y()+44, rect.width()-20, 23),
                        role["description"], 9, color=MUTED)
            state = "已注册" if role["registered"] else "设计角色 · 尚未注册"
            self._label(painter, QRectF(rect.x()+10, rect.y()+75, rect.width()-20, 22),
                        state, 9, color=FOREST if role["registered"] else MUTED)
        self._label(painter, QRectF(0, 348, width, 20),
                    "同级员工只表示不同职责；Skill 是多对多的调用权限，不是组织下属。", 10, color=MUTED)
        painter.end()

    @staticmethod
    def _label(painter, rect, value, size, *, bold=False, color=INK):
        painter.setPen(color)
        painter.setFont(QFont("Microsoft YaHei UI", size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, value)


class NativeAgentOrganizationWorkspace(QWidget):
    """Read-only employee organization, selected-role inspector, linked Skill state."""

    skill_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("gmNativeAgentOrganization")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(12)
        title = QLabel("AI 员工 · 实践任务协同")
        title.setObjectName("gmNativeAgentTitle")
        title.setStyleSheet("font-size: 19px; font-weight: 700; color: #205239;")
        outer.addWidget(title)
        intro = QLabel("实践 → 工作任务 → 人 / AI 协作 → 成果证据 → 复盘 → 认知更新 → 下一轮实践")
        intro.setStyleSheet("color: #557E69; font-size: 11px; padding: 6px; background:#EDF8F0; border-radius:8px;")
        outer.addWidget(intro)
        note = QLabel("当前组织结构为角色设计示意；只有在连接真实 Agent Registry 后才能标注为已注册员工。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#758777;")
        self.status = note
        outer.addWidget(note)
        scroller = QScrollArea()
        scroller.setWidgetResizable(False)
        scroller.setFrameShape(QFrame.Shape.NoFrame)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroller.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.canvas = AgentOrganizationCanvas()
        scroller.setWidget(self.canvas)
        outer.addWidget(scroller, 2)
        bottom = QFrame(); bottom.setObjectName("gmNativeAgentInspector")
        bottom.setStyleSheet("QFrame#gmNativeAgentInspector{background:white;border:1px solid #DCE8DF;border-radius:13px;}")
        bottom_layout = QHBoxLayout(bottom)
        detail = QVBoxLayout(); detail.setSpacing(5)
        self.detail_title = QLabel(); self.detail_title.setStyleSheet("font-size:14px;font-weight:600;color:#21583B;")
        self.detail_body = QLabel(); self.detail_body.setWordWrap(True)
        self.detail_body.setStyleSheet("color:#597268;")
        detail.addWidget(self.detail_title);detail.addWidget(self.detail_body);detail.addStretch()
        bottom_layout.addLayout(detail,2)
        capabilities = QVBoxLayout()
        self.skill_title = QLabel("可用 Skill / 授权工具")
        self.skill_title.setStyleSheet("font-size:13px;font-weight:600;color:#21583B;")
        self.skill_details = QLabel(); self.skill_details.setWordWrap(True)
        self.skill_details.setStyleSheet("color:#718779;")
        capabilities.addWidget(self.skill_title);capabilities.addWidget(self.skill_details)
        open_skill = QPushButton("进入统一 Skill 中心")
        open_skill.clicked.connect(self.skill_requested.emit)
        capabilities.addWidget(open_skill)
        capabilities.addStretch()
        bottom_layout.addLayout(capabilities,2)
        outer.addWidget(bottom,1)
        self.canvas.selected.connect(self._show_selected)
        self._show_selected("planner")

    def set_agents(self, agents: Iterable[dict[str, Any]]) -> None:
        self.canvas.set_agents(agents)
        self.status.setText("已加载外部 Agent 列表；注册状态、权限与 Skill 挂载只按传入字段展示。")
        self._show_selected(self.canvas._selected)

    def _show_selected(self, agent_id: str) -> None:
        agent = next((x for x in self.canvas.roster() if x["id"] == agent_id), None)
        if not agent:
            self.detail_title.setText("尚无已注册的 AI 员工")
            self.detail_body.setText("等待真实 Agent Registry 提供角色数据。")
            self.skill_details.setText("无可验证的挂载数据")
            return
        self.detail_title.setText(agent["name"])
        self.detail_body.setText(agent["description"] + (" · 已注册" if agent["registered"] else " · 角色规划示意"))
        skills = agent.get("skills") or []
        tools = agent.get("tools") or []
        self.skill_details.setText(
            ("Skill：" + "、".join(map(str,skills)) if skills else "Skill：暂无已验证挂载")
            + "\n" + ("工具：" + "、".join(map(str,tools)) if tools else "工具：暂无已验证授权")
        )
