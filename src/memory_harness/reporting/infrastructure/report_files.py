"""Find and read the result files and the run folders that the final report shows."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.report_inputs import RunReport
from memory_harness.reporting.domain.report_picks import CODING_ARMS

# Stage A and Phases 9 and 10 have their own summaries, so the early runs leave them out.
SUMMARIZED_RUNS = (
    "vibemembench-stage-a-",
    "vibemembench-phase9-",
    "vibemembench-phase10-",
)


def load_optional(path: Path) -> Any:
    """Return the JSON value of a file, or None when the file does not exist."""
    return json.loads(path.read_text()) if path.exists() else None


def has_model_screens(models: Path) -> bool:
    return (models / "retrieval-screen.json").exists()


def read_run_reports(paths: list[Path]) -> list[RunReport]:
    return [RunReport(path.parent.name, json.loads(path.read_text())) for path in paths]


def paired_live_runs(runs: Path) -> list[RunReport]:
    """Return the paired live comparisons: the comparison files that name two presets."""
    paths = sorted(
        p
        for p in runs.glob("*/comparison.json")
        if "presets" in json.loads(p.read_text())
    )
    return read_run_reports(paths)


def early_vibemembench_runs(runs: Path) -> list[RunReport]:
    paths = sorted(
        p
        for p in runs.glob("vibemembench-*/comparison.json")
        if not p.parent.name.startswith(SUMMARIZED_RUNS)
    )
    return read_run_reports(paths)


def read_coding_tasks(results: Path) -> list[tuple[str, list[dict[str, Any]]]]:
    """Return the task rows of each live coding configuration that has results."""
    configs = []
    for mode, name in CODING_ARMS:
        paths = sorted((results / "coding").glob(f"*/{mode}/tasks.json"))
        if paths:
            configs.append(
                (name, [r for p in paths for r in json.loads(p.read_text())])
            )
    return configs


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def write_page(path: Path, page: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page)
