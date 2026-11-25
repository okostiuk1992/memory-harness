"""Locate the repository that holds the harness, its results, and its runs."""

from pathlib import Path

# This module is src/memory_harness/shared/paths.py, three folders below the repository.
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def display_path(path: Path) -> str:
    """Return the path relative to the repository when it is inside, else the path as given."""
    if path.is_relative_to(REPOSITORY_ROOT):
        return str(path.relative_to(REPOSITORY_ROOT))
    return str(path)
