"""Stable project-level launcher for GrowthMentor-Agent."""

from ui.main import main


if __name__ == "__main__":
    from scripts.init_public_workspace import initialize

    initialize()
    main()
