"""Load and save the tracked leaderboard ledger."""

import json
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.leaderboard import new_ledger, sort_entries
from memory_harness.shared.paths import REPOSITORY_ROOT

LEDGER = REPOSITORY_ROOT / "results/leaderboard.json"


def load_ledger(path: Path = LEDGER) -> dict[str, Any]:
    """Read the ledger. Start a new ledger when the file does not exist."""
    if not path.exists():
        return new_ledger()
    ledger = json.loads(path.read_text())
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), list):
        raise ValueError(f"{path} is not a leaderboard ledger.")
    return ledger


def save_ledger(ledger: dict[str, Any], path: Path = LEDGER) -> None:
    """Sort the entries and replace the ledger file in one rename."""
    sort_entries(ledger)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(ledger, indent=2) + "\n")
    temporary.replace(path)
