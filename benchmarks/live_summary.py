"""Pool the paired live comparisons by preset pair and write one summary for the report.

Each make compare run writes runs/<name>/comparison.json and one folder per round. Runs
that compare the same two presets pool their rounds. benchmarks/stats.py computes the
intervals: it resamples tasks with all their repeats.
"""

import argparse
import json
import random
import statistics
from pathlib import Path

from stats import describe, difference, load_rows

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = 10000


def lookups(report: Path) -> list[int] | None:
    """Return the memory lookups of each case: the first delivery and every follow-up.

    Return None when a report does not record them. Older print reports lack the field.
    """
    cases = json.loads(report.read_text())["cases"]
    counts = []
    for case in cases:
        if "event_ids" in case:
            counts.append(len(case["event_ids"]))
        elif "recall_calls_after_start" in case:
            counts.append(1 + case["recall_calls_after_start"])
        else:
            return None
    return counts


def summarize(runs: Path) -> dict:
    groups: dict[tuple[str, str], list[Path]] = {}
    for path in sorted(runs.glob("*/comparison.json")):
        data = json.loads(path.read_text())
        if "presets" not in data or "vibemembench" in path.parent.name:
            continue
        pair = (data["presets"]["before"], data["presets"]["after"])
        groups.setdefault(pair, []).append(path.parent)

    rng = random.Random(0)
    comparisons = []
    for (baseline, candidate), folders in sorted(groups.items()):
        rounds = sorted(r for f in folders for r in f.glob("r*-fixed-*") if r.is_dir())
        trials = {
            arm: [t for r in rounds for t in load_rows(r / arm / "report.json")]
            for arm in ("before", "after")
        }
        searches = {
            arm: [lookups(r / arm / "report.json") for r in rounds]
            for arm in ("before", "after")
        }
        recorded = all(s is not None for arm in searches.values() for s in arm)

        comparisons.append(
            {
                "baseline": baseline,
                "candidate": candidate,
                "suites": sorted({t["task"].split("/")[0] for t in trials["before"]}),
                "sources": [f.name for f in folders],
                "rounds": len(rounds),
                "tasks": len({t["task"] for t in trials["before"]}),
                "trials_per_arm": len(trials["before"]),
                "lookups_per_task": {
                    "baseline": round(
                        statistics.fmean(n for s in searches["before"] for n in s), 3
                    ),
                    "candidate": round(
                        statistics.fmean(n for s in searches["after"] for n in s), 3
                    ),
                }
                if recorded
                else None,
                "baseline_stats": describe(trials["before"], rng, SAMPLES),
                "candidate_stats": describe(trials["after"], rng, SAMPLES),
                "difference": difference(
                    trials["before"], trials["after"], rng, SAMPLES
                ),
            }
        )

    return {
        "version": 1,
        "description": __doc__.split("\n\n")[0],
        "method": (
            f"Percentile bootstrap with {SAMPLES} samples and seed 0. Paired differences "
            "resample tasks and keep all repeats of a task together."
        ),
        "comparisons": comparisons,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    args = parser.parse_args()

    summary = summarize(args.runs)
    args.output.write_text(json.dumps(summary, indent=2) + "\n")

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


if __name__ == "__main__":
    main()
