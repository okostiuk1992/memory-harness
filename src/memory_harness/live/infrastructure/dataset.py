"""Read the public VibeMemBench dataset and the pull requests of a case history."""

from pathlib import Path
from typing import Any

from memory_harness.live.infrastructure.http_json import json_request
from memory_harness.shared.files import read_json
from memory_harness.shared.paths import REPOSITORY_ROOT

# The pinned public smoke cases. vibemembench.py and vibemembench_select.py read it.
SMOKE_MANIFEST = REPOSITORY_ROOT / "benchmarks" / "vibemembench-smoke.json"
GITHUB_API = "https://api.github.com/repos"


def require_pyarrow() -> None:
    """Fail at once with ModuleNotFoundError when this Python has no PyArrow."""
    # PyArrow is needed only to unpack the public dataset.
    import pyarrow.parquet  # noqa: F401


def read_specs(parquet: Path, instance_ids: list[str]) -> list[dict[str, Any]]:
    """Return the dataset rows of the named cases."""
    # PyArrow is needed only to unpack the public dataset.
    import pyarrow.parquet

    table = pyarrow.parquet.read_table(
        parquet, filters=[("instance_id", "in", instance_ids)]
    )
    rows: list[dict[str, Any]] = table.to_pylist()
    return rows


def read_rows(parquet: Path) -> list[dict[str, Any]]:
    """Return every row of the dataset."""
    # PyArrow is needed only to read the public dataset.
    import pyarrow.parquet

    rows: list[dict[str, Any]] = pyarrow.parquet.read_table(parquet).to_pylist()
    return rows


def cached_pull_path(cache: Path, repo: str, number: int) -> Path:
    return cache / f"{repo.replace('/', '__')}-{number}.json"


def fetch_pull(repo: str, number: int) -> dict[str, Any]:
    """Fetch a pull request and the names of its changed files from GitHub."""
    url = f"{GITHUB_API}/{repo}/pulls/{number}"
    pr: dict[str, Any] = json_request(url)
    pr["files"] = [item["filename"] for item in json_request(url + "/files")]
    return pr


def read_cached_pull(cache: Path, repo: str, number: int) -> dict[str, Any]:
    pr: dict[str, Any] = read_json(cached_pull_path(cache, repo, number))
    return pr
