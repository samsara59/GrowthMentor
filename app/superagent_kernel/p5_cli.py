from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ledger import KernelLedger
from .p5_bridge import P5GovernanceBridge


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Personal Superagent P4.2 — P5 RSI governance bridge"
    )
    parser.add_argument("command", choices=("status", "sync"))
    parser.add_argument(
        "--project-root",
        default=str(Path(__file__).resolve().parents[2]),
        help="GrowthMentor-Agent project root",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Kernel ledger directory; defaults to PROJECT_ROOT/data/kernel_diagnostics",
    )
    parser.add_argument("--limit", type=int, default=2000)
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).resolve()
    data_dir = Path(args.data_dir).resolve() if args.data_dir else project_root / "data" / "kernel_diagnostics"
    ledger = KernelLedger(data_dir / "superagent_kernel.db")
    bridge = P5GovernanceBridge(project_root, ledger)

    if args.command == "status":
        result = bridge.status()
    else:
        result = bridge.sync_events(limit=args.limit)

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("available") else 2


if __name__ == "__main__":
    raise SystemExit(main())
