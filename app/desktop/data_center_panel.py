from __future__ import annotations
import json
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QMessageBox
from app.superagent.unified_data_center import UnifiedDataCenter

class DataCenterPanel(QWidget):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.service = UnifiedDataCenter(root)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.status_label = QLabel("统一数据中心：等待读取")
        self.refresh_button = QPushButton("刷新状态")
        self.sync_button = QPushButton("同步数据目录")
        self.refresh_button.clicked.connect(self.refresh)
        self.sync_button.clicked.connect(self.sync)
        row.addWidget(self.status_label, 1)
        row.addWidget(self.refresh_button)
        row.addWidget(self.sync_button)
        layout.addLayout(row)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output, 1)

    def refresh(self):
        try:
            result = self.service.status()
            result["project_dashboard"] = self.service.project_dashboard()
            self.output.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))
            self.status_label.setText(
                f"数据源 {result.get('sources', 0)} · 记录引用 {result.get('records', 0)} · 项目 {result.get('projects', 0)}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "数据中心读取失败", f"{type(exc).__name__}: {exc}")

    def sync(self):
        try:
            result = self.service.sync()
            result["project_dashboard"] = self.service.project_dashboard()
            self.output.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))
            self.status_label.setText(
                f"同步完成 · {result['existing_sources']} 个现存数据源 · {result['records']} 条元数据引用"
            )
        except Exception as exc:
            QMessageBox.critical(self, "数据目录同步失败", f"{type(exc).__name__}: {exc}")
