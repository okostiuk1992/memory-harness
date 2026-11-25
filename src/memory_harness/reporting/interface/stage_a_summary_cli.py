"""Pool the Stage A VibeMemBench runs by case and arm, and write one summary for the report.

Stage A runs in several folders, runs/vibemembench-stage-a-*/comparison.json. Each folder
runs some cases with some arms. A case whose gold patch fails has no arm results there. A
later folder can run the arms on that case. This script joins the folders by case, arm, and
attempt, and rescores each saved verdict with the upstream resolve rule.

By default the summary uses attempt 1 only, the Phase 5 comparison. With --all-attempts it
pools every attempt. The intervals resample cases and keep all attempts of a case together.

By default each attempt is scored at the official solver limits. With --solver-seconds
and --uncached-limit, the summary scores each attempt at other limits. A run with lower
limits than these stops the summary. A run with wider limits is scored again: a turn
longer than the time limit counts as a timeout.

A solver that reaches its time limit reports no token usage. The summary counts its
uncached input as zero, so the cost of an arm with a timeout is a lower bound. The paired
cost change leaves out the cases where either arm timed out in any attempt.
"""

import argparse
from pathlib import Path

from memory_harness.live.domain.vibemembench import BUDGET
from memory_harness.live.interface.vibemembench import positive_limit
from memory_harness.reporting.application.stage_a_summary import (
    write_stage_a_summary,
)
from memory_harness.shared.paths import REPOSITORY_ROOT

DEFAULT_GLOB = "vibemembench-stage-a-*"


def pair_arg(value: str) -> tuple[str, str]:
    baseline, _, candidate = value.partition(":")
    if not baseline or not candidate:
        raise argparse.ArgumentTypeError(f"Use BASELINE:CANDIDATE, not {value!r}.")
    return baseline, candidate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=REPOSITORY_ROOT / "runs")
    parser.add_argument(
        "--glob",
        default=DEFAULT_GLOB,
        help="Run folders to pool. Phase 9 uses vibemembench-phase9-*.",
    )
    parser.add_argument(
        "--all-attempts",
        action="store_true",
        help="Pool every attempt. By default the summary uses attempt 1 only.",
    )
    parser.add_argument("--arms", nargs="+", help="The arms to summarize, in order.")
    parser.add_argument(
        "--pair",
        action="append",
        type=pair_arg,
        metavar="BASELINE:CANDIDATE",
        help="A paired comparison. By default the Stage A pairs.",
    )
    parser.add_argument(
        "--solver-seconds",
        type=positive_limit,
        default=BUDGET["solver_seconds"],
        help="Score each attempt at this solver time limit. Default: the official limit.",
    )
    parser.add_argument(
        "--uncached-limit",
        type=positive_limit,
        default=BUDGET["solver_uncached_input_tokens"],
        help="Score each attempt at this uncached input limit. Default: the official limit.",
    )

    args = parser.parse_args()
    summary = write_stage_a_summary(
        args.output,
        args.runs,
        args.glob,
        args.arms,
        args.all_attempts,
        args.pair,
        args.solver_seconds,
        args.uncached_limit,
    )
    print(
        f"{len(summary['common_cases'])} common cases, arms {', '.join(summary['arms'])}. "
        f"Wrote {args.output}."
    )
