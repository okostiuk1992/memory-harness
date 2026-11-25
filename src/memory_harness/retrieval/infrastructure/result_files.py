"""Read the model screen files that the selector bounds use."""

from pathlib import Path
from typing import Any

from memory_harness.shared.files import read_json_object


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
