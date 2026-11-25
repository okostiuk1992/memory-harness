"""Read per-trial rows from live run reports and coding task lists."""

import json
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.bootstrap import Trial

SUITE_KEYS = ("suite", "stream")


def suite_of(path: Path, data: Any) -> str:
    """Find the suite or stream. Suites reuse task names, so a task name alone is ambiguous."""
    sources = [data] if isinstance(data, dict) else []
    manifest = Path(path).with_name("manifest.json")
    if manifest.exists() and manifest != Path(path):
        sources.append(json.loads(manifest.read_text()))
    for source in sources:
        for key in SUITE_KEYS:
            if isinstance(source.get(key), str) and source[key]:
                return str(source[key])
    raise ValueError(
        f"{path} names no suite. Add a suite field or a manifest.json with a suite or stream."
    )


def load_rows(path: Path) -> list[Trial]:
    """Read trial rows from a report.json file or from a coding tasks.json list."""
    data = json.loads(Path(path).read_text())
    rows = data if isinstance(data, list) else data.get("cases", data.get("trials"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path} contains no trial rows.")
    suite = suite_of(path, data)

    trials: list[Trial] = []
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
