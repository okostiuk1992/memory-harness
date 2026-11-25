"""Replay the live suites without Codex and record the first deliveries of the frozen configuration.

Each suite runs its own suite function with the seeded rules, worktrees, and case order.
The replayed task does what codex.task does before Codex starts: Store.start and the
initial recall. It then returns zero usage. Each independent check counts as passed, as in
the earlier live runs, so the learned first lookup sees the same outcomes.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from memory_harness.live.application.followup_suite import run_followup_suite
from memory_harness.live.application.heldout_suite import run_heldout_suite
from memory_harness.live.infrastructure.codex_tasks import RunTask
from memory_harness.retrieval.domain.deliveries import (
    PRESET,
    DeliveredCase,
    cases_with_records,
)
from memory_harness.retrieval.infrastructure.delivery_replay import (
    replay,
    suite_memory_state,
)
from memory_harness.shared.files import write_json


class SuiteRun(Protocol):
    """Run one live suite: the shared signature of the follow-up and held-out suites."""

    def __call__(
        self,
        root: Path,
        suite: str,
        *,
        progress: Callable[[str], None],
        run_task: RunTask = ...,
        codex_version: Callable[[], str] = ...,
        check_oracle: Callable[[Path, str], bool] = ...,
    ) -> None: ...


# print uses the held-out suite. The other suites use the follow-up suite.
SUITES: dict[str, SuiteRun] = {
    "print": run_heldout_suite,
    "dispatch": run_followup_suite,
    "library": run_followup_suite,
    "transfer": run_followup_suite,
}
# The replay starts no Codex, so the report names no Codex version.
NO_CODEX_VERSION = ""


def no_codex_version() -> str:
    return NO_CODEX_VERSION


def check_counts_as_passed(cwd: Path, source: str) -> bool:
    """Count each independent check as passed, as the earlier live runs did."""
    return True


def deliveries(
    root: Path, suite: str, progress: Callable[[str], None]
) -> list[DeliveredCase]:
    """Replay one suite under root and return the first delivery of each case."""
    run_suite = SUITES[suite]
    cases: list[DeliveredCase] = []
    folder = root / suite / PRESET
    with suite_memory_state(folder / "state"):
        run_suite(
            folder,
            suite,
            progress=progress,
            run_task=replay(cases),
            codex_version=no_codex_version,
            check_oracle=check_counts_as_passed,
        )
    return cases


def replay_live_deliveries(
    output: Path,
    suites: list[str],
    progress: Callable[[str], None],
    suite_done: Callable[[str, int, int], None],
) -> dict[str, Any]:
    """Replay each suite into a new output folder and write output/summary.json.

    suite_done receives the suite, the cases with records, and all cases.
    """
    root = output.resolve()
    root.mkdir(parents=True, exist_ok=False)

    # The report keeps the format of earlier multi-preset replays.
    report: dict[str, Any] = {"presets": [PRESET], "suites": {}}
    for suite in suites:
        runs = {PRESET: deliveries(root, suite, progress)}
        report["suites"][suite] = {"deliveries": runs, "pairs": {}}
        suite_done(suite, cases_with_records(runs[PRESET]), len(runs[PRESET]))

    write_json(root / "summary.json", report)
    return report
