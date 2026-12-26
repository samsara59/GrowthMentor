from __future__ import annotations
import argparse, json, os
from pathlib import Path
from .runtime import SuperagentKernel

def main(argv=None):
    parser = argparse.ArgumentParser(description="Personal Superagent kernel diagnostics")
    parser.add_argument("--data-dir", default=os.getenv("GROWTHMENTOR_DATA_DIR", "data"))
    parser.add_argument("command", choices=["check", "status"], nargs="?", default="check")
    args = parser.parse_args(argv)
    kernel = SuperagentKernel(Path(args.data_dir))
    result = {"ok": True, **kernel.status()}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
