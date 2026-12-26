"""Historical mentor matching page with provenance-aware local knowledge base."""
from __future__ import annotations
from app.core.paths import get_data_dir

from PySide6.QtCore import Qt

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QInputDialog,
    QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from app.desktop.data import ROOT
from app.desktop.signoff_mode import p8_signoff_mode
from app.historical.service import HistoricalMentorService


class HistoricalMentorPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.service = HistoricalMentorService(ROOT)
        self.signoff = p8_signoff_mode()
        self.latest_match: dict = {}
        self.bootstrap_error = ""
        # Opening a panel must not initialize or mutate its repository.
        # Starter records remain available through the explicit import action.
        self._build_ui()
        self.refresh_library()

    @staticmethod
    def _items(text: str) -> list[str]:
        values = [part.strip(" \t，,；;") for line in text.splitlines() for part in line.split("，")]
        return list(dict.fromkeys(item for item in values if item))

    def _build_ui(self):
        from app.desktop.visual_workspaces import visual_card, status_pill

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(9)

        intro_card, intro_layout = visual_card(
            "历史人物与史料",
            "以有来源的成长轨迹作为比较材料；输出匹配理由、史料可信度、情境差异与可迁移策略，不判断你‘像谁’。",
        )
        intro_layout.addWidget(status_pill("来源与出处必须可追溯", "good"), 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(intro_card)

        actions = QHBoxLayout()
        self.load_profile_button = QPushButton("读取已确认个人笔记（只读）")
        self.import_button = QPushButton("导入人物 JSON")
        self.ingest_button = QPushButton("导入原始史料")
        self.match_button = QPushButton("开始多维匹配")
        self.match_button.setObjectName("visualPrimaryButton")
        self.adopt_button = QPushButton("采纳选中策略")
        self.refresh_button = QPushButton("刷新人物库")
        for button in (self.load_profile_button, self.import_button, self.ingest_button,
                       self.match_button, self.adopt_button, self.refresh_button):
            actions.addWidget(button)
        root.addLayout(actions)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        profile_card, profile_layout = visual_card(
            "当前成长画像",
            "仅用于本次匹配；用户事实与模型假设保持区分。",
        )
        self.session_id = QLineEdit("my_growth")
        self.problem = QPlainTextEdit()
        self.problem.setPlaceholderText("当前最需要解决的问题或发展选择（必填）")
        self.problem.setMaximumHeight(72)
        self.stage = QLineEdit()
        self.stage.setPlaceholderText("例如：当前职业或成长阶段")
        profile_form = QFormLayout()
        profile_form.addRow("会话 ID", self.session_id)
        profile_form.addRow("当前问题", self.problem)
        profile_form.addRow("当前阶段", self.stage)
        profile_layout.addLayout(profile_form)

        self.strengths = QPlainTextEdit()
        self.strengths.setPlaceholderText("已由真实经历验证的优势；每行一项")
        self.strengths.setMaximumHeight(70)
        self.interests = QPlainTextEdit()
        self.interests.setPlaceholderText("兴趣与长期关注领域；每行一项")
        self.interests.setMaximumHeight(70)
        self.values = QPlainTextEdit()
        self.values.setPlaceholderText("价值取向；每行一项")
        self.values.setMaximumHeight(70)
        self.goals = QPlainTextEdit()
        self.goals.setPlaceholderText("长期目标；每行一项")
        self.goals.setMaximumHeight(70)
        self.constraints = QPlainTextEdit()
        self.constraints.setPlaceholderText("现实条件与资源约束；每行一项")
        self.constraints.setMaximumHeight(70)

        profile_tabs = QTabWidget()
        profile_tabs.setObjectName("visualTabs")
        page_strength = QWidget()
        form_strength = QFormLayout(page_strength)
        form_strength.addRow("已验证优势", self.strengths)
        form_strength.addRow("兴趣", self.interests)
        profile_tabs.addTab(page_strength, "优势与兴趣")
        page_values = QWidget()
        form_values = QFormLayout(page_values)
        form_values.addRow("价值观", self.values)
        form_values.addRow("长期目标", self.goals)
        profile_tabs.addTab(page_values, "价值与目标")
        page_constraints = QWidget()
        form_constraints = QFormLayout(page_constraints)
        form_constraints.addRow("现实约束", self.constraints)
        profile_tabs.addTab(page_constraints, "现实约束")
        profile_layout.addWidget(profile_tabs, 1)
        splitter.addWidget(profile_card)

        result_card, result_layout = visual_card(
            "历史人物匹配",
            "匹配分数仅用于透明排序，不代表人格诊断或成功概率。",
        )
        self.results = QTableWidget(0, 5)
        self.results.setHorizontalHeaderLabels(["人物", "时代", "匹配分数", "史料可信度", "相关阶段"])
        self.results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results.verticalHeader().setVisible(False)
        self.results.horizontalHeader().setStretchLastSection(True)
        result_layout.addWidget(self.results, 1)
        splitter.addWidget(result_card)

        detail_card, detail_layout = visual_card(
            "史料证据与迁移策略",
            "选择匹配结果后查看来源、证据片段、情境差异、可迁移原则和限制。",
        )
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("尚未选择匹配结果。执行匹配并选择人物后，这里显示真实证据和解释。")
        self.detail.setObjectName("visualReadOnlyLog")
        detail_layout.addWidget(self.detail, 1)
        splitter.addWidget(detail_card)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 5)
        root.addWidget(splitter, 1)

        self.library_status = QLabel("人物库：读取中")
        self.library_status.setObjectName("visualSubtitle")
        self.library_status.setWordWrap(True)
        root.addWidget(self.library_status)

        self.load_profile_button.clicked.connect(self.load_profile)
        self.import_button.clicked.connect(self.import_people)
        self.ingest_button.clicked.connect(self.ingest_source)
        self.match_button.clicked.connect(self.run_match)
        self.adopt_button.clicked.connect(self.adopt_selected)
        self.refresh_button.clicked.connect(self.refresh_library)
        self.results.itemSelectionChanged.connect(self.show_selected)

    def refresh_library(self):
        status = self.service.status()
        message = (
            f"历史人物库：{status['people']} 人 · {status['sources']} 条来源 · "
            f"{status['trajectory_claims']} 条成长轨迹 · {status.get('source_chunks', 0)} 个原始史料片段 · "
            f"{status['adopted_strategies']} 条已采纳策略。仅导入带有来源和出处定位的记录。"
        )
        if self.bootstrap_error:
            message += " " + self.bootstrap_error
        if self.signoff and not status["database_exists"]:
            message += " 当前为 P8 只读签收模式，尚未初始化人物库。"
        self.library_status.setText(message)

    def load_profile(self):
        try:
            profile = self.service.load_confirmed_profile(get_data_dir(root=ROOT) / "user_memory.db", self.session_id.text().strip())
            self.problem.setPlainText(profile.get("problem", ""))
            self.stage.setText(profile.get("current_stage", ""))
            self.strengths.setPlainText("\n".join(profile.get("strengths", [])))
            self.interests.setPlainText("\n".join(profile.get("interests", [])))
            self.values.setPlainText("\n".join(profile.get("values", [])))
            self.goals.setPlainText("\n".join(profile.get("goals", [])))
            self.constraints.setPlainText("\n".join(profile.get("constraints", [])))
            QMessageBox.information(self, "个人画像", "已读取用户确认笔记和用户自己的历史问题。模型生成的假设不会自动标记为已验证优势。")
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"{type(exc).__name__}: {exc}")

    def import_people(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择历史人物资料 JSON", str(ROOT / "templates"), "JSON 文件 (*.json)")
        if not path:
            return
        try:
            try:
                result = self.service.import_json(path)
            except ValueError as exc:
                if "人物已存在" not in str(exc):
                    raise
                answer = QMessageBox.question(
                    self, "更新人物资料", str(exc) + "\n是否覆盖该人物的旧史料记录？旧采纳策略会一并失效。"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                result = self.service.import_json(path, overwrite=True)
            self.refresh_library()
            QMessageBox.information(self, "导入完成", f"已导入 {result['count']} 人：\n" + "、".join(result["imported"]))
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", f"{type(exc).__name__}: {exc}")

    def ingest_source(self):
        people = self.service.store.get_people()
        if not people:
            QMessageBox.information(self, "导入原始史料", "请先导入人物 JSON 元数据。")
            return
        labels = [f"{item['name']} ({item['person_id']})" for item in people]
        person_label, ok = QInputDialog.getItem(self, "选择人物", "为哪位人物导入原始史料？", labels, 0, False)
        if not ok or not person_label:
            return
        person = people[labels.index(person_label)]
        sources = person["sources"]
        if not sources:
            QMessageBox.information(self, "导入原始史料", "该人物没有来源元数据，请先导入 source 记录。")
            return
        source_labels = [f"{item['title']} ({item['source_id']})" for item in sources]
        source_label, ok = QInputDialog.getItem(self, "选择来源", "将本地文档绑定到哪条来源？", source_labels, 0, False)
        if not ok or not source_label:
            return
        source = sources[source_labels.index(source_label)]
        path, _ = QFileDialog.getOpenFileName(
            self, "选择本地史料文件", str(ROOT / "sources"),
            "史料文件 (*.txt *.md *.html *.htm *.pdf *.rst *.csv)"
        )
        if not path:
            return
        try:
            result = self.service.ingest_source_file(person["person_id"], source["source_id"], path)
            self.refresh_library()
            QMessageBox.information(
                self, "史料导入完成",
                f"已保存 {result['chunks']} 个文本片段。\nSHA-256：{result['content_sha256']}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "史料导入失败", f"{type(exc).__name__}: {exc}")

    def _profile(self) -> dict:
        return {
            "problem": self.problem.toPlainText().strip(),
            "current_stage": self.stage.text().strip(),
            "strengths": self._items(self.strengths.toPlainText()),
            "interests": self._items(self.interests.toPlainText()),
            "values": self._items(self.values.toPlainText()),
            "goals": self._items(self.goals.toPlainText()),
            "constraints": self._items(self.constraints.toPlainText()),
        }

    def run_match(self):
        try:
            self.latest_match = self.service.match(self._profile(), persist=not self.signoff)
            rows = self.latest_match["results"]
            self.results.setRowCount(len(rows))
            for row, item in enumerate(rows):
                values = (item["name"], item["era"], f"{item['match_score']:.2f}/100",
                          f"{item['evidence_confidence']:.2f}", item["trajectory"]["stage"])
                for col, value in enumerate(values):
                    self.results.setItem(row, col, QTableWidgetItem(str(value)))
            if rows:
                self.results.selectRow(0)
            self.detail.setPlainText(self.latest_match["notice"])
        except Exception as exc:
            QMessageBox.warning(self, "匹配失败", f"{type(exc).__name__}: {exc}")

    def _selected_result(self):
        row = self.results.currentRow()
        results = self.latest_match.get("results", [])
        return results[row] if 0 <= row < len(results) else None

    def show_selected(self):
        item = self._selected_result()
        if not item:
            return
        claim = item["trajectory"]
        lines = [
            f"人物：{item['name']}（{item['era']}）",
            f"匹配分数：{item['match_score']}/100；史料可信度：{item['evidence_confidence']}",
            "匹配分数解释：" + item["score_interpretation"],
            "\n五维匹配：",
            json.dumps(item["dimensions"], ensure_ascii=False, indent=2),
            "\n人物概述：" + item["overview"],
            f"\n成长阶段：{claim['stage']}（{claim['period']}）",
            "历史条件：" + claim["context"],
            "具体行动：" + "；".join(claim["actions"]),
            "结果记录：" + "；".join(claim["outcomes"]),
            "可迁移策略：" + "；".join(claim["strategies"]),
            "情境差异/限制：" + "；".join(item["limitations"] + claim["constraints"]),
            "\n检索到的原始史料片段：",
        ]
        for evidence in item.get("retrieved_evidence", []):
            lines.append(
                f"- {evidence['title']} | {evidence['publisher']} | score={evidence['retrieval_score']}\n"
                f"  定位：{evidence['locator']}；字符范围：{evidence['char_start']}-{evidence['char_end']}\n"
                f"  {evidence['content']}"
            )
        lines.append("\n史料来源：")
        for source in item["sources"]:
            lines.append(
                f"- {source['title']} | {source['publisher']} | {source['verification_status']}\n"
                f"  {source['url']}\n  定位：{source['locator']}\n  说明：{source['notes']}"
            )
        self.detail.setPlainText("\n".join(lines))

    def adopt_selected(self):
        item = self._selected_result()
        if not item or not self.latest_match.get("match_id"):
            QMessageBox.information(self, "采纳策略", "请先执行匹配并选择一条结果。")
            return
        claim = item["trajectory"]
        strategy = "；".join(claim["strategies"])
        answer = QMessageBox.question(
            self, "确认采纳历史策略",
            f"是否将以下策略加入成长导师的后续上下文？\n\n{item['name']}：{strategy}\n\n"
            "采纳只表示将其作为启发性参考，不表示历史情境与你完全相同。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = self.service.adopt_strategy(
                self.latest_match["match_id"], item["person_id"], claim["claim_id"], strategy,
                "用户在历史人物导师页面明确采纳。",
            )
            self.refresh_library()
            QMessageBox.information(self, "已采纳", f"策略已保存：{result['adoption_id']}\n后续相关成长导师对话可检索该策略。")
        except Exception as exc:
            QMessageBox.warning(self, "采纳失败", f"{type(exc).__name__}: {exc}")
