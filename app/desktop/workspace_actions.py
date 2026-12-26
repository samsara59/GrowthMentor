"""One contextual menu connects native pages to existing service panels."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.desktop.workspace_sources import WORKSPACE_DOMAINS
from app.desktop.local_job import run_local
from app.desktop.workspace_query import issues, notifications, page_hits, search

# Use existing lazily constructed tabs. Never run an operation just by navigating.
_TOOLS = {
    "autonomous": ("任务与授权", "work"),
    "knowledge_data": ("数据管理", "data_center"),
    "skills": ("能力工坊", "skill_builder"),
    "rsi": ("进化与评测", "rsi"),
    "settings": ("模型与工具", "model_tools"),
    "rsi.independent_eval": ("评测集管理", "evaluation"),
    "knowledge_data.library": ("书籍与资料", "books"),
    "knowledge_data.theory_history": ("人物档案", "historical"),
    "knowledge_data.ingestion_workbench": ("Joplin 导入", "joplin"),
}


def browse(window, title, hits, notes, *, query=None, select=None):
    dialog = QDialog(window)
    dialog.resize(800, 520)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    summary = QLabel(f"共 {len(hits)} 条" if hits else "当前范围内没有匹配记录")
    if notes:
        summary.setText(summary.text() + f" · {len(notes)} 项来源或范围提示（悬停查看）")
        summary.setToolTip("\n".join(notes))
    layout.addWidget(summary)
    items = QListWidget()
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    layout.addWidget(items, 2)
    layout.addWidget(preview, 1)
    for hit in hits:
        items.addItem(f"{hit.source}   {hit.title[:130]}")
    items.currentRowChanged.connect(
        lambda i: preview.setPlainText(hits[i].detail if i >= 0 else "")
    )
    row = QHBoxLayout()
    layout.addLayout(row)
    if select is not None:
        use = QPushButton("关联所选原文")
        use.setEnabled(bool(hits))
        use.clicked.connect(dialog.accept)
        row.addWidget(use)
    elif query is not None:
        if any(note.startswith("仅展示前") for note in notes):
            more = QPushButton("显示更多")
            more.clicked.connect(lambda: dialog.done(3))
            row.addWidget(more)
        ask = QPushButton("带到导师输入框")
        ask.clicked.connect(lambda: dialog.done(2))
        row.addWidget(ask)
        go = QPushButton("打开所在页")
        go.setEnabled(bool(hits))
        go.clicked.connect(dialog.accept)
        items.itemDoubleClicked.connect(dialog.accept)
        row.addWidget(go)
    close = QPushButton("关闭")
    close.clicked.connect(dialog.reject)
    row.addWidget(close)
    if hits:
        items.setCurrentRow(0)
    choice = dialog.exec()
    if choice == 1 and items.currentRow() >= 0:
        if select is not None:
            select(items.currentRow())
        else:
            window.navigate(hits[items.currentRow()].route)
    elif choice == 2:
        window._open_mentor()
        window.mentor_chat.message.appendPlainText(query)
    dialog.deleteLater()
    return choice


def find_records(window, root, query):
    limit = 100
    while True:
        try:
            hits, notes = run_local(
                window, "正在检索本机资料", lambda n=limit: search(root, query, n)
            )
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(window, "搜索失败", str(error))
            return
        if browse(window, f"本机搜索 · {query[:48]}", hits, notes, query=query) != 3:
            return
        limit *= 2


def fill_notifications(window, root):
    menu = window.notifications_menu
    menu.clear()
    hits, incomplete = notifications(root)
    import sqlite3
    from app.core.paths import get_data_dir
    from app.desktop.workspace_sources import engine_path
    from app.memory.experience_review import pending

    try:
        count = len(pending(get_data_dir(root=root), engine_path(root), issues=incomplete))
        if count:
            menu.addAction(f"{count} 条经历待审核", lambda: window._quick_capture(tab=1))
    except (OSError, ValueError, sqlite3.Error):
        incomplete.append("导入记录")
        count = 0
    if not hits and not count:
        menu.addAction("可读来源暂无待办").setEnabled(False)
    for hit in hits[:12]:
        action = menu.addAction(hit.title[:54].replace("&", "&&"))
        action.setToolTip(hit.detail)
        action.triggered.connect(lambda checked=False, route=hit.route: window.navigate(route))
    if len(hits) > 12:
        menu.addAction(f"查看全部 {len(hits)} 条", lambda: browse(window, "待处理", hits, []))
    if incomplete:
        menu.addAction(f"{len(incomplete)} 项来源不完整").setEnabled(False)


def _feedback(window, workspace, page, target):
    from app.desktop.feedback_workspace import FeedbackWorkspacePanel

    dialog = QDialog(window)
    dialog.setWindowTitle("错题与反思")
    dialog.resize(900, 530)
    panel = FeedbackWorkspacePanel(WORKSPACE_DOMAINS.get(workspace), dialog, domain_id=target)
    panel.tabs.setCurrentIndex(int(page.endswith("_reflections")))
    QVBoxLayout(dialog).addWidget(panel)
    dialog.exec()
    dialog.deleteLater()


def _tool(window, route):
    window._native_router._show_heading(True)
    window._navigate_workspace(route)


def _diagnostics(window, root):
    from app.desktop.workspace_health import diagnose

    details = run_local(window, "检查数据来源和本机模型", lambda: diagnose(root))
    dialog = QDialog(window)
    dialog.setWindowTitle("本机诊断 · 只读")
    dialog.resize(720, 500)
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setPlainText(details)
    QVBoxLayout(dialog).addWidget(text)
    dialog.exec()
    dialog.deleteLater()


def _backup(window, root, restore=False, *, complete=False):
    import sqlite3
    from PySide6.QtWidgets import QFileDialog
    from app.core.paths import get_data_dir
    from app.core.workspace_backup import backup_databases, backup_workspace, restore_copy
    from app.desktop.workspace_sources import engine_path

    note = (
        "将恢复到独立目录，保留运行中的原库。"
        if restore
        else (
            "包含数据目录、附件、书籍和项目配置，跳过链接及私密配置。请暂停资料编辑并预留两份副本空间。"
            if complete
            else "仅备份数据目录顶层 .db 和当前引擎库。"
        )
    )
    source = None
    if restore:
        source = QFileDialog.getExistingDirectory(window, "选择含 manifest.json 的本机备份目录")
        if not source:
            return
    folder = QFileDialog.getExistingDirectory(window, "选择本机私有目录 · 将新建独立子目录")
    if not folder:
        return
    if (
        QMessageBox.question(
            window,
            "确认本机操作",
            "副本含个人资料，未加密。请确认目标目录可信且不自动同步。\n" + note,
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    try:

        def execute():
            if restore:
                return restore_copy(source, folder)
            if complete:
                return backup_workspace(root, engine_path(root), folder)
            return backup_databases(get_data_dir(root=root), engine_path(root), folder)

        result = run_local(window, "正在核验恢复副本", execute)
    except (OSError, ValueError, sqlite3.Error) as exc:
        QMessageBox.warning(
            window, "操作失败", "未通过完整校验，请勿使用未完成的副本。\n" + str(exc)
        )
        return
    QMessageBox.information(
        window, "校验通过", f"副本已通过读取校验。当前工作台仍使用原库。\n{result}"
    )


def _read_documents(window, root, *, attachments):
    import sqlite3
    from PySide6.QtWidgets import QFileDialog
    from app.desktop.workspace_sources import engine_path
    from app.ingestion.document_index import index_documents

    files = None
    if not attachments:
        files, _ = QFileDialog.getOpenFileNames(
            window, "选择要在本机识别的资料", "", "文档和扫描件 (*.pdf *.docx *.jpg *.jpeg *.png)"
        )
        if not files:
            return
    label = "已导入的 Joplin 附件" if attachments else f"选中的 {len(files)} 个文件"
    if (
        QMessageBox.question(
            window, "本机识别", f"识别{label}？原件与提取文字保存在本机库，OCR 结果需核对。"
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    try:
        stats = run_local(
            window, "提取文字并识别扫描件", lambda: index_documents(engine_path(root), files)
        )
    except (OSError, ValueError, sqlite3.Error) as exc:
        QMessageBox.warning(window, "识别失败", str(exc))
        return
    message = QMessageBox(window)
    message.setWindowTitle("本机资料识别")
    message.setText(
        "新识别 {indexed} 份，复用 {reused} 份，新增 {passages} 个段落或页面，其中 OCR {ocr} 个。".format(
            **stats
        )
        + f"失败 {len(stats['errors'])} 份。可在顶部搜索原文。"
    )
    if stats["errors"]:
        message.setDetailedText("\n".join(stats["errors"]))
    message.exec()


def build_menu(window, content):
    menu = QMenu(content)

    def populate():
        menu.clear()
        pid = content.current_page_id
        workspace = content.current_workspace
        view = content.page_stack.currentWidget()
        if not pid or view is None:
            return

        def refresh_after(action):
            action()
            content.refresh_current()

        def add_dialog(title, dialog_type, *args, refresh=False, **kwargs):
            def launch():
                dialog = dialog_type(content.root, *args, parent=window, **kwargs)
                try:
                    dialog.exec()
                finally:
                    dialog.deleteLater()
                if refresh:
                    content.refresh_current()

            menu.addAction(title, launch)

        target = getattr(view, "domain_id", None)

        if pid.endswith(("_errors", "_reflections", "cross_domain_feedback")):
            menu.addAction(
                "记录错题或反思",
                lambda: refresh_after(
                    lambda: _feedback(window, workspace, pid, getattr(view, "domain_id", None))
                ),
            )
        if workspace == "growth":
            menu.addAction("查看优势验证", lambda: window._quick_capture(tab=3))
            menu.addAction("审核导入经历", lambda: window._quick_capture(tab=1))
        if workspace == "projects":
            from app.desktop.project_items_dialog import ProjectItemsDialog, registered_projects

            add_dialog("管理项目事项", ProjectItemsDialog, pid, target, refresh=True)
            filters = menu.addMenu("筛选本页项目")

            def select_project(key):
                view.domain_id = key
                content.actions_button.setText("项目已筛选" if key else "本页操作")
                content.refresh_current()

            for key, label in [(None, "全部项目"), *registered_projects(content.root).items()]:
                action = filters.addAction(f"{label} · {key}" if key else label)
                action.setCheckable(True)
                action.setChecked(key == getattr(view, "domain_id", None))
                action.triggered.connect(lambda checked=False, k=key: select_project(k))
            menu.addAction("注册项目", lambda: refresh_after(window._register_project_dialog))
        if pid in {"knowledge_data.ingestion_workbench", "settings.device_sync"}:
            menu.addAction("导入本机文件与审核", lambda: window._quick_capture(tab=1))
        if pid == "settings.device_sync":
            from app.desktop.device_dialog import DeviceDialog

            add_dialog("设备配对与离线速记", DeviceDialog)
        if pid == "settings.storage_backup":
            menu.addAction(
                "备份资料与配置并演练恢复", lambda: _backup(window, content.root, complete=True)
            )
            menu.addAction("备份数据库并演练恢复", lambda: _backup(window, content.root))
            menu.addAction("恢复到独立目录", lambda: _backup(window, content.root, True))
        tool = _TOOLS.get(pid, _TOOLS.get(workspace))
        if tool:
            menu.addAction(tool[0], lambda: _tool(window, tool[1]))
        if workspace in {"projects", "skills", "autonomous", "rsi"}:
            from app.desktop.review_flow_dialog import ReviewDialog

            add_dialog("项目复盘与授权", ReviewDialog, pid=target, refresh=True)
        if workspace in {"skills", "autonomous", "rsi"}:
            from app.desktop.skill_jobs_dialog import JobsDialog

            add_dialog("本机工作流与调度", JobsDialog, pid=target, refresh=True)
        if workspace == "knowledge_data":
            from app.desktop.content_dialog import ContentDialog

            menu.addAction(
                "识别文档与扫描件",
                lambda: refresh_after(
                    lambda: _read_documents(window, content.root, attachments=False)
                ),
            )
            menu.addAction(
                "识别已导入的附件",
                lambda: refresh_after(
                    lambda: _read_documents(window, content.root, attachments=True)
                ),
            )
            add_dialog("公众号与小红书草稿", ContentDialog)
            from app.desktop.publish_dialog import PublishDialog

            add_dialog("逐版授权与发布回执", PublishDialog)
        if pid in {"settings.system_status", "settings.model_gateway"}:
            menu.addAction("诊断数据与本机模型", lambda: _diagnostics(window, content.root))

        menu.addAction(
            "本页记录与来源",
            lambda: browse(
                window,
                "本页记录与来源",
                page_hits(view),
                list(issues(view.page_data.get("source_status", {}))),
            ),
        )
        menu.addAction("刷新本页", content.refresh_current)

    menu.aboutToShow.connect(populate)
    return menu
