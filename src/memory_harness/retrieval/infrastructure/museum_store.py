"""Seed a MemConstruct store with the museum contracts and run the check queries."""

import contextlib
import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from mem_construct.agents.interface.hooks import context
from mem_construct.classification.domain import catalog
from mem_construct.memory.application import (
    store,
    store_catalog,
    store_connection,
    store_records,
    store_reports,
    store_summaries,
    store_tasks,
    store_verdicts,
)
from mem_construct.memory.application.store import MODE, RecallResult, Store
from mem_construct.memory.domain import policy
from mem_construct.workspace.infrastructure.project import git

from memory_harness.shared.environment import environment

__all__ = ["MODE", "MuseumStore", "SOURCE_MODULES", "without_worker"]

# The MemConstruct modules whose source the report hashes, in report order.
# Store is split across the store_* modules. They follow the modules of older reports.
SOURCE_MODULES: tuple[ModuleType, ...] = (
    store,
    catalog,
    policy,
    store_catalog,
    store_connection,
    store_records,
    store_reports,
    store_summaries,
    store_tasks,
    store_verdicts,
)
# A socket path where no worker listens, so the vector fallback cannot run.
NO_WORKER_SOCKET = "no-worker.sock"


@contextlib.contextmanager
def without_worker(folder: Path) -> Iterator[None]:
    """Point MemConstruct at a socket under folder where no worker listens.

    The earlier MEMORY_SOCKET value comes back after the block.
    """
    with environment({"MEMORY_SOCKET": str(folder / NO_WORKER_SOCKET)}):
        yield


class MuseumStore:
    """A store in a new Git repository with the museum catalog."""

    def __init__(self, folder: Path, domains: dict[str, Any]) -> None:
        root = folder / MODE
        root.mkdir()
        git(root, "init", "-q")
        (root / ".memory").mkdir()
        (root / ".memory/domains.json").write_text(json.dumps(domains))
        self.store = Store(root, folder / "state")

    def start(self, task: str, prompt: str) -> dict[str, Any]:
        return dict(self.store.start(task, prompt))

    def add_verified_rule(
        self,
        task: str,
        scope: str,
        claim: str,
        evidence: str,
        verdict: str,
        kind: str,
        example: str,
        replaces: int | None,
    ) -> int:
        record_id = int(self.store.submit(task, claim, evidence, [scope], kind)["id"])
        self.store.edit(
            record_id, "verify", verdict, replaces=replaces, example=example
        )
        return record_id

    def recall(self, task: str, query: str, step: str) -> dict[str, Any]:
        return dict(self.store.recall(task, query, step))

    def close(self) -> None:
        self.store.db.close()


def context_bytes(event: dict[str, Any]) -> int:
    """Return the UTF-8 size of the memory context that the prompt hook gives the agent."""
    return len(context(cast(RecallResult, event)).encode())
