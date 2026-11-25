"""Exercise second searches, revised rules, and abstention in fresh Codex worktrees.

The transfer suite exercises module-name labels and the embedder fallback.
"""

import argparse
from pathlib import Path

from memory_harness.live.application.followup_suite import run_followup_suite
from memory_harness.live.domain.followup_suites import DEFAULT_SUITE, SUITES
from memory_harness.live.interface.console import print_progress


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--suite", choices=SUITES, default=DEFAULT_SUITE)
    args = parser.parse_args()
    run_followup_suite(args.output.resolve(), args.suite, progress=print_progress)
