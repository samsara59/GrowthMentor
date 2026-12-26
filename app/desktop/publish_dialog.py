"""A separate, opt-in outbound surface. Never preselect a draft for transmission."""

import json
import sqlite3
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.desktop.local_job import run_local
from app.desktop.workspace_sources import engine_path
from app.memory import content_drafts as posts
from app.memory import publishing as api
from app.memory.workspace_records import entries


class PublishDialog(QDialog):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.setWindowTitle("逐版授权与发布回执")
        self.path = engine_path(root)
        self.resize(780, 660)
        layout = QVBoxLayout(self)
        note = QLabel(
            "请核对本版全部内容及目标账号。本机导出许可不授予发布权限。小红书分享页仅携带公开图片，文案和发布需在客户端确认。"
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.draft = QComboBox()
        self.draft.addItem("选择已保存的草稿")
        for row in entries(self.path, [posts.DRAFT]):
            f = row["fields"]
            self.draft.addItem(f"{f['channel']} · {f['title']} · v{row['revision']}", row)
        layout.addWidget(self.draft)
        self.preview = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.preview)
        form = QFormLayout()
        self.account = QLineEdit(readOnly=True)
        self.media = QLineEdit()
        form.addRow("目标应用", self.account)
        form.addRow("封面 ID 或图片链接", self.media)
        layout.addLayout(form)
        self.actions = {}

        def buttons(names):
            line = QHBoxLayout()
            for key, label in names:
                btn = QPushButton(label)
                btn.setAutoDefault(False)
                btn.clicked.connect(lambda checked=False, k=key: self.act(k))
                line.addWidget(btn)
                self.actions[key] = btn
            layout.addLayout(line)

        buttons(
            [
                ("upload", "上传公众号草稿"),
                ("submit", "提交公众号发布"),
                ("share", "生成小红书分享页"),
            ]
        )
        layout.addWidget(QLabel("历史回执 · 查询或登记时以此处选项为准"))
        self.receipt = QComboBox()
        layout.addWidget(self.receipt)
        self.info = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.info)
        buttons(
            [
                ("poll", "查询公众号发布结果"),
                ("link", "登记小红书笔记链接"),
                ("refresh", "刷新回执"),
            ]
        )
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.draft.currentIndexChanged.connect(self.render)
        self.receipt.currentIndexChanged.connect(self.details)
        self.render()
        self.reload()

    def render(self):
        row = self.draft.currentData()
        f = row["fields"] if row else {}
        channel = f.get("channel")
        self.account.setText(api.destination(channel) if row else "")
        self.account.setPlaceholderText("尚未配置平台账号")
        self.preview.setPlainText(posts.format_post(f) if row else "")
        self.media.clear()
        self.media.setPlaceholderText(
            "公众号封面素材 ID" if channel == api.WECHAT else "公开 HTTPS 图片地址，多张用空格分隔"
        )
        for cmd in ("upload", "submit", "share"):
            self.actions[cmd].setEnabled(channel == (api.RED if cmd == "share" else api.WECHAT))

    def reload(self):
        self.receipt.clear()
        for row in entries(self.path, [api.RECEIPT]):
            f = row["fields"]
            self.receipt.addItem(
                f"{f['channel']} · {f['title']} · v{f['draft_revision']} · {f['status']}", row
            )
        self.details()

    def details(self):
        row = self.receipt.currentData()
        self.info.setPlainText(
            json.dumps(row["fields"], ensure_ascii=False, indent=2) if row else ""
        )

    def act(self, cmd):
        path = self.path
        row = self.draft.currentData()
        receipt = self.receipt.currentData()
        account = self.account.text()
        media = self.media.text().strip()
        try:
            if cmd == "refresh":
                self.reload()
                return
            if cmd in ("poll", "link"):
                if not receipt:
                    raise ValueError("请先选择回执。")
                if cmd == "link":
                    link, ok = QInputDialog.getText(self, "手动登记", "小红书公开笔记链接")
                    if not ok:
                        return
                    api.note_link(path, receipt, link.strip())
                    self.status.setText("已登记，未经平台验证。")
                else:
                    self.status.setText(
                        run_local(self, "查询发布结果", lambda: api.poll(path, receipt))
                    )
            else:
                if not row or not account:
                    raise ValueError("请选择草稿并配置目标账号。")
                if cmd == "submit":
                    if not receipt or receipt["entry_id"] != api.receipt_key(row, account):
                        raise ValueError("请先选择对应版本的上传回执。")
                    media = receipt["fields"]["cover"]
                caption = self.actions[cmd].text()
                detail = f"{self.draft.currentText()}\n目标应用 {account}\n素材 {media}\n"
                if cmd == "submit":
                    detail += "此操作可能直接公开文章，无法在此撤销。"
                elif cmd == "upload":
                    detail += "将预览内容传至公众号后台，暂不发布。"
                else:
                    detail += "只生成带临时签名的分享页，请部署在获批的受控域名。"
                question = QMessageBox(
                    QMessageBox.Warning, caption, detail, QMessageBox.Yes | QMessageBox.No, self
                )
                question.setTextFormat(Qt.PlainText)
                question.setDefaultButton(QMessageBox.No)
                if question.exec() != QMessageBox.Yes:
                    return
                if cmd == "share":
                    target, _ = QFileDialog.getSaveFileName(
                        self, "保存临时分享页", "", "分享页 (*.html)"
                    )
                    if not target:
                        return
                    api.red_share(path, row, account, media.split(), target, confirmed=True)
                    self.status.setText("分享页已生成，请尽快使用并在使用后移除。")
                else:
                    self.status.setText(
                        run_local(
                            self,
                            caption,
                            lambda: api.wechat(
                                path, row, account, cmd, cover=media, confirmed=True
                            ),
                        )
                    )
            self.reload()
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.status.setText(str(exc))
            self.reload()
