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
    history_records,
    is_candidate,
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
from memory_harness.live.infrastructure.learned_recall import learned_recall
from memory_harness.live.infrastructure.node_tests import run_node_tests
from memory_harness.live.infrastructure.repo_checkout import (
    build_base,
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


def prepare_repo_replay(
    repo: Path,
    output: Path,
    cache: Path,
    count: int,
    seed: int,
    progress: Callable[[str], None],
) -> int:
    """Screen the commits, sample the pilot tasks, and write their bases and histories."""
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
        base = output / "bases" / commit["sha"][:12]
        modules = install_dependencies(repo, f"{commit['sha']}^", cache)
        build_base(repo, commit["sha"], task_test_files(commit), modules, base)
        tasks.append(
            {
                **row,
                "case": commit["sha"][:12],
                "problem": task_problem(commit),
                "lockfile_sha256": lockfile_sha256(repo, f"{commit['sha']}^"),
                "history": history_records(commits[index[commit["sha"]] + 1 :]),
            }
        )

    replace_json(
        output / "tasks.json",
        {
            "repo": str(repo),
            "repo_head": head,
            "catalog_sha256": file_sha256(catalog),
            "seed": seed,
            "count": count,
            "screened": len(rows),
            "usable": sum(row["usable"] for row in rows),
            "tasks": tasks,
        },
    )
    return len(tasks)


def grade(workspace: Path, task: dict[str, Any]) -> dict[str, Any]:
    """Restore the task's test files, then run them. Report whether the agent edited them."""
    tests = task["test_files"]
    edited = bool(git(workspace, "diff", "--name-only", "HEAD", "--", *tests).strip())
    git(workspace, "checkout", "HEAD", "--", *tests)
    return {**verdict(task, run_node_tests(workspace, tests)), "tests_edited": edited}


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
            row["status"] = "verifier-error"
            row["verdict"] = grade(cell / "source", task)
            row["status"] = row["verdict"]["status"]
            if row["budget_exceeded"]:
                row["status"] = "budget-exceeded"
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
        for job in [pool.submit(run_task, task) for task in plan["tasks"]]:
            job.result()

    order = {task["case"]: n for n, task in enumerate(plan["tasks"])}
    report["results"].sort(key=lambda r: (order[r["case"]], r["arm"], r["attempt"]))
    write_report()
