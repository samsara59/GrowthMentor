"""Ordered in-memory catalogs with unique identifiers."""
from typing import Generic, TypeVar

T = TypeVar("T")


class Catalog(Generic[T]):
    def __init__(self):
        self._items: dict[str, T] = {}

    def _register(self, key: str, item: T, kind: str) -> None:
        if key in self._items:
            raise ValueError(f"重复的{kind}：{key}")
        self._items[key] = item

    def all(self) -> list[T]:
        return list(self._items.values())
