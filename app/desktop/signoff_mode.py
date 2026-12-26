"""Backward-compatible desktop sign-off interface."""

from app.signoff_mode import (
    p8_signoff_mode,
    require_write_allowed,
    guard_write_methods,
)

__all__ = [
    "p8_signoff_mode",
    "require_write_allowed",
    "guard_write_methods",
]
