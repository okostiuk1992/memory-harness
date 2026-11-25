"""Render the memory-system study as one self-contained HTML report.

The report reads the tracked results and any later outputs that exist: the model screens,
paired live comparisons, and external VibeMemBench comparisons. A missing stage appears as
a pending card with the command that produces it. The page needs no network access. Charts
are inline SVG with hover details, and each chart has a table view.
"""

import argparse
from pathlib import Path

from memory_harness.reporting.application.final_report import write_final_report
from memory_harness.reporting.interface.final_report_page import render
from memory_harness.shared.paths import REPOSITORY_ROOT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--results", type=Path, default=REPOSITORY_ROOT / "results")
    parser.add_argument(
        "--models", type=Path, default=REPOSITORY_ROOT / "runs/screen/models"
    )
    parser.add_argument("--runs", type=Path, default=REPOSITORY_ROOT / "runs")
    args = parser.parse_args()
    write_final_report(args.output, args.results, args.models, args.runs, render)
    print(args.output)
