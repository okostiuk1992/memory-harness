"""Pool the paired live comparisons by preset pair and write one summary."""

import random
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.live_pooling import (
    ARMS,
    SEED,
    live_summary,
    lookups,
    pool_preset_pair,
)
from memory_harness.reporting.infrastructure.live_runs import (
    preset_comparisons,
    report_cases,
    round_folders,
)
from memory_harness.reporting.infrastructure.result_files import write_report
from memory_harness.reporting.infrastructure.trial_rows import load_rows

REPORT_FILE = "report.json"


def summarize_live_runs(runs: Path) -> dict[str, Any]:
    """Pool the rounds of each preset pair in the runs folder."""
    groups = preset_comparisons(runs)

    rng = random.Random(SEED)
    comparisons = []
    for (baseline, candidate), folders in sorted(groups.items()):
        rounds = round_folders(folders)
        trials = {
            arm: [t for r in rounds for t in load_rows(r / arm / REPORT_FILE)]
            for arm in ARMS
        }
        searches = {
            arm: [lookups(report_cases(r / arm / REPORT_FILE)) for r in rounds]
            for arm in ARMS
        }
        comparisons.append(
            pool_preset_pair(
                baseline,
                candidate,
                [f.name for f in folders],
                len(rounds),
                trials,
                searches,
                rng,
            )
        )

    return live_summary(comparisons)


def write_live_summary(output: Path, runs: Path) -> dict[str, Any]:
    summary = summarize_live_runs(runs)
    write_report(output, summary)
    return summary
