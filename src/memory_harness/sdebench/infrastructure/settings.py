"""Read the screen settings of the SDE-bench provider from the environment.

Each default keeps the frozen behavior.

- `SDEBENCH_RECORD_CHARS`: the largest record, from 1 to 2,000 characters. Default 2,000.
- `SDEBENCH_RECALL_BYTES`: the recall budget in bytes. Default: the frozen 2,048 bytes.
- `SDEBENCH_EXPAND_SOURCE_BYTES`: the prototype arm. After the lookup, add the other parts of
  each delivered document, within this many bytes in all. Default: no expansion.
- `SDEBENCH_LINK_SOURCE`: the linked prototype arm. Set it to 1 to also add the document that
  continues the first delivered document. It needs `SDEBENCH_EXPAND_SOURCE_BYTES`. Default: off.
"""

import os

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.domain.corpus import RECORD_CHARS, positive_setting

RECORD_CHARS_SETTING = "SDEBENCH_RECORD_CHARS"
RECALL_BYTES_SETTING = "SDEBENCH_RECALL_BYTES"
RECALL_BUDGET_SETTING = "MEMORY_RECALL_TOKEN_BUDGET"
EXPAND_SOURCE_SETTING = "SDEBENCH_EXPAND_SOURCE_BYTES"
LINK_SOURCE_SETTING = "SDEBENCH_LINK_SOURCE"
LINK_ON = "1"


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


def expand_source_bytes() -> int | None:
    """Return the budget of the expanded prototype arm, or None for the frozen arm."""
    raw = os.environ.get(EXPAND_SOURCE_SETTING, "")
    if not raw.strip():
        return None
    return positive_setting(EXPAND_SOURCE_SETTING, raw, 1)


def link_source() -> bool:
    """Return True for the linked prototype arm."""
    raw = os.environ.get(LINK_SOURCE_SETTING, "").strip()
    if not raw:
        return False
    if raw != LINK_ON:
        raise ValueError(f"{LINK_SOURCE_SETTING} must be {LINK_ON} or empty.")
    if expand_source_bytes() is None:
        raise ValueError(f"{LINK_SOURCE_SETTING} needs {EXPAND_SOURCE_SETTING}.")
    return True
