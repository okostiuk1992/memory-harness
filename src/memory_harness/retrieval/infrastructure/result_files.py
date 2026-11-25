"""Read and write the JSON files of the retrieval evaluations."""

import json
from pathlib import Path
from typing import Any


def read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path} does not hold a JSON object.")
    return value


def write_json(path: Path, value: object) -> None:
    """Write the value with an indent of 2 and a final newline."""
    path.write_text(json.dumps(value, indent=2) + "\n")


def screen_report(models: Path) -> dict[str, Any]:
    """Read the retrieval screen with per-query cases from a model screen folder."""
    return read_json_object(models / "retrieval-screen.json")


def top3_path(models: Path, embedder: str) -> Path:
    return models / f"retrieval-{embedder}-top3.json"


def top3_deliveries(path: Path) -> dict[str, list[int]]:
    """Read the top-3 record IDs of one embedder for each query."""
    delivered = read_json_object(path)["delivered"]
    if not isinstance(delivered, dict):
        raise ValueError(f"{path} has no delivered object.")
    return delivered
