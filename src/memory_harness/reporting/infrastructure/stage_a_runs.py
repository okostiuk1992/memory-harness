"""Read saved VibeMemBench comparisons and the stores that their frozen arms kept."""

import sqlite3
from pathlib import Path
from typing import Any

from memory_harness.live.infrastructure.store_routing import routing
from memory_harness.reporting.domain.stage_a_pooling import StageARun
from memory_harness.reporting.infrastructure.result_files import read_json_object
from memory_harness.shared.paths import display_path

STORE_GLOB = "store/*/store.sqlite3"


def read_stage_a_run(path: Path) -> StageARun:
    """Read one comparison.json. Its run folder is the source of each row."""
    data = read_json_object(path)
    return {
        "source": display_path(path.parent),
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
