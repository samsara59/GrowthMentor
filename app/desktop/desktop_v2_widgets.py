"""Reusable light-theme widgets for the GrowthMentor desktop workbench."""
from __future__ import annotations

from PySide6.QtCore import Qt, QPointF, QRectF, QDate, QTime, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QBrush,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class SectionCard(QFrame):
    """Consistent dashboard section with a restrained header."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("dashboardCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(18, 16, 18, 16)
        self.root_layout.setSpacing(10)

        header = QVBoxLayout()
        header.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("dashboardCardTitle")
        header.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setObjectName("dashboardCardSubtitle")
            self.subtitle_label.setWordWrap(True)
            header.addWidget(self.subtitle_label)
        self.root_layout.addLayout(header)

        self.content_layout = QVBoxLayout()
        self.content_layout.setSpacing(8)
        self.root_layout.addLayout(self.content_layout, 1)

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self.content_layout.addWidget(widget, stretch)

    def add_layout(self, layout, stretch: int = 0) -> None:
        self.content_layout.addLayout(layout, stretch)


class HeroBanner(QFrame):
    """Soft landscape banner drawn natively; no external image dependency."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("heroBanner")
        self.setMinimumHeight(148)
        self.setMaximumHeight(176)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        row = QHBoxLayout(self)
        row.setContentsMargins(28, 22, 26, 20)
        row.setSpacing(16)

        copy = QVBoxLayout()
        copy.setSpacing(7)
        eyebrow = QLabel("个人成长 · 长期积累")
        eyebrow.setObjectName("heroEyebrow")
        hour = QTime.currentTime().hour()
        greeting = "早上好" if hour < 11 else "下午好" if hour < 18 else "晚上好"
        self.title = QLabel(f"{greeting}，欢迎回来")
        self.title.setObjectName("heroTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel("让 AI 成为你的第二大脑，一起构建更自由的人生。")
        self.subtitle.setObjectName("heroSubtitle")
        copy.addWidget(eyebrow)
        copy.addWidget(self.title)
        copy.addWidget(self.subtitle)
        copy.addStretch(1)
        row.addLayout(copy, 1)

        date_box = QFrame()
        date_box.setObjectName("heroDateBox")
        date_layout = QVBoxLayout(date_box)
        date_layout.setContentsMargins(14, 10, 14, 10)
        date_layout.setSpacing(3)
        date_title = QLabel("今天")
        date_title.setObjectName("heroDateTitle")
        self.date_value = QLabel(QDate.currentDate().toString("yyyy年M月d日 dddd"))
        self.date_value.setObjectName("heroDateValue")
        date_layout.addWidget(date_title)
        date_layout.addWidget(self.date_value)
        row.addWidget(date_box, 0, Qt.AlignmentFlag.AlignVCenter)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        gradient = QLinearGradient(0, 0, rect.width(), rect.height())
        gradient.setColorAt(0.0, QColor("#E7F6EE"))
        gradient.setColorAt(0.52, QColor("#D8EEF0"))
        gradient.setColorAt(1.0, QColor("#E8F1FA"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(rect, 18, 18)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(rect), 18, 18)
        painter.setClipPath(clip)

        # Distant hills.
        distant = QPainterPath()
        distant.moveTo(0, rect.height() * 0.76)
        distant.cubicTo(rect.width() * 0.20, rect.height() * 0.48,
                        rect.width() * 0.31, rect.height() * 0.68,
                        rect.width() * 0.48, rect.height() * 0.50)
        distant.cubicTo(rect.width() * 0.65, rect.height() * 0.31,
                        rect.width() * 0.80, rect.height() * 0.67,
                        rect.width(), rect.height() * 0.43)
        distant.lineTo(rect.width(), rect.height())
        distant.lineTo(0, rect.height())
        distant.closeSubpath()
        painter.setBrush(QColor(157, 202, 190, 88))
        painter.drawPath(distant)

        near = QPainterPath()
        near.moveTo(0, rect.height() * 0.87)
        near.cubicTo(rect.width() * 0.19, rect.height() * 0.69,
                     rect.width() * 0.36, rect.height() * 0.91,
                     rect.width() * 0.57, rect.height() * 0.70)
        near.cubicTo(rect.width() * 0.74, rect.height() * 0.53,
                     rect.width() * 0.86, rect.height() * 0.79,
                     rect.width(), rect.height() * 0.65)
        near.lineTo(rect.width(), rect.height())
        near.lineTo(0, rect.height())
        near.closeSubpath()
        painter.setBrush(QColor(93, 166, 139, 62))
        painter.drawPath(near)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#DDEDE3"), 1.0))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        painter.end()


class GrowthFlywheelWidget(QWidget):
    """Five-stage directed flywheel with a clear central growth identity."""

    STAGES = (
        ("记录经历", "多模态输入", "#DDF3E8", "#16845A"),
        ("沉淀经验", "重复模式", "#E3F0FA", "#3D83B4"),
        ("发现优势", "证据与反例", "#EFE9FB", "#8064B5"),
        ("设计行动", "目标与实验", "#FFF0D9", "#C58A38"),
        ("结果反馈", "复盘与修正", "#DDF2F0", "#2C8E84"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("growthFlywheel")
        self.setMinimumSize(360, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(460, 370)

    @staticmethod
    def _draw_arrow(painter, start: QPointF, end: QPointF, color: QColor):
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        distance = max((dx * dx + dy * dy) ** 0.5, 1.0)
        ux, uy = dx / distance, dy / distance
        painter.setPen(QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(start, end)
        tip = QPointF(end.x(), end.y())
        left = QPointF(tip.x() - ux * 8 - uy * 4, tip.y() - uy * 8 + ux * 4)
        right = QPointF(tip.x() - ux * 8 + uy * 4, tip.y() - uy * 8 - ux * 4)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(QPolygonF([tip, left, right]))

    def paintEvent(self, event):  # noqa: N802
        import math

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        width, height = float(self.width()), float(self.height())
        cx, cy = width / 2.0, height / 2.0 + 3.0
        radius = min(width * 0.285, height * 0.295, 116.0)
        node_radius = min(40.0, max(35.0, radius * 0.35))
        center_radius = min(51.0, max(46.0, radius * 0.44))

        # Outer orbit and inner halo create depth without visual clutter.
        painter.setPen(QPen(QColor("#D6EDE0"), 2.0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius + 13.0, radius + 13.0)
        painter.setPen(QPen(QColor("#E9F2EC"), 1.0))
        painter.drawEllipse(QPointF(cx, cy), center_radius + 12.0, center_radius + 12.0)

        centers = []
        for index in range(5):
            angle = math.radians(-90.0 + index * 72.0)
            centers.append(QPointF(
                cx + radius * math.cos(angle),
                cy + radius * math.sin(angle),
            ))

        # Five directed links, including the final return edge.
        for index, point in enumerate(centers):
            next_point = centers[(index + 1) % len(centers)]
            dx = next_point.x() - point.x()
            dy = next_point.y() - point.y()
            distance = max(math.hypot(dx, dy), 1.0)
            ux, uy = dx / distance, dy / distance
            start_point = QPointF(
                point.x() + ux * (node_radius + 4.0),
                point.y() + uy * (node_radius + 4.0),
            )
            end_point = QPointF(
                next_point.x() - ux * (node_radius + 13.0),
                next_point.y() - uy * (node_radius + 13.0),
            )
            self._draw_arrow(painter, start_point, end_point, QColor("#78B99A"))

        # Central identity disc.
        center_gradient = QLinearGradient(cx - center_radius, cy - center_radius,
                                          cx + center_radius, cy + center_radius)
        center_gradient.setColorAt(0.0, QColor("#0E8A60"))
        center_gradient.setColorAt(1.0, QColor("#075B43"))
        painter.setPen(QPen(QColor("#0A7652"), 1.3))
        painter.setBrush(QBrush(center_gradient))
        painter.drawEllipse(QPointF(cx, cy), center_radius, center_radius)

        center_font = QFont("Microsoft YaHei UI", 12)
        center_font.setWeight(QFont.Weight.Bold)
        painter.setFont(center_font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            QRectF(cx - center_radius + 3, cy - 24, center_radius * 2 - 6, 48),
            Qt.AlignmentFlag.AlignCenter,
            "个人成长\n持续进化",
        )

        # Pastel nodes, each with a small numbered marker and a clear subtitle.
        for index, (title, subtitle, fill, accent) in enumerate(self.STAGES):
            point = centers[index]
            gradient = QLinearGradient(
                point.x() - node_radius, point.y() - node_radius,
                point.x() + node_radius, point.y() + node_radius,
            )
            gradient.setColorAt(0.0, QColor(fill).lighter(106))
            gradient.setColorAt(1.0, QColor(fill))
            painter.setBrush(QBrush(gradient))
            painter.setPen(QPen(QColor(accent), 1.35))
            painter.drawEllipse(point, node_radius, node_radius)

            painter.setBrush(QBrush(QColor(accent)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(point.x(), point.y() - node_radius + 9), 3.2, 3.2)

            title_font = QFont("Microsoft YaHei UI", 9)
            title_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(title_font)
            painter.setPen(QColor("#214A39"))
            painter.drawText(
                QRectF(point.x() - node_radius + 2, point.y() - 13,
                       node_radius * 2 - 4, 19),
                Qt.AlignmentFlag.AlignCenter,
                title,
            )
            subtitle_font = QFont("Microsoft YaHei UI", 7)
            painter.setFont(subtitle_font)
            painter.setPen(QColor("#6D887A"))
            painter.drawText(
                QRectF(point.x() - node_radius - 3, point.y() + 7,
                       node_radius * 2 + 6, 15),
                Qt.AlignmentFlag.AlignCenter,
                subtitle,
            )

        painter.end()

class GrowthTrendPlaceholder(QWidget):
    """Honest empty chart state until real, comparable observations exist."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(148)
        self.setObjectName("growthTrendPlaceholder")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(8, 8, -8, -8)
        painter.setPen(QPen(QColor("#E7EEE9"), 1))
        for i in range(1, 4):
            y = rect.top() + rect.height() * i / 4
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        painter.setPen(QColor("#83958B"))
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                         "积累连续的真实记录后\n这里将展示成长趋势")
        painter.end()


class StatusLine(QFrame):
    def __init__(self, label: str, detail: str, status: str, status_kind: str = "pending", parent=None):
        super().__init__(parent)
        self.setObjectName("statusLine")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel(label)
        title.setObjectName("statusLineTitle")
        description = QLabel(detail)
        description.setObjectName("statusLineDetail")
        description.setWordWrap(True)
        text_col.addWidget(title)
        text_col.addWidget(description)
        row.addLayout(text_col, 1)
        pill = QLabel(status)
        pill.setObjectName(f"statusPill_{status_kind}")
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)


class SkillCenterPanel(QWidget):
    """Approved Skill ecosystem workbench; displays only verified capabilities."""

    open_builder = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        from app.desktop.visual_workspaces import (
            RadialModelDiagram, metric_card, status_pill, visual_card,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(11)

        heading = QHBoxLayout()
        copy = QVBoxLayout()
        copy.setSpacing(3)
        title = QLabel("Skill 能力工坊")
        title.setObjectName("visualTitle")
        subtitle = QLabel("把经验证有效的方法沉淀为可复用、可评测、可回滚的 Skill。")
        subtitle.setObjectName("visualSubtitle")
        subtitle.setWordWrap(True)
        copy.addWidget(title)
        copy.addWidget(subtitle)
        heading.addLayout(copy, 1)
        self.builder_button = QPushButton("＋ 进入 Skill 工坊")
        self.builder_button.setObjectName("visualPrimaryButton")
        self.builder_button.clicked.connect(self.open_builder.emit)
        heading.addWidget(self.builder_button, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(heading)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        for label, value, detail, kind in (
            ("技能定义", "已具备", "SkillManifest 与字段模型", "good"),
            ("契约校验", "已具备", "输入 / 输出 / 权限 / 质量门", "good"),
            ("沙箱评测", "待接入", "隔离执行与独立评测", "pending"),
            ("版本发布", "待接入", "注册、灰度与回滚账本", "pending"),
        ):
            tile = metric_card(label, value, detail)
            status_row.addWidget(tile, 1)
        root.addLayout(status_row)

        from PySide6.QtWidgets import QSplitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        left, left_layout = visual_card(
            "Skill 能力生态",
            "以个人能力为中心，连接知识处理、研究分析、工作自动化与质量评测。",
        )
        diagram = RadialModelDiagram(
            "Skill 能力", "可复用方法",
            (
                ("知识整理", "检索 · 提炼", "#35A66F"),
                ("研究分析", "证据 · 推理", "#2AA9B2"),
                ("工作自动化", "任务 · 流程", "#8969C8"),
                ("质量评测", "测试 · 回滚", "#D98A35"),
            ),
        )
        left_layout.addWidget(diagram, 1)
        splitter.addWidget(left)

        right, right_layout = visual_card(
            "当前 Skill 详情",
            "真实注册库尚未接入；不展示虚构的技能数量、版本或运行成功率。",
        )
        state_row = QHBoxLayout()
        state_row.addWidget(QLabel("Skill Registry"), 1)
        state_row.addWidget(status_pill("待接入", "pending"))
        right_layout.addLayout(state_row)
        self.registry_empty = QLabel(
            "尚未从统一持久化注册库读取 Skill。\n\n"
            "当前已具备 SkillManifest 定义与契约字段校验；\n"
            "注册、运行账本、沙箱独立评测和版本发布仍需接入。"
        )
        self.registry_empty.setObjectName("documentedEmptyState")
        self.registry_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.registry_empty.setWordWrap(True)
        right_layout.addWidget(self.registry_empty, 1)
        for name, detail, state, kind in (
            ("SkillManifest", "定义、来源和字段结构", "已具备", "success"),
            ("输入输出契约", "参数、返回值与类型校验", "已具备", "success"),
            ("沙箱与独立评测", "隔离运行与 Holdout 验证", "待接入", "pending"),
            ("版本发布与回滚", "发布记录、灰度和恢复", "待接入", "pending"),
        ):
            right_layout.addWidget(StatusLine(name, detail, state, kind))
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 5)
        root.addWidget(splitter, 1)

        lifecycle, lifecycle_layout = visual_card(
            "Skill 生命周期",
            "从经验提炼到隔离验证，再到可控发布；当前流程为能力结构说明，不代表已有运行记录。",
        )
        flow = QHBoxLayout()
        flow.setSpacing(7)
        for index, (name, detail) in enumerate((
            ("提炼", "真实经验"), ("构建", "Skill 契约"),
            ("测试", "固定回归"), ("评测", "独立 Holdout"),
            ("发布", "版本管理"), ("进化", "监测回滚"),
        )):
            item = QFrame()
            item.setObjectName("visualInsetCard")
            col = QVBoxLayout(item)
            col.setContentsMargins(8, 7, 8, 7)
            col.setSpacing(3)
            name_label = QLabel(name)
            name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name_label.setStyleSheet("font-weight:700;color:#28543D;")
            detail_label = QLabel(detail)
            detail_label.setObjectName("visualSubtitle")
            detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(name_label)
            col.addWidget(detail_label)
            flow.addWidget(item, 1)
            if index < 5:
                arrow = QLabel("›")
                arrow.setStyleSheet("color:#73B58E;font-size:18px;font-weight:800;")
                flow.addWidget(arrow)
        lifecycle_layout.addLayout(flow)
        root.addWidget(lifecycle)


class PlatformInterfacePanel(QWidget):
    """Shows reserved client contracts without implying the clients are implemented."""

    def __init__(self, interfaces, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        intro = QFrame()
        intro.setObjectName("noticePanel")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel("多端接口与设备")
        title.setObjectName("sectionTitle")
        detail = QLabel(
            "当前阶段只开发 Windows 桌面端。微信、飞书和手表保留统一身份、数据契约与同步接口的设计位置，"
            "不会提前创建未验收的客户端，也不会把接口预留显示为已连接。"
        )
        detail.setObjectName("mutedText")
        detail.setWordWrap(True)
        intro_layout.addWidget(title)
        intro_layout.addWidget(detail)
        root.addWidget(intro)

        current = SectionCard("当前开发端", "Windows 桌面工作台")
        current.add_widget(StatusLine("电脑端", "Python / PySide6；连接现有业务组件", "当前开发", "success"))
        root.addWidget(current)

        future = SectionCard("后续客户端接口", "共用统一 API、身份、数据契约和权限策略")
        for item in interfaces:
            state_kind = "pending" if item["status"] in {"接口预留", "设备待确认"} else "success"
            future.add_widget(StatusLine(
                item["name"],
                f"{item['technology']}  ·  {item['scope']}",
                item["status"],
                state_kind,
            ))
        root.addWidget(future, 1)


class ModelRoutingPanel(QWidget):
    """Model routing status and privacy policy; no credentials are edited here."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)
        intro = QFrame()
        intro.setObjectName("noticePanel")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel("统一模型调用网关")
        title.setObjectName("sectionTitle")
        description = QLabel(
            "电脑端统一管理本地模型与云端 API。所有客户端只调用业务接口，不直接连接模型供应商。"
            "当前先展示路由边界；模型凭据管理和 Provider 运行时接入尚未完成。"
        )
        description.setObjectName("mutedText")
        description.setWordWrap(True)
        intro_layout.addWidget(title)
        intro_layout.addWidget(description)
        root.addWidget(intro)

        providers = SectionCard("模型提供方", "状态以真实连接检查为准；未连接时不自动回退")
        providers.add_widget(StatusLine(
            "本地模型 · Ollama",
            "现有桌面状态读取可检查本机 Ollama 与已加载模型；实际调用继续沿用现有运行时。",
            "读取现有状态",
            "success",
        ))
        providers.add_widget(StatusLine(
            "云端模型 · API Provider",
            "代码层已有 Ollama 与 OpenAI-compatible Provider 适配器及统一 ModelGateway；密钥安全存储、桌面配置和真实调用验收仍待接入。",
            "待接入",
            "pending",
        ))
        root.addWidget(providers)

        policy = SectionCard("模型路由与隐私策略", "默认本地优先，不允许静默切换到云端")
        policy.add_widget(StatusLine(
            "本地私有数据",
            "默认仅使用本地模型；本地服务不可用时明确报错，不自动发送到云端。",
            "默认规则",
            "success",
        ))
        policy.add_widget(StatusLine(
            "云端 API 请求",
            "必须显式授权并完成脱敏；请求和响应保留 request_id、provider、model 与来源记录。",
            "显式授权",
            "success",
        ))
        policy.add_widget(StatusLine(
            "供应商与模型切换",
            "通过统一 ModelGateway 和 Provider 接口切换，不让 UI 页面绑定具体供应商 SDK。",
            "统一接口",
            "success",
        ))
        root.addWidget(policy, 1)
