"""Pool the paired live comparisons of one preset pair."""

import random
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from memory_harness.reporting.domain.bootstrap import Trial, describe, difference

SAMPLES = 10000
SEED = 0
# The first paragraph of the summary script's description. The summary file records it.
LIVE_SUMMARY_DESCRIPTION = "Pool the paired live comparisons by preset pair and write one summary for the report."
ARMS = ("before", "after")


def lookups(cases: Sequence[Mapping[str, Any]]) -> list[int] | None:
    """Return the memory lookups of each case: the first delivery and every follow-up.

    Return None when a report does not record them. Older print reports lack the field.
    """
    counts = []
    for case in cases:
        if "event_ids" in case:
            counts.append(len(case["event_ids"]))
        elif "recall_calls_after_start" in case:
            counts.append(1 + case["recall_calls_after_start"])
        else:
            return None
    return counts


def pool_preset_pair(
    baseline: str,
    candidate: str,
    sources: Sequence[str],
    rounds: int,
    trials: Mapping[str, Sequence[Trial]],
    searches: Mapping[str, Sequence[list[int] | None]],
    rng: random.Random,
) -> dict[str, Any]:
    """Return the pooled comparison of one preset pair over all its rounds."""
    recorded = all(s is not None for arm in searches.values() for s in arm)

    return {
        "baseline": baseline,
        "candidate": candidate,
        "suites": sorted({t["task"].split("/")[0] for t in trials["before"]}),
        "sources": list(sources),
        "rounds": rounds,
        "tasks": len({t["task"] for t in trials["before"]}),
        "trials_per_arm": len(trials["before"]),
        "lookups_per_task": {
            "baseline": round(
                statistics.fmean(n for s in searches["before"] if s for n in s), 3
            ),
            "candidate": round(
                statistics.fmean(n for s in searches["after"] if s for n in s), 3
            ),
        }
        if recorded
        else None,
        "baseline_stats": describe(trials["before"], rng, SAMPLES),
        "candidate_stats": describe(trials["after"], rng, SAMPLES),
        "difference": difference(trials["before"], trials["after"], rng, SAMPLES),
    }


def live_summary(comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": 1,
        "description": LIVE_SUMMARY_DESCRIPTION,
        "method": (
            f"Percentile bootstrap with {SAMPLES} samples and seed {SEED}. Paired differences "
            "resample tasks and keep all repeats of a task together."
        ),
        "comparisons": comparisons,
    }
