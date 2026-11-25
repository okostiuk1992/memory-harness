"""Compare coding agents on new tasks that share a store of competing rules."""

import argparse
from pathlib import Path

from memory_harness.live.application.heldout_suite import run_heldout_suite
from memory_harness.live.domain.heldout_suites import DEFAULT_SUITE, SUITES
from memory_harness.live.interface.console import print_progress


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--suite", choices=SUITES, default=DEFAULT_SUITE)
    a = parser.parse_args()
    run_heldout_suite(a.output.resolve(), a.suite, progress=print_progress)
