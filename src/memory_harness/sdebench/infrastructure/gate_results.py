"""Read the result of the first gate test, and name the MemConstruct commit of a run."""

import subprocess
from pathlib import Path
from typing import Any

import mem_construct

from memory_harness.sdebench.domain.note_doses import FIRST_TEST_KEYS
from memory_harness.shared.files import read_json_object

UNKNOWN_COMMIT = "unknown"


def read_first_gate_test(path: Path) -> list[dict[str, Any]]:
    """Return the task rows of a first gate test, such as results/gate-replay-2026-11-27.json."""
    tasks = read_json_object(path).get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError(f"{path} holds no task rows.")
    for task in tasks:
        plain_bytes = (
            task.get("bytes", {}).get("plain") if isinstance(task, dict) else None
        )
        if (
            not isinstance(task, dict)
            or not isinstance(task.get("task"), str)
            or not isinstance(plain_bytes, int)
            or not all(isinstance(task.get(key), bool) for key in FIRST_TEST_KEYS)
        ):
            raise ValueError(
                f"{path} has a task row without the fields of the first gate test."
            )
    return tasks


def mem_construct_commit() -> str:
    """Return the short commit of the imported MemConstruct, or "unknown" outside Git.

    A `git archive` extract has no Git folder. Then give the commit on the command line.
    """
    package = Path(mem_construct.__file__)
    git = ["git", "-C", str(package.parent)]
    try:
        # An extract inside another repository is not a file of that repository.
        tracked = subprocess.run(
            [*git, "ls-files", "--error-unmatch", package.name], capture_output=True
        )
        if tracked.returncode != 0:
            return UNKNOWN_COMMIT
        done = subprocess.run(
            [*git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True
        )
    except OSError:
        return UNKNOWN_COMMIT
    return done.stdout.strip() if done.returncode == 0 else UNKNOWN_COMMIT
