"""Offline device enrollment and manual transfer. No server is started."""

from pathlib import Path
import sqlite3
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QInputDialog,
)
from app.desktop.local_job import run_local
from app.desktop.workspace_sources import engine_path
from app.ingestion.device_sync import import_packet, pair, revoke
from app.memory.workspace_records import entries


class DeviceDialog(QDialog):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.path = engine_path(root)
        self.setWindowTitle("跨设备离线采集")
        self.resize(680, 400)
        layout = QVBoxLayout(self)
        info = QLabel(
            "① 导出速记页，复制到个人设备，用支持 Web Crypto 的浏览器打开。\n"
            "② 配对设备，私下保管 .gmkey 文件。持有该文件的人可以提交记录。\n"
            "③ 选择配对文件导出 .gmnotes 同步包，在这里导入后到快速记录逐条审核。\n"
            "同步包为明文。撤销后停止接收，已采纳经历保留。"
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        self.list = QListWidget()
        layout.addWidget(self.list)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        actions = QHBoxLayout()
        for label, key in (
            ("导出速记页", "export"),
            ("配对设备", "pair"),
            ("导入同步包", "import"),
            ("撤销配对", "revoke"),
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, k=key: self.execute(k))
            actions.addWidget(button)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.reload()

    def reload(self):
        self.list.clear()
        self.devices = []
        try:
            self.devices = entries(self.path, ["device"])
            for row in self.devices:
                f = row["fields"]
                self.list.addItem(
                    f"{f['title']} · {f['device'][:8]} · {f['status']} · 已接收 {f['cursor']} 条"
                )
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.message.setText(str(exc))

    def execute(self, action):
        try:
            if action == "export":
                dest, _ = QFileDialog.getSaveFileName(
                    self, "导出到新文件", "成长速记.html", "网页 (*.html)"
                )
                if not dest:
                    return
                with Path(dest).open("xb") as f:
                    f.write(Path(__file__).with_name("offline_capture.html").read_bytes())
                self.message.setText("已导出离线网页，不含个人数据或配对信息。")
            elif action == "pair":
                label, ok = QInputDialog.getText(self, "设备配对", "设备名称")
                if not ok:
                    return
                dest, _ = QFileDialog.getSaveFileName(
                    self, "请存入私有目录", "设备配对.gmkey", "配对文件 (*.gmkey)"
                )
                if not dest:
                    return
                pair(self.path, label, dest)
                self.message.setText("请私下将配对文件复制给该设备，避免分享。")
            elif action == "import":
                packet, _ = QFileDialog.getOpenFileName(
                    self, "选择离线记录", "", "同步包 (*.gmnotes)"
                )
                if not packet:
                    return
                pairing, _ = QFileDialog.getOpenFileName(
                    self, "选择对应设备的配对文件", "", "配对文件 (*.gmkey)"
                )
                if not pairing:
                    return
                path = self.path
                count = run_local(self, "验证同步包", lambda: import_packet(path, packet, pairing))
                self.message.setText(
                    f"接收 {count} 条新记录，同一事件自动去重。请到快速记录查看待审核列表。"
                )
            else:
                idx = self.list.currentRow()
                if idx < 0:
                    self.message.setText("请选择一台设备。")
                    return
                if (
                    QMessageBox.question(
                        self,
                        "撤销配对",
                        "停止接收该设备的记录？该设备未采纳的记录也会退出待审列表。",
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                revoke(self.path, self.devices[idx]["fields"]["device"])
                self.message.setText("设备配对已撤销。")
            self.reload()
        except (ValueError, OSError, sqlite3.Error, RecursionError) as exc:
            self.message.setText("操作未完成 · " + str(exc))
