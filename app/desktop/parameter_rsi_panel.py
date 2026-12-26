"""P6 GUI: curated SFT data, local model preflight, LoRA run and governed adapter review."""
from __future__ import annotations

import json

from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QDoubleSpinBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QFileDialog,
)

from app.desktop.data import ROOT
from app.desktop.gateway_jobs import OperationQThread
from app.desktop.rsi_job_panel import RSIJobPanel
from app.desktop.gateway_protocol import invoke_gateway

MARKER = "GM_PARAMETER_RSI_JSON:"
CONFIRMATION = "TRAIN_P6_PARAMETER_RSI"


def _invoke(payload: dict, timeout: int = 180) -> dict:
    return invoke_gateway(
        "app.desktop.parameter_rsi_gateway", MARKER, payload,
        timeout=timeout, error_limit=1600,
        missing="P6 子进程没有返回结构化结果", failure="P6 操作失败",
    )


class ParameterRSIJob(OperationQThread):
    error_limit = 1200

    def execute(self):
        timeout = 6 * 60 * 60 if self.operation == "run_training" else 300
        return {"operation": self.operation, "data": self.invoke(_invoke, timeout)}


class ParameterRSIPanel(RSIJobPanel):
    """Governed P6 workbench. No auto-download, auto-training or production hot-swap."""

    job_type = ParameterRSIJob
    phase = "P6"
    busy_message = "P6 正在处理。训练可能持续较长时间；原始模型、源数据库和生产 Brain 保持不变。"
    failure_message = "P6 操作失败；未自动发布或切换模型。"
    block_close_while_running = True

    def _build_ui(self):
        root = QVBoxLayout(self)
        intro = QLabel(
            "P6 优化模型参数，但不直接改写生产 Brain。只接受本地 Hugging Face 检查点和经过本人归属、人工确认、隐私审核的 JSONL 样本。"
            "Ollama 中的 GGUF/blob 模型只用于推理，不能直接作为本阶段训练检查点。训练必须单独确认；适配器评估、批准和生产接入彼此分离。"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        status_row = QHBoxLayout()
        self.status_label = QLabel("尚未读取 P6 状态；点击刷新状态。")
        self.status_label.setWordWrap(True)
        self.refresh_button = QPushButton("刷新状态")
        self.refresh_button.clicked.connect(self.refresh)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.refresh_button)
        root.addLayout(status_row)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_data_tab(), "1. 训练数据")
        self.tabs.addTab(self._build_model_tab(), "2. 本地模型与显存")
        self.tabs.addTab(self._build_training_tab(), "3. 训练计划与执行")
        self.tabs.addTab(self._build_adapter_tab(), "4. 适配器评估与审核")
        root.addWidget(self.tabs, 1)
        footer = QLabel(
            "RTX 3060 6GB：优先 <=0.5B 本地 HF 模型；1.5B 仅在 QLoRA、依赖可用且空闲显存 >=4.5GB 时考虑；4B/8B 不在本阶段训练目标内。"
            "不自动下载、不自动安装依赖、不覆盖基础权重、不热切换生产模型。"
        )
        footer.setWordWrap(True)
        root.addWidget(footer)

    def _build_data_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.dataset_name = QLineEdit("personal_curated_sft")
        self.dataset_path = QLineEdit()
        browse = QPushButton("选择 JSONL")
        browse.clicked.connect(self._browse_dataset)
        path_row = QHBoxLayout()
        path_row.addWidget(self.dataset_path, 1)
        path_row.addWidget(browse)
        form.addRow("数据集名称", self.dataset_name)
        form.addRow("本地 JSONL", path_row)
        layout.addLayout(form)
        self.import_dataset_button = QPushButton("导入并按来源隔离切分")
        self.import_dataset_button.clicked.connect(self.import_dataset)
        layout.addWidget(self.import_dataset_button)
        layout.addWidget(QLabel(
            "每条样本必须含 instruction、output、source_ref、source_group、review_status=accepted、"
            "actor_attribution=user、privacy_reviewed=true。至少 30 条去重样本、5 个独立来源组；同一来源组不会跨 train/validation/test。"
        ))
        self.dataset_table = QTableWidget(0, 7)
        self.dataset_table.setHorizontalHeaderLabels(["数据集 ID", "名称", "总数", "Train", "Validation", "Test", "来源组"])
        self.dataset_table.horizontalHeader().setStretchLastSection(True)
        self.dataset_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.dataset_table, 1)
        return page

    def _build_model_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.model_name = QLineEdit("local_hf_base")
        self.model_path = QLineEdit()
        browse = QPushButton("选择本地模型目录")
        browse.clicked.connect(self._browse_model)
        path_row = QHBoxLayout()
        path_row.addWidget(self.model_path, 1)
        path_row.addWidget(browse)
        form.addRow("模型名称", self.model_name)
        form.addRow("本地 HF 模型目录", path_row)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        self.inspect_model_button = QPushButton("检查模型与显存")
        self.inspect_model_button.clicked.connect(self.inspect_model)
        self.register_model_button = QPushButton("登记本地模型")
        self.register_model_button.clicked.connect(self.register_model)
        buttons.addWidget(self.inspect_model_button)
        buttons.addWidget(self.register_model_button)
        layout.addLayout(buttons)
        self.model_detail = QPlainTextEdit()
        self.model_detail.setReadOnly(True)
        self.model_detail.setPlaceholderText("显示本地模型架构、参数量估算、CUDA、显存、训练依赖与阻断原因。")
        layout.addWidget(self.model_detail, 1)
        self.model_table = QTableWidget(0, 5)
        self.model_table.setHorizontalHeaderLabels(["模型 ID", "名称", "类型", "估算参数", "状态"])
        self.model_table.horizontalHeader().setStretchLastSection(True)
        self.model_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.model_table, 1)
        return page

    def _build_training_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.model_combo = QComboBox()
        self.dataset_combo = QComboBox()
        self.rank = QComboBox(); self.rank.addItems(["4", "8", "16"]); self.rank.setCurrentText("8")
        self.alpha = QComboBox(); self.alpha.addItems(["8", "16", "32"]); self.alpha.setCurrentText("16")
        self.epochs = QSpinBox(); self.epochs.setRange(1, 3); self.epochs.setValue(1)
        self.max_length = QComboBox(); self.max_length.addItems(["256", "512", "768"]); self.max_length.setCurrentText("512")
        self.learning_rate = QDoubleSpinBox(); self.learning_rate.setDecimals(5); self.learning_rate.setRange(0.00001, 0.0005); self.learning_rate.setSingleStep(0.00005); self.learning_rate.setValue(0.0002)
        form.addRow("基础模型", self.model_combo)
        form.addRow("训练数据集", self.dataset_combo)
        form.addRow("LoRA rank", self.rank)
        form.addRow("LoRA alpha", self.alpha)
        form.addRow("Epochs", self.epochs)
        form.addRow("最大序列长度", self.max_length)
        form.addRow("学习率", self.learning_rate)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.plan_button = QPushButton("创建训练计划（不训练）")
        self.plan_button.clicked.connect(self.create_plan)
        self.train_button = QPushButton("运行 LoRA/QLoRA 训练")
        self.train_button.clicked.connect(self.run_training)
        row.addWidget(self.plan_button)
        row.addWidget(self.train_button)
        layout.addLayout(row)
        self.plan_detail = QPlainTextEdit()
        self.plan_detail.setReadOnly(True)
        self.plan_detail.setPlaceholderText("创建计划只做预检查，不下载、不训练、不更改模型。")
        layout.addWidget(self.plan_detail, 1)
        return page

    def _build_adapter_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.adapter_table = QTableWidget(0, 7)
        self.adapter_table.setHorizontalHeaderLabels(["Adapter ID", "Run ID", "状态", "Base test loss", "Final test loss", "路径", "指纹"])
        self.adapter_table.horizontalHeader().setStretchLastSection(True)
        self.adapter_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.adapter_table, 1)
        self.adapter_note = QLineEdit()
        self.adapter_note.setPlaceholderText("人工评估理由（至少 8 个字符）")
        layout.addWidget(self.adapter_note)
        buttons = QHBoxLayout()
        self.approve_adapter_button = QPushButton("批准为隔离可用版本")
        self.reject_adapter_button = QPushButton("拒绝适配器")
        self.rollback_adapter_button = QPushButton("撤销已批准适配器")
        self.approve_adapter_button.clicked.connect(lambda: self.review_adapter("approve"))
        self.reject_adapter_button.clicked.connect(lambda: self.review_adapter("reject"))
        self.rollback_adapter_button.clicked.connect(self.rollback_adapter)
        for button in (self.approve_adapter_button, self.reject_adapter_button, self.rollback_adapter_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        layout.addWidget(QLabel("批准只登记为隔离适配器，不改变生产 Brain 当前模型；生产接入留到 P8 独立验收。"))
        return page

    def _browse_dataset(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择审核后的 SFT JSONL", str(ROOT), "JSONL (*.jsonl)")
        if path:
            self.dataset_path.setText(path)

    def _browse_model(self):
        path = QFileDialog.getExistingDirectory(self, "选择本地 Hugging Face 模型目录", str(ROOT))
        if path:
            self.model_path.setText(path)

    def _payload_config(self):
        return {"rank": int(self.rank.currentText()), "alpha": int(self.alpha.currentText()), "epochs": self.epochs.value(),
                "max_length": int(self.max_length.currentText()), "learning_rate": self.learning_rate.value()}

    def _job_buttons(self):
        return (
            self.import_dataset_button, self.inspect_model_button, self.register_model_button,
            self.plan_button, self.train_button, self.approve_adapter_button,
            self.reject_adapter_button, self.rollback_adapter_button,
        )

    def import_dataset(self):
        if not self.dataset_path.text().strip():
            QMessageBox.information(self, "缺少数据集", "请选择本地 JSONL 文件。")
            return
        self._start("import_dataset", {"path": self.dataset_path.text().strip(), "name": self.dataset_name.text().strip()})

    def inspect_model(self):
        if not self.model_path.text().strip():
            QMessageBox.information(self, "缺少模型目录", "请选择本地 Hugging Face 模型目录。")
            return
        self._start("inspect_model", {"local_path": self.model_path.text().strip()})

    def register_model(self):
        if not self.model_path.text().strip():
            QMessageBox.information(self, "缺少模型目录", "请先选择并检查本地模型目录。")
            return
        self._start("register_model", {"display_name": self.model_name.text().strip(), "local_path": self.model_path.text().strip()})

    def create_plan(self):
        if not self.model_combo.currentData() or not self.dataset_combo.currentData():
            QMessageBox.information(self, "缺少训练输入", "请先登记一个本地模型并导入一个合格数据集。")
            return
        self._start("create_plan", {"model_id": self.model_combo.currentData(),
                                     "dataset_id": self.dataset_combo.currentData(), "config": self._payload_config()})

    def run_training(self):
        if not self.model_combo.currentData() or not self.dataset_combo.currentData():
            QMessageBox.information(self, "缺少训练输入", "请先登记模型并导入数据集。")
            return
        answer = QMessageBox.warning(
            self, "确认启动本地参数训练",
            "即将使用本地 GPU 训练 LoRA/QLoRA。\n\n"
            "要求：已审核训练样本、已检查模型路径、空闲显存至少 4.5GB。\n"
            "基础权重不会覆盖，训练适配器不会自动接入生产 Brain。\n\n是否启动训练？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        payload = {"model_id": self.model_combo.currentData(), "dataset_id": self.dataset_combo.currentData(),
                   "config": self._payload_config(), "confirmation": CONFIRMATION}
        self._start("run_training", payload)

    def _selected_adapter(self):
        row = self.adapter_table.currentRow()
        if row < 0:
            return None
        item = self.adapter_table.item(row, 0)
        return item.data(256) if item else None

    def review_adapter(self, action: str):
        adapter_id = self._selected_adapter()
        if not adapter_id:
            QMessageBox.information(self, "选择适配器", "请先选择一个待审核适配器。")
            return
        note = self.adapter_note.text().strip()
        if len(note) < 8:
            QMessageBox.information(self, "补充审核理由", "请填写至少 8 个字符的人工评估理由。")
            return
        self._start("review_adapter", {"adapter_id": adapter_id, "action": action, "note": note})

    def rollback_adapter(self):
        adapter_id = self._selected_adapter()
        if not adapter_id:
            QMessageBox.information(self, "选择适配器", "请先选择一个已批准适配器。")
            return
        note = self.adapter_note.text().strip() or "用户主动撤销隔离适配器"
        self._start("rollback_adapter", {"adapter_id": adapter_id, "note": note})

    def _done(self, result: dict):
        operation, data = result["operation"], result["data"]
        if operation == "inspect_model":
            self.model_detail.setPlainText(json.dumps(data, ensure_ascii=False, indent=2))
        elif operation == "create_plan":
            self.plan_detail.setPlainText(json.dumps(data, ensure_ascii=False, indent=2))
            if not data.get("ready_to_train"):
                QMessageBox.warning(self, "训练条件未通过", "\n".join(data.get("preflight", {}).get("block_reasons", [])))
        elif operation == "run_training":
            self.plan_detail.setPlainText(json.dumps(data, ensure_ascii=False, indent=2))
            self.snapshot = data.get("snapshot", self.snapshot)
            QMessageBox.information(self, "训练完成", "适配器已保存为待审核版本，尚未接入生产 Brain。")
        elif operation == "snapshot":
            self.snapshot = data
        else:
            self.snapshot = data.get("snapshot", self.snapshot)
            if operation == "register_model":
                self.model_detail.setPlainText(json.dumps(data.get("model", {}), ensure_ascii=False, indent=2))
        if operation != "inspect_model" and operation != "create_plan":
            self._render_snapshot()
        self.status_label.setText("P6 操作完成；训练权重与生产 Brain 状态分离。")

    def _render_snapshot(self):
        models = self.snapshot.get("models", [])
        datasets = self.snapshot.get("datasets", [])
        adapters = self.snapshot.get("adapters", [])
        status = self.snapshot.get("status", {})
        env = status.get("environment", {})
        self.status_label.setText(
            f"P6 数据库：{'已创建' if status.get('database_exists') else '尚未创建'} · "
            f"模型 {len(models)} · 数据集 {len(datasets)} · 适配器 {len(adapters)} · "
            f"GPU {env.get('gpu_name') or '不可用'} · 空闲显存 {env.get('gpu_free_gb', 0)} GB"
        )
        self.model_table.setRowCount(len(models))
        self.model_combo.clear()
        for row, model in enumerate(models):
            values = (model["model_id"], model["display_name"], model["model_type"],
                      f"{(model.get('estimated_parameters') or 0)/1e9:.3f}B", model["status"])
            for col, value in enumerate(values):
                self.model_table.setItem(row, col, QTableWidgetItem(str(value)))
            self.model_combo.addItem(f"{model['display_name']} · {model['model_id']}", model["model_id"])
        self.dataset_table.setRowCount(len(datasets))
        self.dataset_combo.clear()
        for row, dataset in enumerate(datasets):
            values = (dataset["dataset_id"], dataset["name"], dataset["records_count"], dataset["train_count"],
                      dataset["validation_count"], dataset["test_count"], dataset["source_groups"])
            for col, value in enumerate(values):
                self.dataset_table.setItem(row, col, QTableWidgetItem(str(value)))
            self.dataset_combo.addItem(f"{dataset['name']} · {dataset['dataset_id']}", dataset["dataset_id"])
        self.adapter_table.setRowCount(len(adapters))
        for row, adapter in enumerate(adapters):
            values = (adapter["adapter_id"], adapter["run_id"], adapter["status"],
                      adapter.get("baseline_test_loss"), adapter.get("final_test_loss"),
                      adapter["adapter_path"], adapter["manifest_sha256"][:12])
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 0:
                    item.setData(256, adapter["adapter_id"])
                self.adapter_table.setItem(row, col, item)
