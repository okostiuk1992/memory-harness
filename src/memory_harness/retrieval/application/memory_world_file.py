"""Write the labeled memory world to a file."""

from pathlib import Path
from typing import Any

from memory_harness.retrieval.infrastructure.result_files import write_json
from memory_harness.retrieval.infrastructure.world_words import build_world


def write_memory_world(output: Path) -> dict[str, Any]:
    """Write the fixture of the default seed to output and return it."""
    data = build_world()
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, data)
    return data
