"""Replay the live suites without Codex and compare the first deliveries of each preset.

Each suite runs its own evaluate() with the seeded rules, worktrees, and case order. The
replayed task does what codex.task does before Codex starts: Store.start and the initial
recall. It then returns zero usage. Each independent check counts as passed, as in the
earlier live runs, so the learned first lookup sees the same outcomes. No Codex task runs.

It replays the frozen configuration, the only configuration of MemConstruct. Compare the
deliveries of two MemConstruct versions to find the cases that a change affects.
"""

import argparse
import sys
from pathlib import Path

from memory_harness.retrieval.application.live_deliveries import (
    SUITES,
    replay_live_deliveries,
)


def print_to_stderr(line: str) -> None:
    """Keep the suite progress off stdout, as the earlier replays did."""
    print(line, file=sys.stderr, flush=True)


def print_suite(suite: str, delivered: int, cases: int) -> None:
    print(f"{suite:9} {delivered}/{cases} cases delivered records")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path, help="A new directory for the replays.")
    parser.add_argument("--suites", nargs="+", default=list(SUITES), choices=SUITES)
    args = parser.parse_args()
    replay_live_deliveries(args.output, args.suites, print_to_stderr, print_suite)
