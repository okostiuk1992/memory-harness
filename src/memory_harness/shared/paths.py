"""Locate the repository that holds the harness, its results, and its runs."""

from pathlib import Path

# This module is src/memory_harness/shared/paths.py, three folders below the repository.
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
# A folder that only the repository has. A built package has no such folder above it.
ENTRY_SCRIPT_FOLDER = "benchmarks"

if not (REPOSITORY_ROOT / ENTRY_SCRIPT_FOLDER).is_dir():
    raise ImportError(
        f"memory_harness does not run from the repository: {REPOSITORY_ROOT} has no "
        f"{ENTRY_SCRIPT_FOLDER} folder. Install the package in develop mode from the "
        "checkout with `make setup`."
    )


def display_path(path: Path) -> str:
    """Return the path relative to the repository when it is inside, else the path as given."""
    if path.is_relative_to(REPOSITORY_ROOT):
        return str(path.relative_to(REPOSITORY_ROOT))
    return str(path)
