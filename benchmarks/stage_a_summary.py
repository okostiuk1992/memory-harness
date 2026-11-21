"""Pool the Stage A VibeMemBench runs by case and arm, and write one summary for the report.

Stage A runs in several folders, runs/vibemembench-stage-a-*/comparison.json. Each folder
runs some cases with some arms. A case whose gold patch fails has no arm results there. A
later folder can run the arms on that case. This script joins the folders by case and arm
and rescores each saved verdict with the upstream resolve rule. benchmarks/stats.py
computes the intervals: it resamples cases.

A solver that reaches its time limit reports no token usage. The summary counts its
uncached input as zero, so the cost of an arm with a timeout is a lower bound. The paired
cost change leaves out the cases where either arm timed out.
"""

import argparse
import json
import random
import sqlite3
import statistics
from pathlib import Path

from stats import difference, interval, per_success, per_success_change
from vibemembench import BUDGET, routing

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = 10000
ARM_ORDER = ("frozen", "frozen-catalog", "off", "notes", "full-history")
# Each pair is (baseline, candidate). The difference is candidate minus baseline.
PAIRS = (
    ("off", "frozen"),
    ("frozen", "frozen-catalog"),
    ("off", "frozen-catalog"),
    ("off", "notes"),
    ("off", "full-history"),
)
VERIFIER_FAILURES = (125, 126, 127)


def shown(path: Path) -> str:
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def resolved(verdict: dict) -> bool:
    """Apply the upstream rule: the expected tests match, with no verifier error."""
    return (
        bool(verdict.get("passed_match"))
        and not verdict.get("error")
        and verdict.get("exit_code") not in VERIFIER_FAILURES
    )


def outcome(row: dict) -> dict:
    """Rescore one arm result. Keep the recorded status when no verdict exists."""
    verdict = row.get("verdict")
    status = row["status"]
    tests = False
    if verdict and verdict.get("status") != "verifier-timeout":
        tests = resolved(verdict)
        status = "verified" if tests else "failed-tests"
        if row.get("budget_exceeded"):
            status = "budget-exceeded"
    usage = row.get("usage") or {}
    return {
        "status": status,
        "passed": status == "verified",
        "passed_any_cost": tests,
        "completed": "usage" in row,
        "uncached_input_tokens": row.get("uncached_input_tokens"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        # A timed-out solver ran for the whole limit.
        "seconds": row.get("seconds")
        if "usage" in row
        else (BUDGET["solver_seconds"] if status == "solver-timeout" else None),
        "memory_utf8_bytes": row.get("memory_utf8_bytes"),
        # The target lookup only. Preparation runs once for a project's history.
        "lookup_seconds": (row.get("memory") or {}).get("recall_seconds"),
    }


def stored_routing(folder: Path) -> dict | None:
    """Read the routing of the target query from a saved store. Early runs did not record it."""
    found = sorted(folder.glob("store/*/store.sqlite3"))
    if not found:
        return None
    with sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True) as db:
        return routing(db)


def collect(paths: list[Path]) -> tuple[dict, dict]:
    """Return the arm results by (case, arm) and the gold result of each case."""
    results: dict[tuple[str, str], dict] = {}
    gold: dict[str, dict] = {}
    for path in paths:
        data = json.loads(path.read_text())
        for name, check in data["gold"].items():
            ok = check.get("status") != "verifier-timeout" and resolved(check)
            previous = gold.get(name)
            if previous is None or (ok and not previous["verified"]):
                gold[name] = {
                    "verified": ok,
                    "status": "verified" if ok else check["status"],
                    "passed_match": check.get("passed_match"),
                    "exit_code": check.get("exit_code"),
                    "source": shown(path.parent),
                }
        for row in data["results"]:
            if row["status"] == "gold-blocked":
                continue
            key = (row["case"], row["arm"])
            if key in results:
                raise ValueError(f"Two runs report {key[1]} on {key[0]}.")
            result = outcome(row)
            route = (row.get("memory") or {}).get("routing")
            if route is None and row["arm"].startswith("frozen"):
                route = stored_routing(path.parent / row["case"] / row["arm"])
            result["routing"] = route
            result["source"] = shown(path.parent)
            results[key] = result
    return results, gold


def trials(results: dict, arm: str, cases: list[str]) -> list[dict]:
    """Return stats.py trials. A timeout counts zero tokens, so the cost is a lower bound."""
    out = []
    for case in cases:
        r = results[(case, arm)]
        out.append(
            {
                "task": case,
                "passed": r["passed"],
                "uncached_input_tokens": r["uncached_input_tokens"] or 0,
                "input_tokens": r["input_tokens"] or 0,
                "output_tokens": r["output_tokens"] or 0,
            }
        )
    return out


def per_verified_ci(
    values: list[float], passed: list[bool], rng: random.Random
) -> list[float] | None:
    """Resample cases, so failed attempts keep their cost. Return None when few draws pass."""
    pairs = list(zip(values, passed))
    draws = []
    for _ in range(SAMPLES):
        sample = rng.choices(pairs, k=len(pairs))
        count = sum(p for _, p in sample)
        if count:
            draws.append(sum(v for v, _ in sample) / count)
    if len(draws) < 0.95 * SAMPLES:
        return None
    draws.sort()
    return [
        round(draws[int(0.025 * len(draws))], 1),
        round(draws[int(0.975 * len(draws)) - 1], 1),
    ]


def arm_summary(results: dict, arm: str, cases: list[str], rng: random.Random) -> dict:
    rows = [results[(case, arm)] for case in cases]
    group = trials(results, arm, cases)
    verified = sum(r["passed"] for r in rows)
    seconds = [r["seconds"] for r in rows if r["seconds"] is not None]
    timed = len(seconds) == len(rows)
    end_to_end = (
        [r["seconds"] + (r["lookup_seconds"] or 0) for r in rows] if timed else []
    )
    lookups = sorted(
        r["lookup_seconds"] for r in rows if r["lookup_seconds"] is not None
    )
    routes = [r["routing"] for r in rows if r["routing"]]
    timeouts = sum(not r["completed"] for r in rows)
    return {
        "cases": len(rows),
        "verified": verified,
        "verified_rate": round(verified / len(rows), 4),
        "verified_rate_ci95": [
            round(v, 4)
            for v in interval([float(r["passed"]) for r in rows], rng, SAMPLES)
        ],
        "passed_tests_ignoring_budget": sum(r["passed_any_cost"] for r in rows),
        "budget_exceeded": sum(r["status"] == "budget-exceeded" for r in rows),
        "solver_timeouts": timeouts,
        "uncached_input_per_verified": round(
            sum(t["uncached_input_tokens"] for t in group) / verified, 1
        )
        if verified
        else None,
        "uncached_input_per_verified_ci95": per_success(group, rng, SAMPLES),
        "cost_is_lower_bound": timeouts > 0,
        "seconds_per_verified": round(sum(seconds) / verified, 1)
        if verified and timed
        else None,
        "end_to_end_seconds_per_verified": round(sum(end_to_end) / verified, 1)
        if verified and timed
        else None,
        "end_to_end_seconds_per_verified_ci95": per_verified_ci(
            end_to_end, [r["passed"] for r in rows], rng
        )
        if timed
        else None,
        "lookup_seconds_median": lookups[len(lookups) // 2] if lookups else None,
        "memory_utf8_bytes_mean": round(
            statistics.fmean(r["memory_utf8_bytes"] or 0 for r in rows), 1
        ),
        "routing": {
            "recorded": len(routes),
            "with_catalog": sum(r.get("catalog_domains", 0) > 0 for r in routes),
            "domain_scoped": sum(r["scopes"] != ["unknown"] for r in routes),
            "vector_records": sum(r["vector_records"] for r in routes),
        }
        if routes
        else None,
    }


def pair_summary(
    results: dict, baseline: str, candidate: str, cases: list[str], rng: random.Random
) -> dict:
    before = trials(results, baseline, cases)
    after = trials(results, candidate, cases)
    diff = difference(before, after, rng, SAMPLES)
    complete = [
        case
        for case in cases
        if results[(case, baseline)]["completed"]
        and results[(case, candidate)]["completed"]
    ]
    cost = per_success_change(
        [t for t in before if t["task"] in complete],
        [t for t in after if t["task"] in complete],
        complete,
        rng,
        SAMPLES,
    )
    return {
        "baseline": baseline,
        "candidate": candidate,
        "cases": len(cases),
        "baseline_only": sum(
            results[(c, baseline)]["passed"] and not results[(c, candidate)]["passed"]
            for c in cases
        ),
        "candidate_only": sum(
            results[(c, candidate)]["passed"] and not results[(c, baseline)]["passed"]
            for c in cases
        ),
        "pass_rate": diff["pass_rate"],
        "uncached_input_per_verified": cost,
        "cost_cases": len(complete),
    }


def summarize(paths: list[Path], seed: int = 0) -> dict:
    rng = random.Random(seed)
    results, gold = collect(paths)
    arms = [a for a in ARM_ORDER if any(arm == a for _, arm in results)]
    ran = {arm: sorted(c for c, a in results if a == arm) for arm in arms}
    common = sorted(set.intersection(*(set(v) for v in ran.values()))) if arms else []
    pairs = []
    for baseline, candidate in PAIRS:
        if baseline in ran and candidate in ran:
            shared = sorted(set(ran[baseline]) & set(ran[candidate]))
            if shared:
                pairs.append(pair_summary(results, baseline, candidate, shared, rng))
    return {
        "version": 1,
        "sources": sorted(shown(p) for p in paths),
        "rule": "Upstream resolve rule: passed_match and no verifier error. "
        "A run over the solver token budget fails the official count.",
        "budget": BUDGET,
        "samples": SAMPLES,
        "seed": seed,
        "arms": arms,
        "common_cases": common,
        "arm_cases": {arm: len(v) for arm, v in ran.items()},
        "summary": {arm: arm_summary(results, arm, common, rng) for arm in arms},
        "pairs": pairs,
        "excluded": {name: g for name, g in sorted(gold.items()) if not g["verified"]},
        "cases": {
            case: {arm: results[(case, arm)] for arm in arms if (case, arm) in results}
            for case in sorted({c for c, _ in results})
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    paths = sorted(args.runs.resolve().glob("vibemembench-stage-a-*/comparison.json"))
    summary = summarize(paths)
    args.output.write_text(json.dumps(summary, indent=2) + "\n")
    print(
        f"{len(summary['common_cases'])} common cases, arms {', '.join(summary['arms'])}. "
        f"Wrote {args.output}."
    )


if __name__ == "__main__":
    main()
