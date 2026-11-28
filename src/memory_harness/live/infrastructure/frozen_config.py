"""Read the frozen configuration that ships with MemConstruct."""

import json
from pathlib import Path
from typing import Any

import mem_construct

# The import fails on a MemConstruct version without the experiment setting. A margin arm
# then cannot run as the frozen first lookup by mistake.
from mem_construct.workspace.infrastructure.settings import FIRST_LOOKUP_MARGIN_SETTING

FROZEN_CONFIG = Path(mem_construct.__file__).parent / "frozen-config.json"


def read_frozen_config() -> dict[str, Any]:
    config = json.loads(FROZEN_CONFIG.read_text())
    if not isinstance(config, dict):
        raise ValueError(f"{FROZEN_CONFIG} does not hold a JSON object.")
    return config


def frozen_policy() -> dict[str, str]:
    """Return the settings of the frozen configuration and its recall budget."""
    frozen = read_frozen_config()
    return {
        **{k: v for k, v in frozen["settings"].items() if k != "MEMORY_MODE"},
        "MEMORY_RECALL_TOKEN_BUDGET": str(
            frozen["defaults_in_use"]["MEMORY_RECALL_TOKEN_BUDGET"]
        ),
    }


def margin_policy(margin: str) -> dict[str, str]:
    """Return the frozen settings with the first-lookup score margin of an experiment."""
    return {**frozen_policy(), FIRST_LOOKUP_MARGIN_SETTING: margin}
