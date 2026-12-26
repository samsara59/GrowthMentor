from __future__ import annotations
import argparse, json, os
from pathlib import Path
from .runtime import SuperagentKernel

def main(argv=None):
    parser = argparse.ArgumentParser(description="Personal Superagent P2 preflight")
    parser.add_argument("--data-dir", default=os.getenv("GROWTHMENTOR_DATA_DIR", "data"))
    args = parser.parse_args(argv)
    kernel = SuperagentKernel(Path(args.data_dir))
    status = kernel.status()
    status["p2_factory_available"] = True
    status["registered_capabilities"] = [
        "mentor.turn", "project.inspect", "system.status"
    ]
    status["note"] = (
        "Preflight only. Production Brain connection requires the existing "
        "SuperagentRuntime plus explicit Mentor/State providers."
    )
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
