"""Read saved VibeMemBench comparisons and the stores that their frozen arms kept."""

import sqlite3
from pathlib import Path
from typing import Any

from memory_harness.live.infrastructure.store_routing import routing
from memory_harness.reporting.domain.stage_a_pooling import StageARun
from memory_harness.shared.files import read_json_object
from memory_harness.shared.paths import display_path

STORE_GLOB = "store/*/store.sqlite3"


def read_stage_a_run(path: Path) -> StageARun:
    """Read one comparison.json. Its run folder is the source of each row."""
    data = read_json_object(path)
    budget = data.get("budget")
    if not isinstance(budget, dict) or not isinstance(
        budget.get("solver_seconds"), int
    ):
        raise ValueError(f"{path} has no solver time limit in its budget.")
    if not isinstance(budget.get("solver_uncached_input_tokens"), int | None):
        raise ValueError(f"{path} has an invalid uncached input limit in its budget.")
    return {
        "source": display_path(path.parent),
        "budget": budget,
        "gold": data["gold"],
        "results": data["results"],
    }


def stored_routing(folder: Path) -> dict[str, Any] | None:
    """Read the routing of the target query from a saved store. Early runs did not record it."""
    found = sorted(folder.glob(STORE_GLOB))
    if not found:
        return None
    with sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True) as db:
        return dict(routing(db))
