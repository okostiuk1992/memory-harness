"""Compare repeated benchmark runs with bootstrap confidence intervals.

Codex usage varies between fresh sessions with identical inputs. A single run per
condition cannot separate a real change from this variation. This script groups
per-trial rows from several reports and resamples them.
"""

import argparse
import json
import random
import statistics
from pathlib import Path

METRICS = ("uncached_input_tokens", "input_tokens", "output_tokens")
FEW_TRIALS = 10


def suite_of(path, data):
    """Find the suite or stream. Suites reuse task names, so a task name alone is ambiguous."""
    sources = [data] if isinstance(data, dict) else []
    manifest = Path(path).with_name("manifest.json")
    if manifest.exists() and manifest != Path(path):
        sources.append(json.loads(manifest.read_text()))
    for source in sources:
        for key in ("suite", "stream"):
            if isinstance(source.get(key), str) and source[key]:
                return source[key]
    raise ValueError(
        f"{path} names no suite. Add a suite field or a manifest.json with a suite or stream."
    )


def load_rows(path):
    """Read trial rows from a report.json file or from a coding tasks.json list."""
    data = json.loads(Path(path).read_text())
    rows = data if isinstance(data, list) else data.get("cases", data.get("trials"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path} contains no trial rows.")
    suite = suite_of(path, data)

    trials = []
    for row in rows:
        usage = row.get("usage") or {}
        passed = row.get("passed", row.get("pass"))
        task = row.get("task", row.get("case"))
        if type(passed) is not bool or task is None:
            raise ValueError(f"{path} has a row without a task name and verdict.")
        total, cached = usage.get("input_tokens"), usage.get("cached_input_tokens")
        if (
            type(total) is not int
            or type(cached) is not int
            or not 0 <= cached <= total
        ):
            raise ValueError(f"{path} has a row without consistent input usage.")
        trials.append(
            {
                # Pair by suite and task. Library and dispatch both have a task named handoff.
                "task": f"{row.get('suite', suite)}/{task}",
                "passed": passed,
                "uncached_input_tokens": total - cached,
                "input_tokens": total,
                "output_tokens": usage.get("output_tokens", 0),
                "source": str(path),
            }
        )

    return trials


def interval(values, rng, samples):
    means = sorted(
        statistics.fmean(rng.choices(values, k=len(values))) for _ in range(samples)
    )
    return [means[int(0.025 * samples)], means[int(0.975 * samples) - 1]]


def per_success(trials, rng, samples):
    """Resample whole trials, so failed attempts keep their cost."""

    def ratio(sample):
        passed = sum(t["passed"] for t in sample)
        return (
            sum(t["uncached_input_tokens"] for t in sample) / passed if passed else None
        )

    values = [ratio(rng.choices(trials, k=len(trials))) for _ in range(samples)]
    finite = sorted(v for v in values if v is not None)
    if len(finite) < 0.95 * samples:
        return None
    return [finite[int(0.025 * len(finite))], finite[int(0.975 * len(finite)) - 1]]


def describe(trials, rng, samples):
    passed = sum(t["passed"] for t in trials)
    result = {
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
        values = [t[metric] for t in trials]
        result[metric] = {
            "mean": round(statistics.fmean(values), 1),
            "ci95": [round(v, 1) for v in interval(values, rng, samples)],
        }

    spread = {}
    for task in sorted({t["task"] for t in trials}):
        values = [t["uncached_input_tokens"] for t in trials if t["task"] == task]
        if len(values) > 1:
            spread[task] = {
                "repeats": len(values),
                "min": min(values),
                "max": max(values),
            }
    result["repeat_spread"] = spread

    if len(trials) < FEW_TRIALS:
        result["warning"] = f"Fewer than {FEW_TRIALS} trials give wide intervals."
    return result


def difference(baseline, candidate, rng, samples):
    """Return candidate minus baseline. Pair by task when both groups ran the same tasks."""
    tasks = sorted({t["task"] for t in baseline})
    paired = tasks == sorted({t["task"] for t in candidate})
    result = {"paired_by_task": paired}

    for metric in METRICS + ("passed",):
        if paired:
            # Resample tasks. Each task contributes the mean of its repeats in each group.
            def task_mean(group, task):
                return statistics.fmean(
                    float(t[metric]) for t in group if t["task"] == task
                )

            deltas = [task_mean(candidate, k) - task_mean(baseline, k) for k in tasks]
            point = statistics.fmean(deltas)
            draws = sorted(
                statistics.fmean(rng.choices(deltas, k=len(deltas)))
                for _ in range(samples)
            )
        else:
            a = [float(t[metric]) for t in baseline]
            b = [float(t[metric]) for t in candidate]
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


def per_success_change(baseline, candidate, tasks, rng, samples):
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

    def change(keys):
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


def compare(groups, baseline=None, samples=10000, seed=0):
    rng = random.Random(seed)
    trials = {
        name: [t for path in paths for t in load_rows(path)]
        for name, paths in groups.items()
    }

    report = {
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


def parse_group(text):
    name, sep, paths = text.partition("=")
    if not sep or not name or not paths:
        raise argparse.ArgumentTypeError("Use NAME=REPORT[,REPORT...].")
    return name, [Path(p) for p in paths.split(",") if p]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--group", type=parse_group, action="append", required=True)
    parser.add_argument("--baseline", help="Report each other group minus this group.")
    parser.add_argument("--samples", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    groups = dict(args.group)
    if len(groups) != len(args.group):
        parser.error("Use each group name once.")
    report = compare(groups, args.baseline, args.samples, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report.get("differences", report["groups"]), indent=2))
