"""Aggregate the arms of an early VibeMemBench run for the final report."""

import statistics
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExternalArm:
    """The measures of one arm of an early run. None marks a value that the run lacks."""

    cases: int
    attempts: int
    memory_bytes_mean: float | None
    lookup_seconds_median: float | None
    extraction_input_tokens: int | None
    prepare_seconds_mean: float | None
    completed: list[dict[str, Any]]
    verified: int
    completed_solvers: int


def comparable(data: dict[str, Any]) -> bool:
    """An aborted run leaves arms with different cases. Its numbers compare nothing."""
    cases = [
        frozenset(r["case"] for r in data["results"] if r["arm"] == arm)
        for arm in data["summary"]
    ]
    return bool(cases) and bool(cases[0]) and len(set(cases)) <= 1


def external_arm(data: dict[str, Any], arm: str) -> ExternalArm:
    summary = data["summary"][arm]
    rows = [r for r in data["results"] if r["arm"] == arm]
    lookups = sorted(
        r["memory"]["recall_seconds"]
        for r in rows
        if (r.get("memory") or {}).get("recall_seconds") is not None
    )
    prep = [
        r["memory"]["prepare_seconds"]
        for r in rows
        if (r.get("memory") or {}).get("prepare_seconds") is not None
    ]
    extraction = [
        ((r.get("memory") or {}).get("retain_usage") or {}).get("input_tokens")
        for r in rows
    ]

    return ExternalArm(
        cases=len({r["case"] for r in rows}),
        attempts=len(rows),
        memory_bytes_mean=sum(r.get("memory_utf8_bytes") or 0 for r in rows) / len(rows)
        if rows
        else None,
        lookup_seconds_median=lookups[len(lookups) // 2] if lookups else None,
        extraction_input_tokens=sum(e for e in extraction if e)
        if any(extraction)
        else None,
        prepare_seconds_mean=statistics.fmean(prep) if prep else None,
        completed=[r for r in rows if r.get("usage")],
        verified=summary["verified"],
        completed_solvers=summary["completed_solvers"],
    )


@dataclass(frozen=True)
class ExternalRun:
    """The arms of one early run. arms is None when the arms did not run the same cases."""

    folder: str
    arms: list[tuple[str, ExternalArm]] | None


def external_runs(runs: list[tuple[str, dict[str, Any]]]) -> list[ExternalRun]:
    """Aggregate each run folder and its comparison.json, in the given order."""
    out = []
    for folder, data in runs:
        if not comparable(data):
            out.append(ExternalRun(folder=folder, arms=None))
            continue
        arms = [(arm, external_arm(data, arm)) for arm in data["summary"]]
        out.append(ExternalRun(folder=folder, arms=arms))
    return out
