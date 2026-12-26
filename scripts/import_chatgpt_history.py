#!/usr/bin/env python3
"""Local-only ChatGPT history + GrowthMentor form import into V1.1 staging."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ingestion.chat_history_event_converter import convert_chatgpt_file, write_batch
from app.ingestion.form_batch import add_form_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert ChatGPT chats/forms into GrowthMentor V1.1 event proposals")
    parser.add_argument("--chatgpt-export", type=Path, help="ChatGPT export conversations.json")
    parser.add_argument("--forms-jsonl", type=Path, help="Optional GrowthMentor form submissions JSONL")
    parser.add_argument("--output", type=Path, required=True, help="Local staging output directory")
    parser.add_argument("--captured-at", help="UTC ISO8601 import time for deterministic replay")
    args = parser.parse_args()
    if not args.chatgpt_export and not args.forms_jsonl:
        parser.error("at least one of --chatgpt-export or --forms-jsonl is required")

    if args.chatgpt_export:
        batch = convert_chatgpt_file(args.chatgpt_export, captured_at=args.captured_at)
    else:
        from app.ingestion.chat_history_event_converter import ImportBatch, utc_now
        batch = ImportBatch(batch_id="forms_only", captured_at=args.captured_at or utc_now())

    if args.forms_jsonl:
        add_form_file(batch, args.forms_jsonl, object_error="forms JSONL line {line_no} must be an object")

    report = write_batch(batch, args.output)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"OUTPUT: {Path(args.output).resolve()}")
    print("DATABASE_WRITES: 0")
    print("MEMORY_ELIGIBLE: 0 (all proposals require human provenance review)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
