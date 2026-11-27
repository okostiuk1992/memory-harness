"""Pool the sde-bench runs by task and arm, and compare the arms.

Each runner result file holds one arm and one attempt. The summary joins the files by
task, arm, and attempt. The intervals resample tasks and keep all attempts of a task
together, as the Stage A summary does.

Corrections per task is the main metric. The runner stops after a pass or after its
correction limit. A run that failed before grading has no correction count. The summary
reports it as an error, and leaves its task out of each comparison that includes its arm.
"""

import random
import statistics
from collections.abc import Callable, Sequence
from typing import Any, TypedDict

from memory_harness.reporting.domain.bootstrap import Trial, per_success_change
from memory_harness.reporting.domain.stage_a_pooling import case_ratio_ci

SAMPLES = 10000
ARM_ORDER = (
    "project-memory-ungated",
    "project-memory-gated",
    "project-memory-linked",
    "project-memory-expanded",
    "project-memory",
    "bm25",
    "vanilla",
    "hindsight-http",
)
# Each pair is (baseline, candidate). The difference is candidate minus baseline.
PAIRS = (
    ("vanilla", "project-memory"),
    ("vanilla", "bm25"),
    ("bm25", "project-memory"),
    ("project-memory", "project-memory-expanded"),
    ("bm25", "project-memory-expanded"),
    ("project-memory-expanded", "project-memory-linked"),
    ("bm25", "project-memory-linked"),
    ("project-memory-ungated", "project-memory-gated"),
)
HISTORY_SOURCE = "history"
# The runner names the decision source of each task. Amended conversations are conversations.
SOURCE_GROUPS = {
    "history": "history",
    "conversation": "conversation",
    "conversation-amended": "conversation",
}
ALL_TASKS = "all"
RULE = (
    "Solved: the final tests pass within the runner's correction limit. "
    "Corrections: the runner's intervention count. "
    "Uncached input: input tokens minus cache-read tokens."
)


class SdeAttempt(TypedDict):
    """One attempt of one arm at one task, after the reader checked the runner row."""

    attempt: int
    solved: bool
    # None: the harness failed before grading.
    corrections: int | None
    capped: bool
    uncached_input_tokens: int | None
    output_tokens: int | None
    seconds: float | None
    error: str | None
    # The result file that holds the row.
    source: str


class SdeRow(TypedDict):
    """One task row of a runner result file."""

    task: str
    decision_source: str
    attempt: SdeAttempt


class SdeRun(TypedDict):
    """One runner result file: one arm and one attempt."""

    source: str
    arm: str
    attempt: int
    model: str
    # True: the run repeats attempts that failed before grading in another run.
    retry: bool
    rows: list[SdeRow]


Attempts = dict[tuple[str, str], list[SdeAttempt]]


class SdeRetry(TypedDict):
    """A failed attempt that a retry run replaced. The summary keeps the failure."""

    task: str
    arm: str
    attempt: int
    error: str | None
    failed_source: str
    retry_source: str


def failed(attempt: SdeAttempt) -> bool:
    return attempt["corrections"] is None


def collect(
    runs: Sequence[SdeRun],
) -> tuple[Attempts, dict[str, str], list[SdeRetry]]:
    """Return the attempts by (task, arm), the decision source of each task, and the retries.

    A retry run can replace only an attempt that failed before grading.
    """
    results: Attempts = {}
    sources: dict[str, str] = {}
    retries: list[SdeRetry] = []
    ordered = [r for r in runs if not r["retry"]] + [r for r in runs if r["retry"]]
    for run in ordered:
        for row in run["rows"]:
            task = row["task"]
            known = sources.setdefault(task, row["decision_source"])
            if known != row["decision_source"]:
                raise ValueError(
                    f"{run['source']} gives {task} the source {row['decision_source']}, "
                    f"not {known}."
                )

            attempts = results.setdefault((task, run["arm"]), [])
            same = [a for a in attempts if a["attempt"] == run["attempt"]]
            if not run["retry"]:
                if same:
                    raise ValueError(
                        f"Two runs report {run['arm']} attempt {run['attempt']} on {task}."
                    )
                attempts.append(row["attempt"])
                continue

            if not same or not failed(same[0]):
                raise ValueError(
                    f"{run['source']} retries {run['arm']} attempt {run['attempt']} on "
                    f"{task}, but no run reports that attempt as failed."
                )
            retries.append(
                {
                    "task": task,
                    "arm": run["arm"],
                    "attempt": run["attempt"],
                    "error": same[0]["error"],
                    "failed_source": same[0]["source"],
                    "retry_source": row["attempt"]["source"],
                }
            )
            attempts[attempts.index(same[0])] = row["attempt"]

    for attempts in results.values():
        attempts.sort(key=lambda a: a["attempt"])
    return results, sources, retries


def graded_tasks(
    results: Attempts, arms: Sequence[str], tasks: Sequence[str]
) -> list[str]:
    """Return the tasks where no attempt of these arms failed before grading."""
    return [
        task
        for task in tasks
        if not any(failed(a) for arm in arms for a in results[(task, arm)])
    ]


def corrections(attempt: SdeAttempt) -> float:
    return float(attempt["corrections"] or 0)


def uncached(attempt: SdeAttempt) -> float:
    return float(attempt["uncached_input_tokens"] or 0)


def seconds(attempt: SdeAttempt) -> float:
    return attempt["seconds"] or 0.0


def mean_ci(
    groups: Sequence[Sequence[SdeAttempt]],
    value: Callable[[SdeAttempt], float],
    rng: random.Random,
    digits: int = 1,
) -> list[float] | None:
    """Resample tasks with all their attempts. Return the interval of the mean per attempt."""
    return case_ratio_ci(groups, value, lambda _: 1.0, rng, digits)


def arm_summary(
    results: Attempts, arm: str, tasks: Sequence[str], rng: random.Random
) -> dict[str, Any]:
    """Describe one arm. The measures after the error count use graded attempts only."""
    every = [a for task in tasks for a in results[(task, arm)]]
    groups = [[a for a in results[(task, arm)] if not failed(a)] for task in tasks]
    groups = [g for g in groups if g]
    rows = [a for g in groups for a in g]
    solved = sum(a["solved"] for a in rows)
    if not rows:
        return {"tasks": len(tasks), "attempts": len(every), "errors": len(every)}

    return {
        "tasks": len(tasks),
        "attempts": len(every),
        "errors": len(every) - len(rows),
        "graded_tasks": len(groups),
        "solved": solved,
        "solved_rate": round(solved / len(rows), 4),
        "solved_rate_ci95": mean_ci(groups, lambda a: float(a["solved"]), rng, 4),
        "capped": sum(a["capped"] for a in rows),
        "corrections_per_task": round(statistics.fmean(map(corrections, rows)), 3),
        "corrections_per_task_ci95": mean_ci(groups, corrections, rng, 3),
        "uncached_input_per_task": round(statistics.fmean(map(uncached, rows)), 1),
        "uncached_input_per_task_ci95": mean_ci(groups, uncached, rng),
        "uncached_input_per_solved": round(sum(map(uncached, rows)) / solved, 1)
        if solved
        else None,
        "uncached_input_per_solved_ci95": case_ratio_ci(
            groups, uncached, lambda a: float(a["solved"]), rng
        ),
        "seconds_per_task": round(statistics.fmean(map(seconds, rows)), 1),
        "seconds_per_task_ci95": mean_ci(groups, seconds, rng),
    }


def task_mean(
    results: Attempts, task: str, arm: str, value: Callable[[SdeAttempt], float]
) -> float:
    return statistics.fmean(value(a) for a in results[(task, arm)])


def paired_difference(
    results: Attempts,
    baseline: str,
    candidate: str,
    tasks: Sequence[str],
    value: Callable[[SdeAttempt], float],
    rng: random.Random,
    digits: int,
) -> dict[str, Any]:
    """Return candidate minus baseline. Resample tasks. Each task gives its mean of attempts."""
    deltas = [
        task_mean(results, t, candidate, value) - task_mean(results, t, baseline, value)
        for t in tasks
    ]
    draws = sorted(
        statistics.fmean(rng.choices(deltas, k=len(deltas))) for _ in range(SAMPLES)
    )
    low, high = draws[int(0.025 * SAMPLES)], draws[int(0.975 * SAMPLES) - 1]
    return {
        "difference": round(statistics.fmean(deltas), digits),
        "ci95": [round(low, digits), round(high, digits)],
        "ci_excludes_zero": low > 0 or high < 0,
    }


def trials(results: Attempts, arm: str, tasks: Sequence[str]) -> list[Trial]:
    """Return bootstrap trials, one per attempt, for the cost per solved task."""
    return [
        {
            "task": task,
            "passed": a["solved"],
            "uncached_input_tokens": a["uncached_input_tokens"] or 0,
            "input_tokens": 0,
            "output_tokens": a["output_tokens"] or 0,
        }
        for task in tasks
        for a in results[(task, arm)]
    ]


def solved_share(results: Attempts, task: str, arm: str) -> float:
    return task_mean(results, task, arm, lambda a: float(a["solved"]))


def pair_summary(
    results: Attempts,
    baseline: str,
    candidate: str,
    tasks: Sequence[str],
    rng: random.Random,
) -> dict[str, Any]:
    """Compare two arms on the tasks where both arms graded every attempt."""
    graded = graded_tasks(results, (baseline, candidate), tasks)
    summary: dict[str, Any] = {
        "baseline": baseline,
        "candidate": candidate,
        "tasks": len(graded),
        "left_out_tasks": sorted(set(tasks) - set(graded)),
    }
    if not graded:
        return summary

    before = trials(results, baseline, graded)
    after = trials(results, candidate, graded)
    summary.update(
        attempts=[len(before), len(after)],
        baseline_better=sum(
            solved_share(results, t, baseline) > solved_share(results, t, candidate)
            for t in graded
        ),
        candidate_better=sum(
            solved_share(results, t, candidate) > solved_share(results, t, baseline)
            for t in graded
        ),
        fewer_corrections=sum(
            task_mean(results, t, candidate, corrections)
            < task_mean(results, t, baseline, corrections)
            for t in graded
        ),
        more_corrections=sum(
            task_mean(results, t, candidate, corrections)
            > task_mean(results, t, baseline, corrections)
            for t in graded
        ),
        corrections_per_task=paired_difference(
            results, baseline, candidate, graded, corrections, rng, 3
        ),
        solved_rate=paired_difference(
            results, baseline, candidate, graded, lambda a: float(a["solved"]), rng, 4
        ),
        uncached_input_per_task=paired_difference(
            results, baseline, candidate, graded, uncached, rng, 1
        ),
        uncached_input_per_solved=per_success_change(
            before, after, graded, rng, SAMPLES
        ),
    )
    return summary


def group_tasks(tasks: Sequence[str], sources: dict[str, str]) -> dict[str, list[str]]:
    """Split the tasks by decision source. The first group holds every task."""
    groups = {ALL_TASKS: list(tasks)}
    for task in tasks:
        groups.setdefault(SOURCE_GROUPS[sources[task]], []).append(task)
    return groups


def summarize_attempts(
    results: Attempts,
    sources: dict[str, str],
    files: Sequence[str],
    models: Sequence[str],
    seed: int,
    arms: Sequence[str] | None,
    pairs: Sequence[tuple[str, str]] | None,
    retries: Sequence[SdeRetry] = (),
) -> dict[str, Any]:
    """Return the summary of the collected attempts, with seeded intervals."""
    rng = random.Random(seed)
    order = arms or ARM_ORDER
    present = [a for a in order if any(arm == a for _, arm in results)]
    ran = {arm: {t for t, a in results if a == arm} for arm in present}
    common = sorted(set.intersection(*ran.values())) if present else []
    groups = group_tasks(common, sources)

    compared = [
        (baseline, candidate)
        for baseline, candidate in pairs or PAIRS
        if baseline in ran and candidate in ran
    ]
    errors = [
        {"task": task, "arm": arm, "attempt": a["attempt"], "error": a["error"]}
        for (task, arm), attempts in sorted(results.items())
        for a in attempts
        if failed(a)
    ]

    return {
        "version": 1,
        "sources": sorted(files),
        "models": sorted(set(models)),
        "rule": RULE,
        "samples": SAMPLES,
        "seed": seed,
        "arms": present,
        "attempts": {
            arm: sorted(
                {a["attempt"] for (_, x), r in results.items() if x == arm for a in r}
            )
            for arm in present
        },
        "common_tasks": common,
        "arm_tasks": {arm: len(v) for arm, v in ran.items()},
        "partial": bool(errors) or any(len(v) != len(common) for v in ran.values()),
        "errors": errors,
        # Failed attempts that a retry run replaced. Earlier summaries have no retries.
        "retried": list(retries),
        "summary": {
            name: {arm: arm_summary(results, arm, tasks, rng) for arm in present}
            for name, tasks in groups.items()
        },
        "pairs": {
            name: [pair_summary(results, b, c, tasks, rng) for b, c in compared]
            for name, tasks in groups.items()
        },
        "tasks": {
            task: {
                "decision_source": sources[task],
                **{
                    arm: results[(task, arm)]
                    for arm in present
                    if (task, arm) in results
                },
            }
            for task in sorted({t for t, _ in results})
        },
    }
