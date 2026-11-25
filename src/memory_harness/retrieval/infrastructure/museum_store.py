"""Seed a MemConstruct store with the museum contracts and run the check queries."""

import json
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from mem_construct.agents.interface.hooks import context
from mem_construct.classification.domain import catalog
from mem_construct.memory.application import store
from mem_construct.memory.application.store import MODE, RecallResult, Store
from mem_construct.memory.domain import policy
from mem_construct.workspace.infrastructure.project import git

__all__ = ["MODE", "MuseumStore", "SOURCE_MODULES"]

# The MemConstruct modules whose source the report hashes, in report order.
SOURCE_MODULES: tuple[ModuleType, ...] = (store, catalog, policy)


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
