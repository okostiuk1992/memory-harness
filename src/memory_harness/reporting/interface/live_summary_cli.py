"""Pool the paired live comparisons by preset pair and write one summary for the report.

Each make compare run writes runs/<name>/comparison.json and one folder per round. Runs
that compare the same two presets pool their rounds. benchmarks/stats.py computes the
intervals: it resamples tasks with all their repeats.
"""

import argparse
from pathlib import Path

from memory_harness.reporting.application.live_summary import write_live_summary
from memory_harness.shared.paths import REPOSITORY_ROOT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=REPOSITORY_ROOT / "runs")
    args = parser.parse_args()

    summary = write_live_summary(args.output, args.runs)

    for c in summary["comparisons"]:
        change = c["difference"].get("uncached_input_per_success")
        text = (
            f"{change['relative_change']:+.1%} (95% {change['ci95'][0]:+.1%} to {change['ci95'][1]:+.1%})"
            if change
            else "not paired"
        )
        print(
            f"{c['baseline']} -> {c['candidate']}: {c['trials_per_arm']} trials per arm, "
            f"{c['tasks']} tasks, uncached input per verified success {text}"
        )
