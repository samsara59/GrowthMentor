"""Document-defined subpages for GrowthMentor 2.0 desktop UI.

These views are deliberately honest: existing business widgets are reused where
available; unconnected domains show an explicit empty/pending state rather than
fabricated records. This module contains presentation only and creates no
database, model runtime, scheduler, or agent.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


class DocumentedTablePanel(QWidget):
    """Consistent table/detail view for a documented page without a live source."""

    def __init__(
        self,
        title: str,
        description: str,
        columns: tuple[str, ...],
        *,
        source_status: str = "数据源待接入",
        source_detail: str = "当前不生成示例数据；接入权威 Repository 后在此显示真实记录。",
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("documentedSubpage")
        self._columns = tuple(columns)
        self._rows: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        heading = QFrame()
        heading.setObjectName("documentedPageIntro")
        intro = QVBoxLayout(heading)
        intro.setContentsMargins(16, 13, 16, 13)
        intro.setSpacing(5)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionTitle")
        self.description_label = QLabel(description)
        self.description_label.setObjectName("mutedText")
        self.description_label.setWordWrap(True)
        self.source_label = QLabel(f"● {source_status}  ·  {source_detail}")
        self.source_label.setObjectName("documentedSourceStatus")
        self.source_label.setWordWrap(True)
        intro.addWidget(self.title_label)
        intro.addWidget(self.description_label)
        intro.addWidget(self.source_label)
        root.addWidget(heading)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索当前视图…")
        self.filter = QComboBox()
        self.filter.addItems(["全部状态", "待处理", "进行中", "已完成", "已归档"])
        self.refresh_button = QPushButton("刷新")
        self.refresh_button.setEnabled(False)
        self.create_button = QPushButton("新增（数据源待接入）")
        self.create_button.setEnabled(False)
        self.create_button.setToolTip("此页面的数据写入服务尚未接入，暂不提供伪操作。")
        self.search.textChanged.connect(self._apply_filters)
        self.filter.currentIndexChanged.connect(self._apply_filters)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.filter)
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.create_button)
        root.addLayout(toolbar)

        self.table = QTableWidget(0, len(self._columns))
        self.table.setObjectName("documentedDataTable")
        self.table.setHorizontalHeaderLabels(list(self._columns))
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(190)
        root.addWidget(self.table, 1)

        self.empty_label = QLabel("暂无可展示的真实记录\n接入对应业务数据源后，这里会显示可筛选、可追溯的记录。")
        self.empty_label.setObjectName("documentedEmptyState")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setMinimumHeight(72)
        root.addWidget(self.empty_label)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(105)
        self.detail.setPlaceholderText("选择一条记录后显示来源、证据和关联对象。")
        self.table.itemSelectionChanged.connect(self._show_selected_detail)
        root.addWidget(self.detail)

    def set_rows(self, rows: list[dict], detail_keys: tuple[str, ...] = ()) -> None:
        """Populate only with caller-supplied authoritative rows."""
        self._rows = [dict(row) for row in rows]
        self._detail_keys = tuple(detail_keys) if detail_keys else self._columns
        self._apply_filters()

    def _apply_filters(self, *_):
        query = self.search.text().strip().casefold()
        status_filter = self.filter.currentText()
        filtered = []
        for row in self._rows:
            text = " ".join(str(value or "") for value in row.values()).casefold()
            if query and query not in text:
                continue
            status = str(row.get("状态", row.get("status", "")) or "")
            if status_filter != "全部状态" and status and status_filter not in status:
                continue
            filtered.append(row)
        self.table.setRowCount(len(filtered))
        for row_index, row in enumerate(filtered):
            for column, key in enumerate(self._detail_keys):
                value = row.get(key, "")
                self.table.setItem(row_index, column, QTableWidgetItem(str(value or "")))
        self.empty_label.setVisible(not filtered)
        self.table.setVisible(bool(filtered))
        self._visible_rows = filtered

    def _show_selected_detail(self):
        row_index = self.table.currentRow()
        visible = getattr(self, "_visible_rows", [])
        if row_index < 0 or row_index >= len(visible):
            self.detail.clear()
            return
        row = visible[row_index]
        self.detail.setPlainText("\n".join(
            f"{key}: {value}" for key, value in row.items()
            if value not in (None, "")
        ))


class SkillBuilderPanel(QWidget):
    """Validated local metadata editor. Drafts never grant permissions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        title = QLabel("Skill 工坊")
        title.setObjectName("sectionTitle")
        intro = QLabel(
            "保存前校验规格和权限名称。草稿仅供本机查看，未授权、未执行、未发布。"
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(intro)
        form_frame = QFrame()
        form_frame.setObjectName("dashboardCard")
        form = QFormLayout(form_frame)
        self.draft = QComboBox()
        form.addRow("本机草稿",self.draft)
        self.name = QLineEdit()
        self.name.setPlaceholderText("例如：项目复盘与错误归因")
        self.summary = QPlainTextEdit()
        self.summary.setMaximumHeight(70)
        self.input_schema = QPlainTextEdit()
        self.input_schema.setPlaceholderText("非空 JSON 对象，例如 {\"type\":\"object\"}")
        self.input_schema.setMaximumHeight(80)
        self.output_schema = QPlainTextEdit()
        self.output_schema.setPlaceholderText("非空 JSON 对象，例如 {\"type\":\"object\"}")
        self.output_schema.setMaximumHeight(80)
        self.permissions = QLineEdit()
        self.permissions.setPlaceholderText("可留空，如 filesystem.read, model.local")
        self.quality_gates = QLineEdit()
        self.evaluation_cases = QLineEdit()
        self.quality_gates.setPlaceholderText("至少一项，多项用逗号分隔")
        self.evaluation_cases.setPlaceholderText("至少一例，多例用逗号分隔")
        form.addRow("Skill 名称", self.name)
        form.addRow("能力说明", self.summary)
        form.addRow("输入契约", self.input_schema)
        form.addRow("输出契约", self.output_schema)
        form.addRow("权限范围", self.permissions)
        form.addRow("质量门槛",self.quality_gates)
        form.addRow("评测用例",self.evaluation_cases)
        root.addWidget(form_frame)
        footer = QHBoxLayout()
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setObjectName("documentedSourceStatus")
        self.save_button = QPushButton("保存 Skill 草稿")
        self.save_button.clicked.connect(self.save_draft)
        self.draft.currentIndexChanged.connect(self.load_draft)
        self.reload_drafts()
        self.publish_button = QPushButton("发布（必须先通过独立评测）")
        self.publish_button.setEnabled(False)
        footer.addWidget(self.state, 1)
        footer.addWidget(self.save_button)
        footer.addWidget(self.publish_button)
        root.addLayout(footer)
        root.addStretch(1)


    def reload_drafts(self,key=None):
        import sqlite3
        from app.desktop.workspace_sources import engine_path
        from app.memory.workspace_records import entries

        self.path=engine_path()
        self.draft.blockSignals(True)
        self.draft.clear()
        self.draft.addItem("＋ 新建草稿")
        self.records=[]
        try:
            self.records=entries(self.path,["skill"])
            for record in self.records:
                f=record["fields"]
                self.draft.addItem(f["title"]+" · "+f["version"],record["entry_id"])
        except (OSError,ValueError,sqlite3.Error) as exc:
            self.state.setText("读取失败 · "+str(exc))
        finally:
            self.draft.blockSignals(False)
        self.draft.setCurrentIndex(max(0,self.draft.findData(key)))

    def load_draft(self,index):
        import json
        data=self.records[index-1]["fields"] if index>0 else {}
        self.name.setText(data.get("name_zh",""))
        self.summary.setPlainText(data.get("description",""))
        for key in ("input_schema","output_schema"):
            getattr(self,key).setPlainText(json.dumps(data[key],ensure_ascii=False) if data else "")
        for key in ("permissions","quality_gates","evaluation_cases"):
            getattr(self,key).setText(", ".join(data.get(key,[])))
        self.state.clear()

    def save_draft(self):
        import sqlite3
        from app.memory.skill_drafts import save_draft

        index=self.draft.currentIndex()
        values={k:getattr(self,k).text() for k in ("name","permissions","quality_gates","evaluation_cases")}
        values.update({k:getattr(self,k).toPlainText() for k in ("summary","input_schema","output_schema")})
        try:
            key=save_draft(self.path,values,self.records[index-1] if index>0 else None)
        except (OSError,ValueError,sqlite3.Error) as exc:
            self.state.setText("未保存 · "+str(exc))
            return
        self.reload_drafts(key)
        self.state.setText("已保存草稿 · 尚未授权或发布")


class MetricHistoryPanel(QWidget):
    """Real-history chart surface; empty until a real metric series is supplied."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        title = QLabel("历史指标曲线")
        title.setObjectName("sectionTitle")
        description = QLabel(
            "展示个人成长、项目结果、Skill 质量和 RSI 周期的真实历史变化。"
            "当前没有接入统一历史指标查询，因此不绘制示例曲线。"
        )
        description.setObjectName("mutedText")
        description.setWordWrap(True)
        self.chart = MetricHistoryCanvas()
        root.addWidget(title)
        root.addWidget(description)
        root.addWidget(self.chart, 1)


class MetricHistoryCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(260)
        self.series: list[tuple[str, list[float]]] = []

    def set_series(self, series: list[tuple[str, list[float]]]):
        self.series = [(name, list(values)) for name, values in series if len(values) >= 2]
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(38, 18, -18, -34)
        painter.setPen(QPen(QColor("#E3EBE5"), 1))
        for index in range(5):
            y = rect.top() + rect.height() * index / 4
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        if not self.series:
            painter.setPen(QColor("#71877B"))
            painter.setFont(QFont("Microsoft YaHei UI", 10))
            painter.drawText(
                QRectF(rect),
                Qt.AlignmentFlag.AlignCenter,
                "尚无可比较的历史指标\n接入真实评测与运行记录后生成曲线",
            )
            painter.end()
            return
        colors = ("#16845A", "#3D83B4", "#8064B5", "#C58A38")
        for idx, (name, values) in enumerate(self.series):
            low, high = min(values), max(values)
            span = max(high - low, 1e-9)
            points = []
            for n, value in enumerate(values):
                x = rect.left() + rect.width() * n / (len(values) - 1)
                y = rect.bottom() - rect.height() * (value - low) / span
                points.append(QPointF(x, y))
            painter.setPen(QPen(QColor(colors[idx % len(colors)]), 2))
            for a, b in zip(points, points[1:]):
                painter.drawLine(a, b)
        painter.end()


class ContextInformationPanel(QWidget):
    """Optional right-side context panel; no second assistant runtime."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        self.tabs = QTabWidget()
        explanation = QWidget()
        e_layout = QVBoxLayout(explanation)
        e_label = QLabel("选中页面对象后，在此展示解释、上下文和下一步建议。")
        e_label.setObjectName("mutedText")
        e_label.setWordWrap(True)
        e_layout.addWidget(e_label)
        evidence = QWidget()
        ev_layout = QVBoxLayout(evidence)
        self.evidence_table = QTableWidget(0, 3)
        self.evidence_table.setHorizontalHeaderLabels(["来源", "证据位置", "可信状态"])
        self.evidence_table.horizontalHeader().setStretchLastSection(True)
        ev_layout.addWidget(self.evidence_table)
        actions = QWidget()
        a_layout = QVBoxLayout(actions)
        self.action_detail = QPlainTextEdit()
        self.action_detail.setReadOnly(True)
        self.action_detail.setPlaceholderText("选择一项操作后显示权限、执行状态和审计信息。")
        a_layout.addWidget(self.action_detail)
        self.tabs.addTab(explanation, "AI 解释")
        self.tabs.addTab(evidence, "证据")
        self.tabs.addTab(actions, "操作详情")
        root.addWidget(self.tabs)
