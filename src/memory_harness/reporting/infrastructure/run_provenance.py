"""Record when a run happened and which commit of the harness it used."""

import subprocess
from datetime import datetime, timezone

from memory_harness.shared.paths import REPOSITORY_ROOT

# The commit is dirty when the evaluation code differs from it.
EVALUATION_CODE = ("benchmarks", "src")
UNKNOWN_COMMIT = "unknown"


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def head_commit() -> str:
    """Return the short commit of the harness, or "unknown" when Git cannot tell."""
    try:
        return subprocess.check_output(
            ["git", "-C", str(REPOSITORY_ROOT), "rev-parse", "--short", "HEAD"],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return UNKNOWN_COMMIT


def harness_commit() -> str:
    """Return the short commit of the harness, with "+dirty" for changed evaluation code."""
    head = head_commit()
    if head == UNKNOWN_COMMIT:
        return UNKNOWN_COMMIT
    try:
        dirty = subprocess.run(
            [
                "git",
                "-C",
                str(REPOSITORY_ROOT),
                "diff",
                "--quiet",
                "--",
                *EVALUATION_CODE,
            ]
        ).returncode
    except (OSError, subprocess.CalledProcessError):
        return UNKNOWN_COMMIT
    return head + ("+dirty" if dirty else "")
