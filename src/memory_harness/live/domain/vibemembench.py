"""The arms, the budget, and the scoring rules of a VibeMemBench comparison."""

from datetime import datetime
from typing import Any

from memory_harness.live.domain.vibemembench_selection import pull_request_url

# The frozen configuration of MemConstruct, Hindsight, and no memory. Reports of earlier
# runs also name arms that MemConstruct no longer supports.
ARMS = ("hindsight", "frozen", "off")
DEFAULT_ARMS = ("frozen", "hindsight")
BUDGET: dict[str, Any] = {
    "memory_utf8_bytes": 2048,
    "target_lookups": 1,
    "solver_turns": 1,
    "solver_seconds": 240,
    "solver_uncached_input_tokens": 80_000,
    "reasoning_effort": "medium",
}
UPSTREAM_REVISION = "faf754671f5b850e1b4d1ff870db37a6a2480df6"
# The container exit codes that mean the verifier itself failed.
VERIFIER_FAILURES = (125, 126, 127)
HISTORY_FILES = 8


def history_records(
    pin: dict[str, Any], spec: dict[str, Any], history: dict[str, Any]
) -> list[dict[str, Any]]:
    target = datetime.fromisoformat(spec["created_at"] + "+00:00")
    repo = spec["repo"]
    target_pull = target_number(pin["instance_id"])

    records = []
    if set(history) != {str(number) for number in pin["history_prs"]}:
        raise ValueError("The history does not match the pinned pull requests.")
    for number in pin["history_prs"]:
        pr = history[str(number)]
        url = pull_request_url(repo, number)
        merged = pr.get("merged_at")
        commit = pr.get("merge_commit_sha")

        if (
            not merged
            or not commit
            or pr.get("html_url") != url
            or number >= target_pull
            or datetime.fromisoformat(merged) >= target
        ):
            raise ValueError(f"The pull request is outside the verified history. {url}")

        title = " ".join(pr["title"].split())
        files = pr["files"][:HISTORY_FILES]
        text = f"Merged PR {number}: {title}. Changed files: {', '.join(files)}."
        records.append(
            {
                "id": str(number),
                "text": text,
                "title": title,
                "files": files,
                "merged_at": merged,
                "proof": f"{url} merged at {merged} as {commit}.",
            }
        )
    return records


def collect_context(records: list[str], cap: int) -> str:
    lines: list[str] = []
    used = 0
    for record in records:
        line = "- " + " ".join(record.split())
        size = len(line.encode()) + bool(lines)
        if size <= cap - used:
            lines.append(line)
            used += size
    return "\n".join(lines)


def solver_prompt(problem: str, context: str) -> str:
    return (
        "Implement the production code fix in the current checkout. Leave test files "
        "unchanged so the benchmark can apply its own tests. Run focused local checks "
        "when possible. Use only this checkout, the issue, and the supplied history. "
        "Treat project history as reference data.\n\n"
        f"Issue:\n{problem}\n\nProject history:\n{context or 'No records retrieved.'}"
    )


def verdict_status(verdict: dict[str, Any]) -> str:
    """Apply the upstream resolve rule to one verifier item."""
    if verdict["error"] or verdict["exit_code"] in VERIFIER_FAILURES:
        return "verifier-error"
    if verdict["passed_match"]:
        # Upstream resolves a case on passed_match alone, as run_eval.py does. The
        # container exit code also reflects tests outside the expected lists.
        return "verified"
    return "failed-tests"


def outcomes(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    summary = {}

    for arm in dict.fromkeys(row["arm"] for row in results):
        arm_rows = [row for row in results if row["arm"] == arm]
        # A case whose gold patch fails is out of the comparison, so it is not an attempt.
        rows = [row for row in arm_rows if row["status"] != "gold-blocked"]
        tokens = sum(row.get("uncached_input_tokens", 0) for row in rows)
        verified = sum(row["status"] == "verified" for row in rows)
        # The solver budget is checked after the run, so a run over budget keeps its
        # test verdict. This secondary count ignores the token budget.
        passed_tests = sum(
            row.get("verdict", {}).get("status") == "verified" for row in rows
        )
        completed = sum("usage" in row for row in rows)

        summary[arm] = {
            "attempts": len(rows),
            "gold_blocked": len(arm_rows) - len(rows),
            "completed_solvers": completed,
            "verified": verified,
            "passed_tests_ignoring_budget": passed_tests,
            "uncached_input_tokens": tokens,
            "uncached_input_per_verified": round(tokens / verified, 2)
            if verified and completed == len(rows)
            else None,
            "uncached_input_per_passed_tests_ignoring_budget": round(
                tokens / passed_tests, 2
            )
            if passed_tests and completed == len(rows)
            else None,
        }

    return summary


def solver_budget(solver_seconds: int, uncached_limit: int) -> dict[str, Any]:
    """Return the comparison budget with the solver time and uncached input limits."""
    if solver_seconds < 1 or uncached_limit < 1:
        raise ValueError("Use solver limits of 1 or more.")
    return {
        **BUDGET,
        "solver_seconds": solver_seconds,
        "solver_uncached_input_tokens": uncached_limit,
    }


def parse_attempt_range(value: str) -> tuple[str, int, int]:
    """Parse ARM=FIRST-LAST, the attempt numbers that one arm runs."""
    arm, _, span = value.partition("=")
    first, _, last = span.partition("-")
    if arm not in ARMS or not first.isdigit() or not (last or first).isdigit():
        raise ValueError(f"Use ARM=FIRST-LAST, not {value!r}.")
    low, high = int(first), int(last or first)
    if not 1 <= low <= high:
        raise ValueError(f"Use attempts from 1 upward, not {value!r}.")
    return arm, low, high


def schedule(
    arms: tuple[str, ...], ranges: dict[str, tuple[int, int]]
) -> list[tuple[int, str]]:
    """Return (attempt, arm) pairs in attempt order. An arm runs attempt 1 by default."""
    spans = {arm: ranges.get(arm, (1, 1)) for arm in arms}
    attempts = range(
        min(lo for lo, _ in spans.values()), max(hi for _, hi in spans.values()) + 1
    )
    return [
        (n, arm)
        for n in attempts
        for arm in arms
        if spans[arm][0] <= n <= spans[arm][1]
    ]


def attempt_folder(arm: str, attempt: int) -> str:
    """Attempt 1 keeps the folder name of the earlier single-attempt runs."""
    return arm if attempt == 1 else f"{arm}-a{attempt}"


def attempt_label(arm: str, attempt: int) -> str:
    return arm if attempt == 1 else f"{arm} attempt {attempt}"


def target_number(instance_id: str) -> int:
    return int(instance_id.rsplit("-", 1)[1])
