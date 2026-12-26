from __future__ import annotations

import importlib.util
import platform
import sys
from pathlib import Path


def doctor() -> int:
    root = Path(__file__).resolve().parents[2]
    print("GROWTHMENTOR V2 ARCHITECTURE DOCTOR")
    print(f"VERSION: 2.1.0")
    print(f"PYTHON: {sys.version.split()[0]}")
    print(f"PLATFORM: {platform.platform()}")
    print(f"PROJECT_ROOT: {root}")
    print("MODE: SCAFFOLD_ONLY")
    print("DATABASE_WRITE: DISABLED")
    print("MODEL_CALL: DISABLED")
    print("CLOUD_FALLBACK: DISABLED")
    for package in ("pydantic", "langgraph", "chromadb", "PySide6", "fastapi"):
        print(f"OPTIONAL_{package.upper().replace('-', '_')}: "
              f"{'AVAILABLE' if importlib.util.find_spec(package) else 'NOT_INSTALLED'}")
    print("DOCTOR: PASS")
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1].lower() == "doctor":
        return doctor()
    print("Usage: python -m growthmentor doctor")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
