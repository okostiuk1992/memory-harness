"""project-memory as a memory provider of the agent-memory-benchmark runner.

The runner loads this file as `memory_bench/memory/project_memory.py` through a symbolic
link, and `sdebench-provider.patch` registers it as `project-memory`. It runs in the
runner's Python. Each call starts `sdebench_store.py` with this project's interpreter,
because the store needs Python 3.15. `make setup` installs MemConstruct, which holds the
store, from ../mem-construct into that interpreter's environment.

The sde-bench coding mode uses it on the `provided` path: the runner ingests each task's
corpus, retrieves once with the bug report, and adds the records to the prompt.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..models import Document
from .base import MemoryProvider

# The symbolic link resolves to this project's benchmarks folder.
HARNESS = Path(
    os.environ.get("PROJECT_MEMORY_HARNESS") or Path(__file__).resolve().parents[1]
)
HELPER = HARNESS / "benchmarks" / "sdebench_store.py"
PYTHON = HARNESS / ".venv" / "bin" / "python"
# The store helper reads this setting too. With it, the arm is the expanded prototype.
EXPAND_SOURCE_SETTING = "SDEBENCH_EXPAND_SOURCE_BYTES"
EXPANDED_NAME = "project-memory-expanded"
# With this setting as well, the arm is the linked prototype.
LINK_SOURCE_SETTING = "SDEBENCH_LINK_SOURCE"
LINKED_NAME = "project-memory-linked"


def unit_folder(root: Path, unit: str) -> Path:
    return root / re.sub(r"[^A-Za-z0-9._-]", "_", unit)


class ProjectMemoryProvider(MemoryProvider):
    name = "project-memory"
    description = (
        "Project memory, frozen guarded configuration: verified records in SQLite, "
        "domain-ranked full-text search, one lookup within 2,048 bytes."
    )
    kind = "local"
    link = "https://github.com/okostiuk1992/memory-harness"
    concurrency = 2

    def __init__(self) -> None:
        self._root: Path | None = None
        # The runner records this name as the memory provider of the run.
        if os.environ.get(LINK_SOURCE_SETTING, "").strip():
            self.name = LINKED_NAME
        elif os.environ.get(EXPAND_SOURCE_SETTING, "").strip():
            self.name = EXPANDED_NAME

    def prepare(
        self, store_dir: Path, unit_ids: set[str] | None = None, reset: bool = True
    ) -> None:
        # The helper runs in the benchmarks folder, so a relative path would point there.
        self._root = Path(store_dir).resolve() / "project-memory"
        if reset:
            shutil.rmtree(self._root, ignore_errors=True)
        self._root.mkdir(parents=True, exist_ok=True)

    def _call(self, command: str, unit: str, request: dict) -> dict:
        if self._root is None:
            raise RuntimeError("Call prepare() before ingest or retrieve.")
        result = subprocess.run(
            [str(PYTHON), str(HELPER), command, str(unit_folder(self._root, unit))],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            cwd=HELPER.parent,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"project-memory {command} failed: {result.stderr[-800:]}"
            )
        return json.loads(result.stdout)

    def ingest(self, documents: list[Document]) -> None:
        units: dict[str, list[dict]] = {}
        for document in documents:
            units.setdefault(document.user_id or "default", []).append(
                {"id": document.id, "content": document.content}
            )
        for unit, items in units.items():
            self._call("ingest", unit, {"documents": items})

    def retrieve(
        self,
        query: str,
        k: int = 10,
        user_id: str | None = None,
        query_timestamp: str | None = None,
    ) -> tuple[list[Document], dict | None]:
        # The store applies its own byte budget, so k does not limit the result.
        unit = user_id or "default"
        result = self._call("recall", unit, {"query": query})
        documents = [
            Document(
                id=f"{unit}:record-{index}",
                content=text,
                user_id=user_id,
                source_ids=[source],
            )
            for index, (text, source) in enumerate(
                zip(result["records"], result["sources"])
            )
        ]
        return documents, result
