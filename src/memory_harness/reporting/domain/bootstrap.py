"""Compare repeated benchmark runs with bootstrap confidence intervals.

Codex usage varies between fresh sessions with identical inputs. A single run per
condition cannot separate a real change from this variation. These functions group
per-trial rows from several reports and resample them.
"""

import random
import statistics
from collections.abc import Mapping, Sequence
from typing import Any, NotRequired, TypedDict, cast

METRICS = ("uncached_input_tokens", "input_tokens", "output_tokens")
FEW_TRIALS = 10


class Trial(TypedDict):
    """One attempt at one task. The task name includes its suite."""

    task: str
    passed: bool
    uncached_input_tokens: int
    input_tokens: int
    output_tokens: int
    # The report that holds the row. Trials that a summary builds have no source.
    source: NotRequired[str]


def measure(trial: Trial, metric: str) -> int:
    """Return one counted measure of a trial: a token count, or the pass flag as 0 or 1."""
    return cast(Mapping[str, int], trial)[metric]


def interval(values: Sequence[float], rng: random.Random, samples: int) -> list[float]:
    means = sorted(
        statistics.fmean(rng.choices(values, k=len(values))) for _ in range(samples)
    )
    return [means[int(0.025 * samples)], means[int(0.975 * samples) - 1]]


def per_success(
    trials: Sequence[Trial], rng: random.Random, samples: int
) -> list[float] | None:
    """Resample whole trials, so failed attempts keep their cost."""

    def ratio(sample: Sequence[Trial]) -> float | None:
        passed = sum(t["passed"] for t in sample)
        return (
            sum(t["uncached_input_tokens"] for t in sample) / passed if passed else None
        )

    values = [ratio(rng.choices(trials, k=len(trials))) for _ in range(samples)]
    finite = sorted(v for v in values if v is not None)
    if len(finite) < 0.95 * samples:
        return None
    return [finite[int(0.025 * len(finite))], finite[int(0.975 * len(finite)) - 1]]


def describe(
    trials: Sequence[Trial], rng: random.Random, samples: int
) -> dict[str, Any]:
    passed = sum(t["passed"] for t in trials)
    result: dict[str, Any] = {
        "trials": len(trials),
        "tasks": len({t["task"] for t in trials}),
        "passed": passed,
        "pass_rate": round(passed / len(trials), 4),
        "uncached_input_per_success": round(
            sum(t["uncached_input_tokens"] for t in trials) / passed, 1
        )
        if passed
        else None,
        "uncached_input_per_success_ci95": per_success(trials, rng, samples),
    }

    for metric in METRICS:
        values = [measure(t, metric) for t in trials]
        result[metric] = {
            "mean": round(statistics.fmean(values), 1),
            "ci95": [round(v, 1) for v in interval(values, rng, samples)],
        }

    spread = {}
    for task in sorted({t["task"] for t in trials}):
        costs = [t["uncached_input_tokens"] for t in trials if t["task"] == task]
        if len(costs) > 1:
            spread[task] = {
                "repeats": len(costs),
                "min": min(costs),
                "max": max(costs),
            }
    result["repeat_spread"] = spread

    if len(trials) < FEW_TRIALS:
        result["warning"] = f"Fewer than {FEW_TRIALS} trials give wide intervals."
    return result


def difference(
    baseline: Sequence[Trial],
    candidate: Sequence[Trial],
    rng: random.Random,
    samples: int,
) -> dict[str, Any]:
    """Return candidate minus baseline. Pair by task when both groups ran the same tasks."""
    tasks = sorted({t["task"] for t in baseline})
    paired = tasks == sorted({t["task"] for t in candidate})
    result: dict[str, Any] = {"paired_by_task": paired}

    for metric in METRICS + ("passed",):
        if paired:
            # Resample tasks. Each task contributes the mean of its repeats in each group.
            def task_mean(group: Sequence[Trial], task: str) -> float:
                return statistics.fmean(
                    float(measure(t, metric)) for t in group if t["task"] == task
                )

            deltas = [task_mean(candidate, k) - task_mean(baseline, k) for k in tasks]
            point = statistics.fmean(deltas)
            draws = sorted(
                statistics.fmean(rng.choices(deltas, k=len(deltas)))
                for _ in range(samples)
            )
        else:
            a = [float(measure(t, metric)) for t in baseline]
            b = [float(measure(t, metric)) for t in candidate]
            point = statistics.fmean(b) - statistics.fmean(a)
            draws = sorted(
                statistics.fmean(rng.choices(b, k=len(b)))
                - statistics.fmean(rng.choices(a, k=len(a)))
                for _ in range(samples)
            )

        low, high = draws[int(0.025 * samples)], draws[int(0.975 * samples) - 1]
        result["pass_rate" if metric == "passed" else metric] = {
            "difference": round(point, 4 if metric == "passed" else 1),
            "ci95": [round(low, 4), round(high, 4)]
            if metric == "passed"
            else [round(low, 1), round(high, 1)],
            "ci_excludes_zero": low > 0 or high < 0,
        }

    if paired:
        result["uncached_input_per_success"] = per_success_change(
            baseline, candidate, tasks, rng, samples
        )
    return result


def per_success_change(
    baseline: Sequence[Trial],
    candidate: Sequence[Trial],
    tasks: Sequence[str],
    rng: random.Random,
    samples: int,
) -> dict[str, Any] | None:
    """Return the relative change in uncached input per verified success.

    Resample tasks with all their repeats, so failed attempts keep their cost and the
    repeats of one task stay together.
    """
    by_task = {
        k: (
            [t for t in baseline if t["task"] == k],
            [t for t in candidate if t["task"] == k],
        )
        for k in tasks
    }

    def change(keys: Sequence[str]) -> float | None:
        before = [t for k in keys for t in by_task[k][0]]
        after = [t for k in keys for t in by_task[k][1]]
        passed_before = sum(t["passed"] for t in before)
        passed_after = sum(t["passed"] for t in after)
        if not passed_before or not passed_after:
            return None
        cost_before = sum(t["uncached_input_tokens"] for t in before) / passed_before
        cost_after = sum(t["uncached_input_tokens"] for t in after) / passed_after
        return cost_after / cost_before - 1

    point = change(tasks)
    draws = sorted(
        v
        for v in (change(rng.choices(tasks, k=len(tasks))) for _ in range(samples))
        if v is not None
    )

    if point is None or len(draws) < 0.95 * samples:
        return None
    low, high = draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws)) - 1]
    return {
        "relative_change": round(point, 4),
        "ci95": [round(low, 4), round(high, 4)],
        "ci_excludes_zero": low > 0 or high < 0,
    }


def compare_groups(
    trials: Mapping[str, Sequence[Trial]],
    baseline: str | None,
    samples: int,
    seed: int,
) -> dict[str, Any]:
    """Describe each group and, with a baseline, each other group minus the baseline."""
    rng = random.Random(seed)
    report: dict[str, Any] = {
        "method": (
            "Percentile bootstrap with "
            f"{samples} samples and seed {seed}. Uncached input per success resamples whole trials. "
            "Paired differences resample tasks and average repeats within each task."
        ),
        "groups": {name: describe(rows, rng, samples) for name, rows in trials.items()},
    }

    if baseline is not None:
        if baseline not in trials:
            raise ValueError("The baseline must name one of the groups.")
        report["differences"] = {
            name: difference(trials[baseline], rows, rng, samples)
            for name, rows in trials.items()
            if name != baseline
        }
    return report
