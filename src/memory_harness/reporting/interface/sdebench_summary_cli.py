"""Pool the sde-bench runs by task and arm, and write one summary for the report.

The runner writes one result file for each run: <runs>/<run name>/coding/<split>.json.
Each run holds one arm and one attempt, and its name gives the attempt, such as
t2-a1-vanilla. A run name that ends with -retry repeats attempts that failed before
grading, and the summary lists each replaced failure. This script joins the runs by task, arm, and attempt.

The summary describes each arm and each pair of arms for all tasks, for the Git-history
tasks, and for the conversation tasks. The intervals resample tasks and keep all attempts
of a task together. Corrections per task is the main metric.

A run that failed before grading has no correction count. The summary lists it as an
error and marks itself partial. Each comparison leaves out the tasks of such a run.
"""

import argparse
from pathlib import Path

from memory_harness.reporting.application.sdebench_summary import (
    write_sdebench_summary,
)
from memory_harness.reporting.domain.sdebench_pooling import ALL_TASKS
from memory_harness.reporting.interface.stage_a_summary_cli import pair_arg
from memory_harness.shared.paths import REPOSITORY_ROOT

DEFAULT_RUNS = REPOSITORY_ROOT / "runs" / "sdebench" / "t2" / "sdebench"
DEFAULT_GLOB = "t2-a*"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--glob", default=DEFAULT_GLOB, help="Run folders to pool.")
    parser.add_argument("--arms", nargs="+", help="The arms to summarize, in order.")
    parser.add_argument(
        "--pair",
        action="append",
        type=pair_arg,
        metavar="BASELINE:CANDIDATE",
        help="A paired comparison. By default vanilla against each memory arm.",
    )

    args = parser.parse_args()
    summary = write_sdebench_summary(
        args.output, args.runs, args.glob, args.arms, args.pair
    )
    partial = " The summary is partial." if summary["partial"] else ""
    print(
        f"{len(summary['common_tasks'])} common tasks, arms {', '.join(summary['arms'])}, "
        f"{len(summary['errors'])} errors.{partial} Wrote {args.output}."
    )
    for retry in summary["retried"]:
        print(
            f"Retried {retry['arm']} attempt {retry['attempt']} on {retry['task']}: "
            f"{retry['retry_source']} replaces {retry['failed_source']}."
        )
    for arm, values in summary["summary"][ALL_TASKS].items():
        if "corrections_per_task" in values:
            print(
                f"{arm}: {values['solved']} of {values['attempts']} solved, "
                f"{values['corrections_per_task']} corrections per task."
            )
