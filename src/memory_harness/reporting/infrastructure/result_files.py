"""Read the JSON result files of earlier runs, and write report files."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def read_json_object(path: Path) -> dict[str, Any]:
    """Read a JSON file that must hold one object."""
    data = read_json(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object.")
    return data


def write_report(
    path: Path, report: Mapping[str, Any], create_parents: bool = False
) -> None:
    """Write a report as indented JSON with a final line break."""
    if create_parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
