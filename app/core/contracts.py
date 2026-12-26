"""Shared structural contracts used across application capabilities."""
from __future__ import annotations

from typing import Protocol, TypeVar

Hit = TypeVar("Hit")


class SearchBackend(Protocol[Hit]):
    """Search with a bounded number of results in the backend's native format."""

    def search(self, query: str, limit: int = 5) -> list[Hit]: ...


class TextGenerator(Protocol):
    """Minimal text-generation interface consumed by application services."""

    def generate(self, prompt: str) -> str: ...


class ExperienceLike(Protocol):
    """Minimal evidence-bearing experience accepted by assessors."""

    situation: str
    action: str
    outcome: str


__all__ = ["SearchBackend", "TextGenerator", "ExperienceLike"]
