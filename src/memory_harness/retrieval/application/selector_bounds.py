"""Bound what a judge of applicability can add to an arm, from stored screen results."""

from pathlib import Path
from typing import Any

from memory_harness.retrieval.domain.selector_bounds import bounds
from memory_harness.retrieval.infrastructure.result_files import (
    screen_report,
    top3_deliveries,
    top3_path,
)
from memory_harness.shared.files import write_json
from memory_harness.shared.paths import REPOSITORY_ROOT

DEFAULT_MODELS = REPOSITORY_ROOT / "runs/screen/models"


class MissingScreenInput(Exception):
    """The model screen folder lacks a file or the cases that the bounds need."""


def source_text(models: Path) -> str:
    """Name the model screen folder relative to the repository when it is inside."""
    resolved = models.resolve()
    if resolved.is_relative_to(REPOSITORY_ROOT):
        return str(resolved.relative_to(REPOSITORY_ROOT))
    return str(models)


def bound_selectors(
    output: Path, models: Path, arm: str, embedders: list[str]
) -> dict[str, Any]:
    """Write the failures and bounds of the arm for each split to output. Return them."""
    screen = screen_report(models)
    if arm not in screen["cases"]:
        raise MissingScreenInput(
            f"The screen in {models} has no per-query cases for {arm}."
        )

    top3 = {}
    for name in embedders:
        path = top3_path(models, name)
        if not path.is_file():
            raise MissingScreenInput(f"No top-3 deliveries for {name}: {path}")
        top3[name] = top3_deliveries(path)

    cases = screen["cases"][arm]
    report = {
        "arm": arm,
        "fixture_sha256": screen["protocol"]["fixture_sha256"],
        "source": source_text(models),
        "splits": {
            split: bounds([c for c in cases if c["split"] == split], top3)
            for split in sorted({c["split"] for c in cases})
        },
    }

    write_json(output, report)
    return report
