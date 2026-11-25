"""Check a catalog draft with the catalog loader of the MemConstruct store."""

import json
import tempfile
from pathlib import Path
from typing import Any

from mem_construct.classification.infrastructure.catalog_files import catalog

from memory_harness.shared.environment import environment

ACCEPTED = "The store's catalog loader accepts the file."


def check_with_store(draft: dict[str, Any]) -> str:
    """Load the draft as the store would. The loader raises ValueError for an invalid file."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "domains.json"
        path.write_text(json.dumps(draft))
        with environment({"MEMORY_CATALOG": str(path)}):
            catalog(Path(folder))
    return ACCEPTED
