"""Rules of a replay of real repository commits as tasks with visible failing tests.

A task is a non-merge commit that changes source files and unit tests. Its base is the
parent tree with the commit's test files. The agent must make the failing tests pass.
"""

import random
from collections.abc import Mapping
from typing import Any, TypedDict

ARMS = ("frozen", "off")
# Folders of the tests that a task can show. End-to-end tests need a browser.
TEST_FOLDERS = ("tests/unit/", "tests/integration/")
TEST_SUFFIX = ".test.mts"
SOURCE_FOLDER = "src/"
# A task with more failing tests usually adds a new module that the tests define.
MAX_FAIL_TO_PASS = 10
# A commit with more changed files is a rewrite, not a task.
MAX_CHANGED_FILES = 40
# Earlier commits that become memory records. The store ranks them for the task.
HISTORY_COMMITS = 60
HISTORY_FILES = 8
BUDGET: dict[str, Any] = {
    "memory_utf8_bytes": 2048,
    "target_lookups": 1,
    "solver_turns": 1,
    "solver_seconds": 600,
    "solver_uncached_input_tokens": 200_000,
    "reasoning_effort": "medium",
}


class Commit(TypedDict):
    sha: str
    date: str
    subject: str
    body: str
    files: list[str]


class TestRun(TypedDict):
    results: dict[str, str]
    error: str | None


def is_test_file(path: str) -> bool:
    return path.startswith(TEST_FOLDERS) and path.endswith(TEST_SUFFIX)


def task_test_files(commit: Commit) -> list[str]:
    return [f for f in commit["files"] if is_test_file(f)]


def is_candidate(commit: Commit) -> bool:
    """A candidate changes source files and at least one unit test file."""
    return bool(task_test_files(commit)) and any(
        f.startswith(SOURCE_FOLDER) for f in commit["files"]
    )


def screen_row(commit: Commit, before: TestRun, after: TestRun) -> dict[str, Any]:
    """Compare the tests on the parent with the tests on the commit."""
    passed_after = {t for t, s in after["results"].items() if s == "pass"}
    passed_before = {t for t, s in before["results"].items() if s == "pass"}
    fail_after = sorted(t for t, s in after["results"].items() if s == "fail")
    fail_to_pass = sorted(passed_after - passed_before)
    return {
        "commit": commit["sha"],
        "date": commit["date"],
        "subject": commit["subject"],
        "changed_files": len(commit["files"]),
        "test_files": task_test_files(commit),
        "error_before": before["error"],
        "error_after": after["error"],
        "fail_to_pass": fail_to_pass,
        "pass_to_pass": sorted(passed_after & passed_before),
        "fail_after": fail_after,
        "usable": bool(fail_to_pass) and not fail_after and after["error"] is None,
    }


def pilot_tasks(
    rows: list[dict[str, Any]], count: int, seed: int
) -> list[dict[str, Any]]:
    """Return a seeded sample of the usable tasks that change existing behavior."""
    eligible = [
        row
        for row in rows
        if row["usable"]
        and len(row["fail_to_pass"]) <= MAX_FAIL_TO_PASS
        and row["changed_files"] <= MAX_CHANGED_FILES
    ]
    chosen = random.Random(seed).sample(eligible, min(count, len(eligible)))
    return sorted(chosen, key=lambda row: row["date"])


def history_records(earlier: list[Commit]) -> list[dict[str, Any]]:
    """Return memory records of the latest earlier commits, newest first."""
    records = []
    for commit in earlier[:HISTORY_COMMITS]:
        files = commit["files"][:HISTORY_FILES]
        subject = " ".join(commit["subject"].split())
        body = " ".join(commit["body"].split())
        text = f"Commit {commit['sha'][:7]}: {subject}."
        if body:
            text += f" {body}"
        text += f" Changed files: {', '.join(files)}."
        records.append(
            {
                "id": commit["sha"][:12],
                "text": text,
                "title": subject,
                "files": files,
                "proof": f"commit {commit['sha']} on {commit['date']}",
            }
        )
    return records


def task_problem(commit: Commit) -> str:
    """The request of a task: the commit message and the tests to make pass."""
    message = commit["subject"]
    if commit["body"].strip():
        message += "\n\n" + commit["body"].strip()
    tests = "\n".join(f"- {path}" for path in task_test_files(commit))
    return (
        f"{message}\n\nThe checkout already holds the updated tests. Some of them fail. "
        f"Change the production code so that these test files pass:\n{tests}"
    )


def verdict(task: Mapping[str, Any], run: TestRun) -> dict[str, Any]:
    """Verified when each expected test passes. Report the tests that do not."""
    expected = [*task["fail_to_pass"], *task["pass_to_pass"]]
    missing = [t for t in expected if run["results"].get(t) != "pass"]
    if run["error"] is not None:
        status = "verifier-error"
    elif missing:
        status = "failed-tests"
    else:
        status = "verified"
    return {"status": status, "not_passing": missing, "error": run["error"]}
