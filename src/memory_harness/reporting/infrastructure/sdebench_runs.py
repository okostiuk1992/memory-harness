"""Read the result files that the sde-bench runner writes in coding mode."""

import re
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.sdebench_pooling import (
    SOURCE_GROUPS,
    SdeAttempt,
    SdeRow,
    SdeRun,
)
from memory_harness.shared.files import read_json_object
from memory_harness.shared.paths import display_path

# A run name holds its attempt number, for example t2-a1-vanilla.
ATTEMPT_PATTERN = re.compile(r"(?:^|-)a([1-9][0-9]*)(?:-|$)")
# A run name that ends with this suffix repeats failed attempts, for example
# c2-a2-project-memory-retry.
RETRY_SUFFIX = "-retry"
RESULT_GLOB = "coding/*.json"


def whole_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def token_counts(path: Path, task: str, tokens: Any) -> tuple[int, int]:
    """Return the uncached input and the output tokens of one graded row."""
    if not isinstance(tokens, dict) or not all(
        whole_number(tokens.get(k)) for k in ("input", "cache_read", "output")
    ):
        raise ValueError(f"{path} has no token counts for {task}.")
    uncached: int = tokens["input"] - tokens["cache_read"]
    if uncached < 0:
        raise ValueError(f"{path} reads more cached than input tokens for {task}.")
    output: int = tokens["output"]
    return uncached, output


def read_attempt(path: Path, row: Any, attempt: int) -> SdeRow:
    """Check one task row. A row without a correction count failed before grading."""
    if not isinstance(row, dict):
        raise ValueError(f"{path} has a row that is not an object.")
    task = row.get("query_id")
    meta = row.get("meta")
    if not isinstance(task, str) or not isinstance(meta, dict):
        raise ValueError(f"{path} has a row without a query_id or meta.")
    source = meta.get("source")
    if source not in SOURCE_GROUPS:
        raise ValueError(f"{path} gives {task} an unknown decision source {source!r}.")
    if not isinstance(meta.get("solved"), bool):
        raise ValueError(f"{path} has no solved flag for {task}.")

    count = meta.get("interventions")
    if count is not None and not whole_number(count):
        raise ValueError(f"{path} has an invalid correction count for {task}.")
    uncached: int | None = None
    output: int | None = None
    if count is not None:
        uncached, output = token_counts(path, task, meta.get("tokens"))
    wall = meta.get("wall_s")
    if wall is not None and not isinstance(wall, int | float):
        raise ValueError(f"{path} has an invalid wall_s for {task}.")

    result: SdeAttempt = {
        "attempt": attempt,
        "solved": meta["solved"],
        "corrections": count,
        "capped": meta.get("capped") is True,
        "uncached_input_tokens": uncached,
        "output_tokens": output,
        "seconds": float(wall) if wall is not None else None,
        "error": None
        if count is not None
        else str(meta.get("final_pytest") or "")[-400:],
        "source": display_path(path),
    }
    return {"task": task, "decision_source": source, "attempt": result}


def read_sdebench_run(path: Path) -> SdeRun:
    """Read one result file. Its run name gives the attempt number."""
    data = read_json_object(path)
    if data.get("dataset") != "sdebench" or data.get("mode") != "coding":
        raise ValueError(f"{path} is not an sde-bench coding result.")
    arm, name, rows = (
        data.get("memory_provider"),
        data.get("run_name"),
        data.get("results"),
    )
    if (
        not isinstance(arm, str)
        or not isinstance(name, str)
        or not isinstance(rows, list)
    ):
        raise ValueError(f"{path} has no memory_provider, run_name, or results.")
    match = ATTEMPT_PATTERN.search(name)
    if match is None:
        raise ValueError(f"The run name {name!r} of {path} has no attempt, such as a1.")
    attempt = int(match.group(1))

    return {
        "source": display_path(path),
        "arm": arm,
        "attempt": attempt,
        "model": str(data.get("answer_llm")),
        "retry": name.endswith(RETRY_SUFFIX),
        "rows": [read_attempt(path, row, attempt) for row in rows],
    }


def result_files(runs: Path, run_glob: str) -> list[Path]:
    """Return the result files of the run folders that match run_glob."""
    return sorted(runs.resolve().glob(f"{run_glob}/{RESULT_GLOB}"))
