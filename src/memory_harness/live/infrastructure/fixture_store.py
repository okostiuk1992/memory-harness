"""Seed fixture repositories and MemConstruct stores, and check the results of a task."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

from mem_construct import cli, codex
from mem_construct.agents.interface import hooks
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
from mem_construct.memory.application.store import RecallResult, Store
from mem_construct.memory.domain import policy
from mem_construct.workspace.infrastructure.project import git

from memory_harness.shared.files import modules_sha256

# The MemConstruct modules whose hashes identify the version in a live report.
# Store is split across the store_* modules. They follow the modules of older reports.
MEMORY_SOURCE_MODULES = (
    catalog,
    cli,
    codex,
    hooks,
    policy,
    store,
    store_catalog,
    store_connection,
    store_records,
    store_reports,
    store_summaries,
    store_tasks,
    store_verdicts,
)
FIXTURE_AUTHOR = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid")
ORACLE_SECONDS = 10


def use_memory_state(state: Path) -> None:
    """Point MemConstruct at the store folder of this run. The setting stays after the run."""
    os.environ["MEMORY_STATE"] = str(state)


def create_fixture_repository(
    repo: Path, domains: dict[str, Any], files: dict[str, str], message: str
) -> None:
    """Create a Git repository with a domain catalog and the files, in one commit."""
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".memory").mkdir()
    (repo / ".memory/domains.json").write_text(json.dumps(domains))
    for name, text in files.items():
        (repo / name).write_text(text)
    git(repo, "add", ".")
    git(repo, *FIXTURE_AUTHOR, "commit", "-qm", message)


def add_worktree(repo: Path, path: Path) -> None:
    git(repo, "worktree", "add", "--detach", str(path), "HEAD")


def oracle_passes(cwd: Path, source: str) -> bool:
    """Run an independent check in a fresh, isolated Python process."""
    return (
        subprocess.run(
            [sys.executable, "-I", "-c", source],
            cwd=cwd,
            capture_output=True,
            timeout=ORACLE_SECONDS,
        ).returncode
        == 0
    )


def source_sha256() -> dict[str, str]:
    """Return the hashes of the MemConstruct modules that identify a live report."""
    return modules_sha256(MEMORY_SOURCE_MODULES)


def context_text(event: dict[str, Any]) -> str:
    """Return the memory context that the prompt hook gives the agent for a recall."""
    return hooks.context(cast(RecallResult, event))


class FixtureStore:
    """The MemConstruct store of a fixture repository."""

    def __init__(self, repo: Path) -> None:
        self._store = Store(repo)

    def start(self, task: str, prompt: str) -> None:
        self._store.start(task, prompt)

    def add_verified_rule(
        self,
        task: str,
        scope: str,
        text: str,
        evidence: str,
        verdict: str,
        example: str,
        replaces: int | None = None,
        kind: str = "rule",
    ) -> int:
        """Submit a claim and verify it at once. Return the record ID."""
        record = self._store.submit(task, text, evidence, [scope], kind)
        self._store.edit(
            record["id"], "verify", verdict, replaces=replaces, example=example
        )
        return int(record["id"])

    def record_outcome(
        self, task: str, passed: bool, proof: str, cost: int | None
    ) -> None:
        self._store.outcome(task, passed, proof, cost)

    def events(self, task: str) -> list[dict[str, Any]]:
        """Return the recall results of a task in order."""
        return [
            json.loads(row[0])
            for row in self._store.db.execute(
                "SELECT result FROM events WHERE task=? ORDER BY seq", (task,)
            )
        ]

    def candidate_claims(self, task: str) -> list[tuple[str, str | None]]:
        """Return the text and the proposed example of each candidate of a task."""
        rows = self._store.db.execute(
            """SELECT text,proposed FROM memories LEFT JOIN examples ON memory=id
            WHERE task=? AND status='candidate'""",
            (task,),
        ).fetchall()
        return [(row["text"], row["proposed"]) for row in rows]

    def recall_ids(self, task: str, prompt: str, query: str, event: str) -> list[int]:
        self._store.start(task, prompt)
        result = self._store.recall(task, query, event)
        return [r["id"] for r in result["records"]]
