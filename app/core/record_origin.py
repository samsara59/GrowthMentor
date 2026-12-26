"""Shared exclusions for synthetic records in personal learning paths."""

import re

_EXAMPLE = re.compile(
    r"(?:^|[^a-z0-9])(?:acceptance|demo|fixture|mock|sample|test|lesson\d+)(?:$|[^a-z0-9]|\d)",
    re.IGNORECASE,
)


def example_source(*markers) -> bool:
    """Match structured provenance and session IDs, never the user's narrative."""
    return any(_EXAMPLE.search(str(value)) for value in markers if value)
