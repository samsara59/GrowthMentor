"""Root-level launcher for the existing GrowthMentor desktop application.

The UI implementation remains in app.desktop.desktop_v2. This module is only
the stable public entry point; it does not create a second window or QApplication.
"""
from __future__ import annotations


def main() -> None:
    from app.desktop.main_window import main as legacy_compatible_main

    legacy_compatible_main()


if __name__ == "__main__":
    main()
