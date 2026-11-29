"""Prepare and run a replay of real repository commits, with memory on and off."""

import shutil
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Any

from memory_harness.live.domain.repo_replay import (
    BUDGET,
    Commit,
    commit_message,
    hidden_problem,
    history_records,
    is_candidate,
    issue_leaks,
    issue_prompt,
    outside_reads,
    pilot_tasks,
    screen_row,
    task_problem,
    task_test_files,
    verdict,
)
from memory_harness.live.domain.vibemembench import (
    attempt_folder,
    attempt_label,
    collect_context,
    schedule,
)
from memory_harness.live.infrastructure.codex_tasks import MODEL
from memory_harness.live.infrastructure.frozen_config import (
    frozen_policy,
    read_frozen_config,
)
from memory_harness.live.infrastructure.issue_writer import write_issue
from memory_harness.live.infrastructure.learned_recall import learned_recall
from memory_harness.live.infrastructure.node_tests import run_node_tests
from memory_harness.live.infrastructure.repo_checkout import (
    build_base,
    commit_diff,
    export_tree,
    git,
    install_dependencies,
    lockfile_sha256,
    non_merge_commits,
    overlay,
)
from memory_harness.live.infrastructure.solver import solve
from memory_harness.shared.files import file_sha256, read_json, replace_json

CATALOG = ".memory/domains.json"
# The catalog setting of the store. The memory arm reads the reviewed catalog from
# outside the workspace, so the arm without memory does not see it.
CATALOG_SETTING = "MEMORY_CATALOG"
# Tasks written before the test visibility field have visible tests.
DEFAULT_TESTS = "visible"
# The commit's test files of each task, which the grader adds with hidden tests.
HIDDEN_FOLDER = "hidden"
ISSUES = "issues.json"
TESTS_ROOT = "tests/"


def screen_commit(repo: Path, commit: Commit, cache: Path) -> dict[str, Any]:
    """Run the commit's tests on the parent with the new tests, then on the commit."""
    tests = task_test_files(commit)
    modules = install_dependencies(repo, f"{commit['sha']}^", cache)
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder) / "tree"
        export_tree(repo, f"{commit['sha']}^", tree)
        (tree / "node_modules").symlink_to(modules)
        overlay(
            repo,
            commit["sha"],
            [f for f in commit["files"] if f.startswith("tests/")],
            tree,
        )
        before = run_node_tests(tree, tests)
        overlay(repo, commit["sha"], commit["files"], tree)
        after = run_node_tests(tree, tests)
    return screen_row(commit, before, after)


def check_gold(
    repo: Path, commit: Commit, base: Path, task: dict[str, Any], hidden: Path | None
) -> None:
    """Grade the commit's own source change on a copy of the base. It must pass.

    The copy gets no file under tests/. A task test that needs another changed test
    file, such as a fixture, then fails here, because the grader adds only test files.
    """
    source = [f for f in commit["files"] if not f.startswith(TESTS_ROOT)]
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder) / "tree"
        shutil.copytree(base, tree, symlinks=True)
        overlay(repo, commit["sha"], source, tree)
        result = grade(tree, task, hidden)
    if result["status"] != "verified":
        raise ValueError(
            f"The commit {commit['sha'][:12]} fails its own task: {result}"
        )


def prepare_repo_replay(
    repo: Path,
    output: Path,
    cache: Path,
    count: int,
    seed: int,
    tests: str,
    progress: Callable[[str], None],
) -> int:
    """Screen the commits, sample the pilot tasks, and write their bases and histories.

    With hidden tests, the base holds the parent's test files. The commit's test files
    and their diff go to the hidden folder, which the agent does not get.
    """
    output.mkdir(parents=True)
    commits = non_merge_commits(repo)
    head = git(repo, "rev-parse", "HEAD").strip()
    catalog = output / "catalog.json"
    shutil.copyfile(repo / CATALOG, catalog)

    rows = []
    for commit in commits:
        if not is_candidate(commit):
            continue
        row = screen_commit(repo, commit, cache)
        rows.append(row)
        progress(
            f"{commit['sha'][:7]} fail-to-pass {len(row['fail_to_pass'])} usable {row['usable']}"
        )
    replace_json(output / "screen.json", {"repo_head": head, "rows": rows})

    index = {commit["sha"]: position for position, commit in enumerate(commits)}
    tasks = []
    for row in pilot_tasks(rows, count, seed):
        commit = commits[index[row["commit"]]]
        case = commit["sha"][:12]
        base = output / "bases" / case
        test_files = task_test_files(commit)
        modules = install_dependencies(repo, f"{commit['sha']}^", cache)
        hidden = None
        if tests == "hidden":
            hidden = output / HIDDEN_FOLDER / case
            overlay(repo, commit["sha"], test_files, hidden)
            (output / HIDDEN_FOLDER / f"{case}.diff").write_text(
                commit_diff(repo, commit["sha"], test_files)
            )
        build_base(repo, commit["sha"], [] if hidden else test_files, modules, base)
        task = {
            **row,
            "case": case,
            "message": commit_message(commit),
            "lockfile_sha256": lockfile_sha256(repo, f"{commit['sha']}^"),
            "history": history_records(commits[index[commit["sha"]] + 1 :]),
        }
        if hidden is None:
            task["problem"] = task_problem(commit)
        check_gold(repo, commit, base, task, hidden)
        progress(f"{case} gold verified")
        tasks.append(task)

    replace_json(
        output / "tasks.json",
        {
            "repo": str(repo),
            "repo_head": head,
            "catalog_sha256": file_sha256(catalog),
            "tests": tests,
            "seed": seed,
            "count": count,
            "screened": len(rows),
            "usable": sum(row["usable"] for row in rows),
            "tasks": tasks,
        },
    )
    return len(tasks)


def add_hidden_tests(workspace: Path, hidden: Path, tests: list[str]) -> None:
    """Replace the workspace's test files with the commit's. A file the commit lacks goes."""
    for path in tests:
        target = workspace / path
        source = hidden / path
        if not source.is_file():
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def grade(workspace: Path, task: dict[str, Any], hidden: Path | None) -> dict[str, Any]:
    """Put the task's test files in place, then run them.

    Visible tests come back from the base commit. Hidden tests come from the hidden
    folder. The result also says whether the agent edited the test files of the base.
    """
    tests = task["test_files"]
    edited = bool(git(workspace, "diff", "--name-only", "HEAD", "--", *tests).strip())
    if hidden is None:
        git(workspace, "checkout", "HEAD", "--", *tests)
    else:
        add_hidden_tests(workspace, hidden, tests)
    return {**verdict(task, run_node_tests(workspace, tests)), "tests_edited": edited}


def task_issue_leaks(prepared: Path, task: dict[str, Any], text: str) -> list[str]:
    diff = (prepared / HIDDEN_FOLDER / f"{task['case']}.diff").read_text()
    return issue_leaks(text, diff, task["test_files"], task["fail_to_pass"])


def write_repo_issues(
    prepared: Path, jobs: int, progress: Callable[[str], None]
) -> list[str]:
    """Write an issue for each hidden-test task that has none. Return the leaky cases.

    The file is written after each issue, so a stopped step keeps its issues and a new
    step writes only the missing ones.
    """
    plan = read_json(prepared / "tasks.json")
    if plan.get("tests", DEFAULT_TESTS) != "hidden":
        raise ValueError(f"{prepared} has visible tests. Issues need hidden tests.")
    path = prepared / ISSUES
    issues: dict[str, Any] = read_json(path) if path.exists() else {}
    traces = prepared / "issue-traces"
    traces.mkdir(exist_ok=True)
    lock = Lock()

    def write_one(task: dict[str, Any]) -> None:
        case = task["case"]
        diff = (prepared / HIDDEN_FOLDER / f"{case}.diff").read_text()
        prompt = issue_prompt(task["message"], diff, task["fail_to_pass"])
        # The step after a stop or a failure writes only the missing issues.
        try:
            issue = write_issue(
                prepared / "bases" / case, prompt, traces / f"{case}.jsonl"
            )
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            progress(f"{case} issue failed: {type(exc).__name__}: {exc}")
            return
        if not issue["text"].strip():
            progress(f"{case} issue failed: the answer is empty")
            return
        issue["leaks"] = task_issue_leaks(prepared, task, issue["text"])
        with lock:
            issues[case] = issue
            replace_json(path, issues)
        progress(f"{case} issue written, leaks {len(issue['leaks'])}")

    missing = [task for task in plan["tasks"] if task["case"] not in issues]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(write_one, missing))
    absent = [t["case"] for t in plan["tasks"] if t["case"] not in issues]
    if absent:
        raise RuntimeError(f"No issue for {', '.join(absent)}. Run the step again.")
    return [case for case, issue in issues.items() if issue["leaks"]]


def runnable_tasks(
    prepared: Path, plan: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return the tasks with the problem that the agent gets, and the excluded cases."""
    if plan.get("tests", DEFAULT_TESTS) == "visible":
        return plan["tasks"], []
    issues = read_json(prepared / ISSUES)
    absent = [t["case"] for t in plan["tasks"] if t["case"] not in issues]
    if absent:
        raise ValueError(f"No issue for {', '.join(absent)}. Write the issues first.")
    tasks, excluded = [], []
    for task in plan["tasks"]:
        text = issues[task["case"]].get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"The issue of {task['case']} has no text.")
        # The run checks the leaks again, so a changed rule applies to old issues.
        if task_issue_leaks(prepared, task, text):
            excluded.append(task["case"])
            continue
        tasks.append({**task, "problem": hidden_problem(text)})
    return tasks, excluded


def run_repo_replay(
    prepared: Path,
    output: Path,
    arms: tuple[str, ...],
    ranges: dict[str, tuple[int, int]],
    jobs: int,
    progress: Callable[[str], None],
) -> None:
    """Run each task with each arm, and write the report after each attempt."""
    plan = read_json(prepared / "tasks.json")
    tasks, excluded = runnable_tasks(prepared, plan)
    tests = plan.get("tests", DEFAULT_TESTS)
    hidden_root = prepared.resolve() / HIDDEN_FOLDER if tests == "hidden" else None
    # The source repository and the prepared folder hold the commit's tests and fix.
    repo = Path(plan["repo"])
    markers = [
        str(repo),
        f"../{repo.name}",
        str(prepared.resolve()),
        f"../{prepared.name}",
    ]
    policy = {
        **frozen_policy(),
        CATALOG_SETTING: str((prepared / "catalog.json").resolve()),
    }
    output.mkdir(parents=True)
    lock = Lock()
    report: dict[str, Any] = {
        "suite": "repo-replay",
        "prepared": str(prepared),
        "repo_head": plan["repo_head"],
        "catalog_sha256": plan["catalog_sha256"],
        "tests": tests,
        "issues_sha256": file_sha256(prepared / ISSUES) if hidden_root else None,
        "excluded_leaky_issues": excluded,
        "outside_read_markers": markers,
        "arms": list(arms),
        "attempts": {arm: list(ranges.get(arm, (1, 1))) for arm in arms},
        "frozen": read_frozen_config(),
        "policy": policy,
        "budget": BUDGET,
        "model": MODEL,
        "parallel_cases": jobs,
        "results": [],
    }

    def write_report() -> None:
        with lock:
            replace_json(output / "comparison.json", report)

    def run_attempt(task: dict[str, Any], arm: str, attempt: int) -> None:
        cell = output / task["case"] / attempt_folder(arm, attempt)
        cell.mkdir(parents=True)
        base = prepared / "bases" / task["case"]
        row: dict[str, Any] = {"case": task["case"], "arm": arm, "attempt": attempt}
        try:
            row["status"] = "memory-error"
            if arm == "frozen":
                memory = learned_recall(
                    base, cell / "store", task["history"], task["problem"], policy
                )
            else:
                memory = {"records": [], "prepare_seconds": 0, "recall_seconds": 0}
            context = collect_context(memory["records"], BUDGET["memory_utf8_bytes"])
            row.update(
                memory=memory, memory_utf8_bytes=len(context.encode()), target_lookups=1
            )
            (cell / "context.txt").write_text(context)

            row["status"] = "solver-error"
            row.update(solve(base, cell, task["problem"], context, BUDGET))
            row["outside_reads"] = outside_reads(
                (cell / "codex.jsonl").read_text(), markers
            )
            row["status"] = "verifier-error"
            hidden = hidden_root / task["case"] if hidden_root else None
            row["verdict"] = grade(cell / "source", task, hidden)
            row["status"] = row["verdict"]["status"]
            if row["budget_exceeded"]:
                row["status"] = "budget-exceeded"
            if row["outside_reads"]:
                # A solver that read the tests or the fix has no valid result.
                row["status"] = "contaminated"
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            # The failed step stays in the status. The run reports it and goes on.
            row["error"] = f"{type(exc).__name__}: {exc}"
        with lock:
            report["results"].append(row)
        write_report()
        progress(f"{task['case']} {attempt_label(arm, attempt)}: {row['status']}")

    def run_task(task: dict[str, Any]) -> None:
        for attempt, arm in schedule(arms, ranges):
            run_attempt(task, arm, attempt)

    write_report()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for job in [pool.submit(run_task, task) for task in tasks]:
            job.result()

    order = {task["case"]: n for n, task in enumerate(tasks)}
    report["results"].sort(key=lambda r: (order[r["case"]], r["arm"], r["attempt"]))
    write_report()
