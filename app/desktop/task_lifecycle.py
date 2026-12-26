"""Centralized, cooperative Qt shutdown barrier for GrowthMentor.

The main window marks the entire QObject tree as closing before stopping timers.
Panel entry points and completion callbacks use this marker to prevent queued
callbacks from launching follow-up work while the window is draining workers.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer


MARKER = "GROWTHMENTOR_TASK_LIFECYCLE_V1_2_2"


def begin_shutdown(root) -> None:
    """Mark the QObject tree as closing and stop every descendant QTimer.

    This function deliberately does not terminate workers. Existing QThreads
    are allowed to finish their bounded work; the main window remains open
    until its existing closeEvent confirms that all workers have stopped.
    """
    try:
        setattr(root, "_gm_shutting_down", True)
    except Exception:
        pass

    stack = list(root.children())
    visited = set()
    while stack:
        obj = stack.pop()
        identity = id(obj)
        if identity in visited:
            continue
        visited.add(identity)

        try:
            setattr(obj, "_gm_shutting_down", True)
        except Exception:
            pass

        try:
            if isinstance(obj, QTimer):
                obj.stop()
        except RuntimeError:
            pass
        except Exception:
            pass

        try:
            stack.extend(obj.children())
        except RuntimeError:
            pass
        except Exception:
            pass

    # Also cover timers whose ownership is unusual but which are registered
    # as descendants by Qt's object tree.
    try:
        for timer in root.findChildren(QTimer):
            try:
                timer.stop()
            except RuntimeError:
                pass
    except RuntimeError:
        pass


def is_shutting_down(obj) -> bool:
    """Return whether this object or its parent chain is in shutdown."""
    current = obj
    while current is not None:
        try:
            if bool(getattr(current, "_gm_shutting_down", False)):
                return True
            current = current.parent()
        except RuntimeError:
            return True
        except Exception:
            return False
    return False
