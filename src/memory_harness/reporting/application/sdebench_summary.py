"""Pool the sde-bench runs by task, arm, and attempt, and write one summary."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.sdebench_pooling import (
    collect,
    summarize_attempts,
)
from memory_harness.reporting.infrastructure.sdebench_runs import (
    read_sdebench_run,
    result_files,
)
from memory_harness.shared.files import write_json

DEFAULT_SEED = 0


def summarize_sdebench_runs(
    paths: Sequence[Path],
    seed: int = DEFAULT_SEED,
    arms: Sequence[str] | None = None,
    pairs: Sequence[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Join the runner result files by task, arm, and attempt, and summarize them."""
    if not paths:
        raise ValueError("No sde-bench result files match.")
    runs = [read_sdebench_run(path) for path in paths]
    results, sources, retries = collect(runs)
    return summarize_attempts(
        results,
        sources,
        [run["source"] for run in runs],
        [run["model"] for run in runs],
        seed,
        arms,
        pairs,
        retries,
    )


def write_sdebench_summary(
    output: Path,
    runs: Path,
    run_glob: str,
    arms: Sequence[str] | None,
    pairs: Sequence[tuple[str, str]] | None,
) -> dict[str, Any]:
    """Pool the run folders that match run_glob and write the summary to output."""
    summary = summarize_sdebench_runs(
        result_files(runs, run_glob), arms=arms, pairs=pairs
    )
    write_json(output, summary)
    return summary
