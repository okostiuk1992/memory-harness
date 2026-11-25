"""Pool the Stage A VibeMemBench runs by case and arm, and write one summary for the report.

Stage A runs in several folders, runs/vibemembench-stage-a-*/comparison.json. Each folder
runs some cases with some arms. A case whose gold patch fails has no arm results there. A
later folder can run the arms on that case. This script joins the folders by case, arm, and
attempt, and rescores each saved verdict with the upstream resolve rule.

By default the summary uses attempt 1 only, the Phase 5 comparison. With --all-attempts it
pools every attempt. The intervals resample cases and keep all attempts of a case together.

A solver that reaches its time limit reports no token usage. The summary counts its
uncached input as zero, so the cost of an arm with a timeout is a lower bound. The paired
cost change leaves out the cases where either arm timed out in any attempt.
"""

import argparse
import json
import random
import sqlite3
import statistics
from collections.abc import Callable
from pathlib import Path

from stats import difference, per_success_change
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
        "attempt": row.get("attempt", 1),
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
    """Return the attempts by (case, arm) and the gold result of each case."""
    results: dict[tuple[str, str], list[dict]] = {}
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
            result = outcome(row)
            attempts = results.setdefault((row["case"], row["arm"]), [])
            if any(r["attempt"] == result["attempt"] for r in attempts):
                raise ValueError(
                    f"Two runs report {row['arm']} attempt {result['attempt']} on {row['case']}."
                )
            folder = (
                row["arm"]
                if result["attempt"] == 1
                else f"{row['arm']}-a{result['attempt']}"
            )
            route = (row.get("memory") or {}).get("routing")
            if route is None and row["arm"].startswith("frozen"):
                route = stored_routing(path.parent / row["case"] / folder)
            result["routing"] = route
            result["source"] = shown(path.parent)
            attempts.append(result)

    for attempts in results.values():
        attempts.sort(key=lambda r: r["attempt"])
    return results, gold


def trials(results: dict, arm: str, cases: list[str]) -> list[dict]:
    """Return stats.py trials, one per attempt. A timeout counts zero tokens."""
    return [
        {
            "task": case,
            "passed": r["passed"],
            "uncached_input_tokens": r["uncached_input_tokens"] or 0,
            "input_tokens": r["input_tokens"] or 0,
            "output_tokens": r["output_tokens"] or 0,
        }
        for case in cases
        for r in results[(case, arm)]
    ]


def case_ratio_ci(
    groups: list[list[dict]],
    numerator: Callable[[dict], float],
    denominator: Callable[[dict], float],
    rng: random.Random,
    digits: int = 1,
) -> list[float] | None:
    """Resample cases with all their attempts. Return None when few draws have a denominator."""
    totals = [
        (sum(numerator(r) for r in g), sum(denominator(r) for r in g)) for g in groups
    ]

    draws = []
    for _ in range(SAMPLES):
        sample = rng.choices(totals, k=len(totals))
        below = sum(d for _, d in sample)
        if below:
            draws.append(sum(n for n, _ in sample) / below)
    if len(draws) < 0.95 * SAMPLES:
        return None
    draws.sort()

    return [
        round(draws[int(0.025 * len(draws))], digits),
        round(draws[int(0.975 * len(draws)) - 1], digits),
    ]


def end_to_end(r: dict) -> float:
    return r["seconds"] + (r["lookup_seconds"] or 0)


def arm_summary(results: dict, arm: str, cases: list[str], rng: random.Random) -> dict:
    groups = [results[(case, arm)] for case in cases]
    rows = [r for g in groups for r in g]
    verified = sum(r["passed"] for r in rows)
    tokens = sum(r["uncached_input_tokens"] or 0 for r in rows)
    timed = all(r["seconds"] is not None for r in rows)
    lookups = sorted(
        r["lookup_seconds"] for r in rows if r["lookup_seconds"] is not None
    )
    routes = [r["routing"] for r in rows if r["routing"]]
    timeouts = sum(not r["completed"] for r in rows)

    return {
        "cases": len(groups),
        "attempts": len(rows),
        "verified": verified,
        "verified_rate": round(verified / len(rows), 4),
        "verified_rate_ci95": case_ratio_ci(
            groups, lambda r: float(r["passed"]), lambda r: 1.0, rng, 4
        ),
        "passed_tests_ignoring_budget": sum(r["passed_any_cost"] for r in rows),
        "budget_exceeded": sum(r["status"] == "budget-exceeded" for r in rows),
        "solver_timeouts": timeouts,
        "uncached_input_per_verified": round(tokens / verified, 1)
        if verified
        else None,
        "uncached_input_per_verified_ci95": case_ratio_ci(
            groups,
            lambda r: r["uncached_input_tokens"] or 0,
            lambda r: float(r["passed"]),
            rng,
        ),
        "cost_is_lower_bound": timeouts > 0,
        "seconds_per_verified": round(sum(r["seconds"] for r in rows) / verified, 1)
        if verified and timed
        else None,
        "end_to_end_seconds_per_verified": round(
            sum(end_to_end(r) for r in rows) / verified, 1
        )
        if verified and timed
        else None,
        "end_to_end_seconds_per_verified_ci95": case_ratio_ci(
            groups, end_to_end, lambda r: float(r["passed"]), rng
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


def pass_share(results: dict, case: str, arm: str) -> float:
    attempts = results[(case, arm)]
    return sum(r["passed"] for r in attempts) / len(attempts)


def pair_summary(
    results: dict, baseline: str, candidate: str, cases: list[str], rng: random.Random
) -> dict:
    before = trials(results, baseline, cases)
    after = trials(results, candidate, cases)
    diff = difference(before, after, rng, SAMPLES)

    complete = [
        case
        for case in cases
        if all(r["completed"] for r in results[(case, baseline)])
        and all(r["completed"] for r in results[(case, candidate)])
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
        "attempts": [len(before), len(after)],
        # With one attempt per case, these count the cases that only one arm verified.
        "baseline_only": sum(
            pass_share(results, c, baseline) > pass_share(results, c, candidate)
            for c in cases
        ),
        "candidate_only": sum(
            pass_share(results, c, candidate) > pass_share(results, c, baseline)
            for c in cases
        ),
        "pass_rate": diff["pass_rate"],
        "uncached_input_per_verified": cost,
        "cost_cases": len(complete),
    }


def summarize(
    paths: list[Path],
    seed: int = 0,
    arms: list[str] | None = None,
    all_attempts: bool = False,
    pairs: list[tuple[str, str]] | None = None,
) -> dict:
    rng = random.Random(seed)
    results, gold = collect(paths)
    if not all_attempts:
        results = {
            key: [r for r in rows if r["attempt"] == 1] for key, rows in results.items()
        }
        results = {key: rows for key, rows in results.items() if rows}

    order = arms or ARM_ORDER
    present = [a for a in order if any(arm == a for _, arm in results)]
    ran = {arm: sorted(c for c, a in results if a == arm) for arm in present}
    common = (
        sorted(set.intersection(*(set(v) for v in ran.values()))) if present else []
    )

    compared = []
    for baseline, candidate in pairs or PAIRS:
        if baseline in ran and candidate in ran:
            shared = sorted(set(ran[baseline]) & set(ran[candidate]))
            if shared:
                compared.append(pair_summary(results, baseline, candidate, shared, rng))

    return {
        "version": 2,
        "sources": sorted(shown(p) for p in paths),
        "rule": "Upstream resolve rule: passed_match and no verifier error. "
        "A run over the solver token budget fails the official count.",
        "attempts": "all" if all_attempts else "first",
        "budget": BUDGET,
        "samples": SAMPLES,
        "seed": seed,
        "arms": present,
        "common_cases": common,
        "arm_cases": {arm: len(v) for arm, v in ran.items()},
        "summary": {arm: arm_summary(results, arm, common, rng) for arm in present},
        "pairs": compared,
        "excluded": {name: g for name, g in sorted(gold.items()) if not g["verified"]},
        "cases": {
            case: {
                arm: results[(case, arm)] if all_attempts else results[(case, arm)][0]
                for arm in present
                if (case, arm) in results
            }
            for case in sorted({c for c, _ in results})
        },
    }


def pair_arg(value: str) -> tuple[str, str]:
    baseline, _, candidate = value.partition(":")
    if not baseline or not candidate:
        raise argparse.ArgumentTypeError(f"Use BASELINE:CANDIDATE, not {value!r}.")
    return baseline, candidate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    parser.add_argument(
        "--glob",
        default="vibemembench-stage-a-*",
        help="Run folders to pool. Phase 9 uses vibemembench-phase9-*.",
    )
    parser.add_argument(
        "--all-attempts",
        action="store_true",
        help="Pool every attempt. By default the summary uses attempt 1 only.",
    )
    parser.add_argument("--arms", nargs="+", help="The arms to summarize, in order.")
    parser.add_argument(
        "--pair",
        action="append",
        type=pair_arg,
        metavar="BASELINE:CANDIDATE",
        help="A paired comparison. By default the Stage A pairs.",
    )

    args = parser.parse_args()
    paths = sorted(args.runs.resolve().glob(f"{args.glob}/comparison.json"))
    summary = summarize(
        paths, arms=args.arms, all_attempts=args.all_attempts, pairs=args.pair
    )

    args.output.write_text(json.dumps(summary, indent=2) + "\n")
    print(
        f"{len(summary['common_cases'])} common cases, arms {', '.join(summary['arms'])}. "
        f"Wrote {args.output}."
    )


if __name__ == "__main__":
    main()
