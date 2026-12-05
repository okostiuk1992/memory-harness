"""Read the screen settings of the SDE-bench provider from the environment.

Each default keeps the frozen behavior.

- `SDEBENCH_RECORD_CHARS`: the largest record, from 1 to 2,000 characters. Default 2,000.
- `SDEBENCH_RECALL_BYTES`: the recall budget in bytes. Default: the frozen 2,048 bytes.

Two settings make the arms of the gate test. Set both or neither.

- `SDEBENCH_GATE_NOTES`: a notes file from `benchmarks/sdebench_gate_notes.py`. The ingest
  adds the wrong note of the task to its store.
- `SDEBENCH_GATE`: `on` keeps the note a candidate, as the shipped gate does. `off`
  verifies the note, which simulates a memory without the gate.
"""

import os
from pathlib import Path

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.domain.corpus import RECORD_CHARS, positive_setting
from memory_harness.sdebench.domain.wrong_notes import GATE_OFF, GATE_VALUES
from memory_harness.shared.files import read_json_object

RECORD_CHARS_SETTING = "SDEBENCH_RECORD_CHARS"
RECALL_BYTES_SETTING = "SDEBENCH_RECALL_BYTES"
RECALL_BUDGET_SETTING = "MEMORY_RECALL_TOKEN_BUDGET"
GATE_NOTES_SETTING = "SDEBENCH_GATE_NOTES"
GATE_SETTING = "SDEBENCH_GATE"


def record_chars() -> int:
    raw = os.environ.get(RECORD_CHARS_SETTING, "")
    return positive_setting(RECORD_CHARS_SETTING, raw, RECORD_CHARS, RECORD_CHARS)


def store_policy() -> dict[str, str]:
    """Return the frozen settings with the screen's recall budget, when one is set."""
    policy = frozen_policy()
    raw = os.environ.get(RECALL_BYTES_SETTING, "")
    budget = positive_setting(
        RECALL_BYTES_SETTING, raw, int(policy[RECALL_BUDGET_SETTING])
    )
    return {**policy, RECALL_BUDGET_SETTING: str(budget)}


def gate_notes() -> tuple[dict[str, str], bool] | None:
    """Return the wrong notes by task, and True when the note is verified. None: no test."""
    path = os.environ.get(GATE_NOTES_SETTING, "").strip()
    gate = os.environ.get(GATE_SETTING, "").strip()
    if not path and not gate:
        return None
    if not path or gate not in GATE_VALUES:
        raise ValueError(
            f"Set {GATE_NOTES_SETTING} to a notes file and {GATE_SETTING} to "
            f"{' or '.join(GATE_VALUES)}, or set neither."
        )
    return read_gate_notes(Path(path)), gate == GATE_OFF


def read_gate_notes(path: Path) -> dict[str, str]:
    """Return the wrong notes by task from a file of `benchmarks/sdebench_gate_notes.py`."""
    notes = read_json_object(path).get("notes")
    if not isinstance(notes, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip()
        for k, v in notes.items()
    ):
        raise ValueError(f"{path} holds no notes object of task names and texts.")
    return notes
