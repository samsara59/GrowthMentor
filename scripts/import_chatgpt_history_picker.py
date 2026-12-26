#!/usr/bin/env python3
"""Windows file-picker wrapper for the local ChatGPT history importer."""
from __future__ import annotations

import sys
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.value_codec import utc_iso_z
from app.ingestion.chat_history_event_converter import convert_chatgpt_file, write_batch
from app.ingestion.form_batch import add_form_file


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        chat_path = filedialog.askopenfilename(
            title="选择 ChatGPT 导出的 conversations.json",
            filetypes=[("ChatGPT conversations", "conversations.json"), ("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not chat_path:
            return 1
        forms_path = ""
        if messagebox.askyesno("GrowthMentor 表单数据", "是否同时导入 GrowthMentor 表单 JSONL？"):
            forms_path = filedialog.askopenfilename(
                title="选择 GrowthMentor 表单 JSONL",
                filetypes=[("JSON Lines", "*.jsonl"), ("All files", "*.*")],
            )
            if not forms_path:
                return 1

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output = ROOT / "reports" / "ingestion" / f"chatgpt_import_v1_2_{stamp}"
        captured_at = utc_iso_z()
        batch = convert_chatgpt_file(chat_path, captured_at=captured_at)
        if forms_path:
            add_form_file(batch, Path(forms_path), object_error="forms JSONL line {line_no} is not an object")
        report = write_batch(batch, output)
        summary = report["summary"]
        messagebox.showinfo(
            "导入完成（候选暂存）",
            f"聊天消息：{summary['message_count']}\n"
            f"表单记录：{summary['form_submission_count']}\n"
            f"事件/业务候选：{summary['proposal_count']}\n"
            f"数据库写入：0\n\n输出目录：\n{output}\n\n"
            "所有候选均待来源审核，不会自动变成已确认经历。",
        )
        return 0
    except Exception as exc:
        messagebox.showerror("导入失败", f"{type(exc).__name__}: {exc}")
        return 2
    finally:
        root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
