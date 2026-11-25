"""Find the paired live comparisons in the runs folder and read their reports."""

import json
from pathlib import Path
from typing import Any

# VibeMemBench runs also write comparison.json, but they compare memory systems.
EXTERNAL_RUN_MARK = "vibemembench"
ROUND_GLOB = "r*-fixed-*"


def preset_comparisons(runs: Path) -> dict[tuple[str, str], list[Path]]:
    """Group the run folders of paired live comparisons by (baseline, candidate) preset."""
    groups: dict[tuple[str, str], list[Path]] = {}
    for path in sorted(runs.glob("*/comparison.json")):
        data = json.loads(path.read_text())
        if "presets" not in data or EXTERNAL_RUN_MARK in path.parent.name:
            continue
        pair = (data["presets"]["before"], data["presets"]["after"])
        groups.setdefault(pair, []).append(path.parent)
    return groups


def round_folders(folders: list[Path]) -> list[Path]:
    return sorted(r for f in folders for r in f.glob(ROUND_GLOB) if r.is_dir())


def report_cases(report: Path) -> list[dict[str, Any]]:
    cases = json.loads(report.read_text())["cases"]
    if not isinstance(cases, list):
        raise ValueError(f"{report} has no list of cases.")
    return cases
