"""Compare memory systems with local Codex on the pinned public VibeMemBench cases."""

import subprocess
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urlsplit

from memory_harness.live.domain.vibemembench import (
    BUDGET,
    MARGIN_ARMS,
    TIMEOUT_ERROR,
    UPSTREAM_REVISION,
    attempt_folder,
    attempt_label,
    collect_context,
    limited_row,
    outcomes,
    schedule,
    within_run_limits,
)
from memory_harness.live.infrastructure.checkouts import (
    docker_image_id,
    is_clean_checkout,
)
from memory_harness.live.infrastructure.codex_tasks import MODEL
from memory_harness.live.infrastructure.frozen_config import (
    frozen_policy,
    margin_policy,
    read_frozen_config,
)
from memory_harness.live.infrastructure.hindsight import (
    hindsight_bank_usage,
    hindsight_recall,
)
from memory_harness.shared.files import read_json, replace_json
from memory_harness.live.infrastructure.learned_recall import learned_recall
from memory_harness.live.infrastructure.solver import solve
from memory_harness.live.infrastructure.verifier import score, stage_verifier

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
# Each failure of an arm that keeps the run going. The row records its message.
ARM_FAILURES = (
    OSError,
    ValueError,
    KeyError,
    RuntimeError,
    subprocess.SubprocessError,
)


@dataclass(frozen=True)
class ComparisonSettings:
    output: Path
    prepared: Path
    bases: Path
    upstream: Path
    hindsight_url: str
    hindsight_version: str | None
    manifest: Path
    arms: tuple[str, ...]
    jobs: int
    attempts: dict[str, tuple[int, int]]
    budget: dict[str, Any]


def check_settings(settings: ComparisonSettings, endpoint: str) -> None:
    if "hindsight" in settings.arms:
        url = urlsplit(endpoint)
        if url.scheme != "http" or url.hostname not in LOOPBACK_HOSTS:
            raise ValueError("Use a loopback HTTP endpoint for Hindsight.")
        if not settings.hindsight_version:
            raise ValueError("Name the Hindsight version for the hindsight arm.")

    unknown = sorted(set(settings.attempts) - set(settings.arms))
    if unknown:
        raise ValueError(f"Name these arms in --arms too: {', '.join(unknown)}.")


def official_outcomes(
    results: list[dict[str, Any]], budget: dict[str, Any]
) -> dict[str, dict[str, Any]] | None:
    """Score the results at the official limits. A run with lower limits cannot show them."""
    seconds = BUDGET["solver_seconds"]
    tokens = BUDGET["solver_uncached_input_tokens"]
    if not within_run_limits(budget, seconds, tokens):
        return None
    return outcomes([limited_row(row, seconds, tokens) for row in results])


def run_vibemembench_comparison(
    settings: ComparisonSettings, progress: Callable[[str], None]
) -> None:
    """Run every case with every arm and keep output/comparison.json current."""
    arms = settings.arms
    endpoint = settings.hindsight_url.rstrip("/")
    ranges = settings.attempts
    check_settings(settings, endpoint)

    frozen = frozen_policy() if "frozen" in arms else None
    # The settings of each MemConstruct arm. The report records them.
    policies = {
        **({"frozen": frozen} if frozen else {}),
        **{arm: margin_policy(MARGIN_ARMS[arm]) for arm in arms if arm in MARGIN_ARMS},
    }
    manifest = read_json(settings.manifest)

    settings.output.mkdir(parents=True)
    verifier_dir = settings.output / "verifier"
    stage_verifier(settings.upstream, verifier_dir)

    report: dict[str, Any] = {
        "arms": list(arms),
        "attempts": {arm: list(ranges.get(arm, (1, 1))) for arm in arms},
        "frozen": read_frozen_config() if policies else None,
        # Earlier runs could name generated catalogs and a notes package.
        "catalogs": None,
        "package": None,
        "id": uuid.uuid4().hex[:10],
        "dataset": manifest,
        "budget": settings.budget,
        "model": MODEL,
        "hindsight": settings.hindsight_version,
        "policy": frozen,
        # Runs before this field had only the policy of the frozen arm.
        "arm_policies": policies,
        "upstream_revision": UPSTREAM_REVISION,
        "parallel_cases": settings.jobs,
        # Runs before this field used the user's CODEX_HOME and global instructions.
        "solver_home": "isolated",
        "gold": {},
        # The model usage of each Hindsight bank, by case. Earlier runs did not record it.
        "hindsight_usage": {},
        "results": [],
    }

    report_lock = Lock()

    def write_report() -> None:
        report["summary"] = outcomes(report["results"])
        report["summary_at_official_limits"] = official_outcomes(
            report["results"], settings.budget
        )
        replace_json(settings.output / "comparison.json", report)

    def add_row(row: dict[str, Any]) -> None:
        with report_lock:
            report["results"].append(row)
            write_report()

    def hindsight_bank(index: int) -> str:
        # All attempts of a case share one bank, so only the first attempt extracts.
        return f"vmb-{report['id']}-{index}"

    def record_hindsight_usage(name: str, index: int) -> None:
        """Record the model usage of the case's bank. A failure is recorded, not hidden."""
        try:
            usage: dict[str, Any] = dict(
                hindsight_bank_usage(endpoint, hindsight_bank(index))
            )
        except ARM_FAILURES as exc:
            usage = {"error": str(exc)}
        with report_lock:
            report["hindsight_usage"][name] = usage
            write_report()
        progress(
            f"{name} hindsight usage: {usage.get('total_tokens', usage.get('error'))}"
        )

    def run_case(index: int, pin: dict[str, Any]) -> None:
        name = pin["instance_id"]
        data = read_json(settings.prepared / f"{name}.json")
        spec, history = data["spec"], data["history"]
        base = settings.bases / name

        if spec["instance_id"] != name or spec["base_commit"] != pin["base_commit"]:
            raise ValueError(f"The prepared data differs from the manifest. {name}")
        if not is_clean_checkout(base, pin["base_commit"]):
            raise ValueError(
                f"The base checkout does not match the pinned clean commit. {name}"
            )

        image = docker_image_id(spec["image_name"])
        spec = {**spec, "image_name": image}

        folder = settings.output / name
        folder.mkdir()
        gold = score(
            verifier_dir / "eval.py", spec, spec["patch"], folder / "gold", gold=True
        )

        with report_lock:
            report["gold"][name] = {**gold, "image": image, "history": history}
            write_report()
        progress(f"{name} gold: {gold['status']}")

        order = arms[:: 1 if index % 2 == 0 else -1]
        for attempt, arm in schedule(order, ranges):
            cell = folder / attempt_folder(arm, attempt)
            cell.mkdir()
            row = {
                "case": name,
                "arm": arm,
                "attempt": attempt,
                "status": "gold-blocked",
            }

            if gold["status"] != "verified":
                add_row(row)
                continue
            query = spec["problem_statement"]
            if not query.strip():
                raise ValueError(f"The prepared case has no problem statement. {name}")

            try:
                run_arm(row, arm, cell, base, spec, history, query, index)
            except subprocess.TimeoutExpired:
                row.update(
                    status="solver-timeout",
                    error=TIMEOUT_ERROR,
                )
            except ARM_FAILURES as exc:
                row["error"] = str(exc)

            add_row(row)
            progress(f"{name} {attempt_label(arm, attempt)}: {row['status']}")

        if "hindsight" in arms and gold["status"] == "verified":
            record_hindsight_usage(name, index)

    def run_arm(
        row: dict[str, Any],
        arm: str,
        cell: Path,
        base: Path,
        spec: dict[str, Any],
        history: list[dict[str, Any]],
        query: str,
        index: int,
    ) -> None:
        """Recall with one arm, solve, and grade. Update the row as each step starts."""
        row["status"] = "memory-error"
        cap = settings.budget["memory_utf8_bytes"]

        if arm in policies:
            memory = learned_recall(base, cell / "store", history, query, policies[arm])
        elif arm == "off":
            memory = {"records": [], "prepare_seconds": 0, "recall_seconds": 0}
        else:
            bank = hindsight_bank(index)
            timestamp = datetime.fromisoformat(spec["created_at"] + "+00:00")
            memory = hindsight_recall(
                endpoint, bank, history, query, timestamp.isoformat()
            )

        context = collect_context(memory["records"], cap)
        row.update(
            memory=memory,
            memory_utf8_bytes=len(context.encode()),
            target_lookups=1,
        )
        (cell / "context.txt").write_text(context)

        row["status"] = "solver-error"
        row.update(solve(base, cell, query, context, settings.budget))
        patch = (cell / "prediction.diff").read_text()
        if not patch.strip():
            row["status"] = "empty-patch"
        else:
            row["status"] = "verifier-error"
            verdict = score(
                verifier_dir / "eval.py",
                spec,
                patch,
                cell / "grade",
                gold=False,
            )
            row.update(verdict=verdict, status=verdict["status"])

        if row["budget_exceeded"]:
            row["status"] = "budget-exceeded"

    with ThreadPoolExecutor(max_workers=settings.jobs) as pool:
        jobs = [
            pool.submit(run_case, index, pin)
            for index, pin in enumerate(manifest["cases"])
        ]
        for job in jobs:
            job.result()

    case_order = {
        pin["instance_id"]: index for index, pin in enumerate(manifest["cases"])
    }
    report["results"].sort(
        key=lambda row: (case_order[row["case"]], row["arm"], row.get("attempt", 1))
    )
    write_report()
