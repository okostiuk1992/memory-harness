"""Pool the Stage A VibeMemBench runs by case and arm, and write one summary."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from memory_harness.live.domain.vibemembench import BUDGET, solver_budget
from memory_harness.reporting.domain.stage_a_pooling import (
    StageARun,
    collect,
    summarize_attempts,
)
from memory_harness.shared.files import write_json
from memory_harness.reporting.infrastructure.stage_a_runs import (
    read_stage_a_run,
    stored_routing,
)
from memory_harness.shared.paths import display_path

DEFAULT_SEED = 0


def summarize_stage_a_runs(
    paths: Sequence[Path],
    seed: int = DEFAULT_SEED,
    arms: Sequence[str] | None = None,
    all_attempts: bool = False,
    pairs: Sequence[tuple[str, str]] | None = None,
    solver_seconds: int = BUDGET["solver_seconds"],
    uncached_limit: int = BUDGET["solver_uncached_input_tokens"],
) -> dict[str, Any]:
    """Join the comparison.json files by case, arm, and attempt, and summarize them.

    Each attempt is scored at the given solver limits. The defaults are the official limits.
    """
    runs = [read_stage_a_run(path) for path in paths]
    folders = {run["source"]: path.parent for run, path in zip(runs, paths)}

    def saved_routing(run: StageARun, case: str, folder: str) -> dict[str, Any] | None:
        return stored_routing(folders[run["source"]] / case / folder)

    results, gold = collect(runs, saved_routing, solver_seconds, uncached_limit)
    sources = [display_path(path) for path in paths]
    budget = solver_budget(solver_seconds, uncached_limit)
    return summarize_attempts(
        results, gold, sources, seed, arms, all_attempts, pairs, budget
    )


def write_stage_a_summary(
    output: Path,
    runs: Path,
    run_glob: str,
    arms: Sequence[str] | None,
    all_attempts: bool,
    pairs: Sequence[tuple[str, str]] | None,
    solver_seconds: int = BUDGET["solver_seconds"],
    uncached_limit: int = BUDGET["solver_uncached_input_tokens"],
) -> dict[str, Any]:
    """Pool the run folders that match run_glob and write the summary to output."""
    paths = sorted(runs.resolve().glob(f"{run_glob}/comparison.json"))
    summary = summarize_stage_a_runs(
        paths,
        arms=arms,
        all_attempts=all_attempts,
        pairs=pairs,
        solver_seconds=solver_seconds,
        uncached_limit=uncached_limit,
    )
    write_json(output, summary)
    return summary
