"""Registry interactions shared by the desktop and legacy workbench windows."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app.superagent.registry import snapshot


class RegistrySnapshotJob(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def run(self):
        try:
            self.done.emit(snapshot())
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def register_project_dialog(parent, register_project, *, multiline=False) -> None:
    project_id, ok = QInputDialog.getText(
        parent, "新增实践项目", "项目 ID（小写英文、数字、下划线或连字符）："
    )
    if not ok:
        return
    name, ok = QInputDialog.getText(parent, "新增实践项目", "项目名称：")
    if not ok:
        return
    project_type, ok = QInputDialog.getText(
        parent, "新增实践项目", "项目类型（research / engineering / learning / general 等）：",
        text="general",
    )
    if not ok:
        return
    folder = QFileDialog.getExistingDirectory(parent, "选择项目目录")
    if not folder:
        return
    try:
        result = register_project({
            "id": project_id.strip(),
            "name": name.strip(),
            "role": "practice",
            "path": folder,
            "project_type": project_type.strip() or "general",
            "description": "",
        })
        separator = "\n" if multiline else ""
        QMessageBox.information(
            parent, "项目已登记",
            f"{result['name']} 已加入项目注册表。{separator}只登记项目身份与路径；"
            "不会执行或修改外部项目代码。",
        )
        parent.refresh()
    except Exception as exc:
        QMessageBox.warning(parent, "登记失败", f"{type(exc).__name__}: {exc}")
