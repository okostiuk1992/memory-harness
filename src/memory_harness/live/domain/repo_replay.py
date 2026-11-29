"""Rules of a replay of real repository commits as tasks with failing tests.

A task is a non-merge commit that changes source files and unit tests. With visible
tests, its base is the parent tree with the commit's test files. With hidden tests, its
base is the parent tree, and a written issue describes the change. The grader adds the
commit's tests after the agent finishes.
"""

import json
import random
import re
from collections.abc import Mapping
from typing import Any, TypedDict

ARMS = ("frozen", "off")
TEST_VISIBILITY = ("visible", "hidden")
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


# A copied test line of this length or more in an issue leaks the hidden tests.
COPIED_LINE_CHARS = 30
ISSUE_RULES = """You write the issue for a coding task in this checkout. The checkout holds the code
before the change. Hidden tests will check the change. Their diff and the names of the
tests that must start to pass follow. The commit message can also describe other work.
Describe only what the tests check.

Write an issue that lets a developer make the change without the tests:
- Describe each behavior that the failing tests expect, as observable behavior.
- Name each module, exported function, type, or field that the tests use and the
  checkout does not have. Give its signature.
- Do not show test code, test names, or test file paths. Do not mention tests.
- Do not show code of the fix, and do not say how to implement it.
Answer with the issue text only, in Markdown, without code blocks."""
HIDDEN_TESTS_NOTE = (
    "Hidden tests check this change after you finish. Change the production code. "
    "Do not edit the files in tests/."
)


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
    message = commit_message(commit)
    tests = "\n".join(f"- {path}" for path in task_test_files(commit))
    return (
        f"{message}\n\nThe checkout already holds the updated tests. Some of them fail. "
        f"Change the production code so that these test files pass:\n{tests}"
    )


def commit_message(commit: Commit) -> str:
    message = commit["subject"]
    if commit["body"].strip():
        message += "\n\n" + commit["body"].strip()
    return message


def issue_prompt(message: str, test_diff: str, fail_to_pass: list[str]) -> str:
    """The request to the issue writer. It shows the tests, not the source change."""
    names = "\n".join(f"- {name}" for name in fail_to_pass)
    return (
        f"{ISSUE_RULES}\n\nCommit message:\n{message}\n\n"
        f"Tests that must start to pass:\n{names}\n\nTest diff:\n{test_diff}"
    )


def plain_text(text: str) -> str:
    """Remove backticks and join whitespace, so a reflowed copy still matches."""
    return " ".join(text.replace("`", "").split())


def issue_leaks(
    issue: str, test_diff: str, test_files: list[str], test_names: list[str]
) -> list[str]:
    """Return the reasons why an issue shows the hidden tests. Empty when it does not."""
    leaks = []
    if "```" in issue:
        leaks.append("code block")
    for path in test_files:
        if path.rsplit("/", 1)[-1] in issue:
            leaks.append(f"test file {path}")
    plain = plain_text(issue)
    for name in test_names:
        title = plain_text(name.split("::", 1)[-1])
        if len(title) >= COPIED_LINE_CHARS and title in plain:
            leaks.append(f"test name {title[:60]}")
    for line in test_diff.splitlines():
        added = plain_text(line[1:])
        if line.startswith("+") and len(added) >= COPIED_LINE_CHARS and added in plain:
            leaks.append(f"copied test line {added[:60]}")
    return leaks


def trace_actions(trace: str) -> list[str]:
    """Return the shell commands and the changed file paths of a Codex trace."""
    actions = []
    for line in trace.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") if isinstance(event, dict) else None
        if not isinstance(item, dict):
            continue
        if item.get("type") == "command_execution" and isinstance(
            item.get("command"), str
        ):
            actions.append(item["command"])
        for change in item.get("changes") or []:
            if isinstance(change, dict) and isinstance(change.get("path"), str):
                actions.append(change["path"])
    return actions


def outside_reads(trace: str, markers: list[str]) -> list[str]:
    """Return the markers of the source repository or prepared tasks that the agent used.

    Only the agent's commands and changed paths count. Command output does not count,
    because a process list can show the path of a process that runs from that folder.
    A marker counts only as a whole path name, so a longer sibling name does not match.
    """
    actions = trace_actions(trace)
    return [
        m
        for m in markers
        if any(re.search(re.escape(m) + r"(?![\w.-])", a) for a in actions)
    ]


def hidden_problem(issue: str) -> str:
    return f"{issue.strip()}\n\n{HIDDEN_TESTS_NOTE}"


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
