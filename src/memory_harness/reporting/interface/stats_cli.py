"""Compare repeated benchmark runs with bootstrap confidence intervals.

Codex usage varies between fresh sessions with identical inputs. A single run per
condition cannot separate a real change from this variation. This script groups
per-trial rows from several reports and resamples them.
"""

import argparse
import json
from pathlib import Path

from memory_harness.reporting.application.trial_comparison import (
    DEFAULT_SAMPLES,
    DEFAULT_SEED,
    write_trial_comparison,
)


def parse_group(text: str) -> tuple[str, list[Path]]:
    name, sep, paths = text.partition("=")
    if not sep or not name or not paths:
        raise argparse.ArgumentTypeError("Use NAME=REPORT[,REPORT...].")
    return name, [Path(p) for p in paths.split(",") if p]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--group", type=parse_group, action="append", required=True)
    parser.add_argument("--baseline", help="Report each other group minus this group.")
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    groups = dict(args.group)
    if len(groups) != len(args.group):
        parser.error("Use each group name once.")

    report = write_trial_comparison(
        args.output, groups, args.baseline, args.samples, args.seed
    )
    print(json.dumps(report.get("differences", report["groups"]), indent=2))
