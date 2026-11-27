"""Read the task rows of an sde-bench coding result file of the runner."""

from pathlib import Path
from typing import Any, TypedDict

from memory_harness.shared.files import read_json_object


class TaskTrajectory(TypedDict):
    task: str
    corrections: int
    trajectory: list[Any]


def read_trajectories(path: Path) -> list[TaskTrajectory]:
    """Return the task, the correction count, and the trajectory of each graded row."""
    data = read_json_object(path)
    if data.get("dataset") != "sdebench" or data.get("mode") != "coding":
        raise ValueError(f"{path} is not an sde-bench coding result.")
    rows = data.get("results")
    if not isinstance(rows, list):
        raise ValueError(f"{path} has no results.")

    found: list[TaskTrajectory] = []
    for row in rows:
        task = row.get("query_id") if isinstance(row, dict) else None
        meta = row.get("meta") if isinstance(row, dict) else None
        if not isinstance(task, str) or not isinstance(meta, dict):
            raise ValueError(f"{path} has a row without a query_id or meta.")
        corrections = meta.get("interventions")
        if not isinstance(corrections, int) or isinstance(corrections, bool):
            # The run failed before grading, so it gives no note.
            continue
        trajectory = row.get("trajectory")
        if not isinstance(trajectory, list):
            raise ValueError(f"{path} has no trajectory for {task}.")
        found.append(
            {"task": task, "corrections": corrections, "trajectory": trajectory}
        )
    return found
