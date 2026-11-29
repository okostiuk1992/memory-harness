"""Replay real commits of a local repository as tasks, with memory on and off."""

import argparse
from pathlib import Path

from memory_harness.live.application.repo_replay import (
    prepare_repo_replay,
    run_repo_replay,
    write_repo_issues,
)
from memory_harness.live.domain.repo_replay import ARMS, TEST_VISIBILITY
from memory_harness.live.interface.console import print_progress
from memory_harness.live.interface.vibemembench import attempt_range, positive_limit

DEFAULT_COUNT = 30
DEFAULT_SEED = 2026


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser(
        "prepare", help="Screen the commits and write the tasks."
    )
    prepare.add_argument("repo", type=lambda value: Path(value).expanduser().resolve())
    prepare.add_argument("output", type=lambda value: Path(value).resolve())
    prepare.add_argument(
        "--cache",
        type=lambda value: Path(value).resolve(),
        required=True,
        help="The folder of node_modules, one for each lockfile.",
    )
    prepare.add_argument("--count", type=positive_limit, default=DEFAULT_COUNT)
    prepare.add_argument("--seed", type=int, default=DEFAULT_SEED)
    prepare.add_argument(
        "--tests",
        choices=TEST_VISIBILITY,
        default="visible",
        help="Show the commit's tests to the agent, or hide them until grading.",
    )

    issues = commands.add_parser(
        "issues", help="Write the issue of each task that has hidden tests."
    )
    issues.add_argument("prepared", type=lambda value: Path(value).resolve())
    issues.add_argument("--jobs", type=positive_limit, default=1)

    run = commands.add_parser("run", help="Run the prepared tasks with each arm.")
    run.add_argument("prepared", type=lambda value: Path(value).resolve())
    run.add_argument("output", type=lambda value: Path(value).resolve())
    run.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    run.add_argument("--jobs", type=positive_limit, default=1)
    run.add_argument(
        "--attempts",
        nargs="+",
        type=attempt_range,
        default=[],
        metavar="ARM=FIRST-LAST",
        help="The attempt numbers of an arm. Each arm runs attempt 1 by default.",
    )

    args = parser.parse_args()
    if args.command == "prepare":
        written = prepare_repo_replay(
            args.repo,
            args.output,
            args.cache,
            args.count,
            args.seed,
            args.tests,
            print_progress,
        )
        print(f"{written} tasks written to {args.output / 'tasks.json'}")
    elif args.command == "issues":
        leaky = write_repo_issues(args.prepared, args.jobs, print_progress)
        print(f"Leaky issues, excluded from the run: {', '.join(leaky) or 'none'}")
    else:
        ranges = {arm: (low, high) for arm, low, high in args.attempts}
        run_repo_replay(
            args.prepared,
            args.output,
            tuple(args.arms),
            ranges,
            args.jobs,
            print_progress,
        )
