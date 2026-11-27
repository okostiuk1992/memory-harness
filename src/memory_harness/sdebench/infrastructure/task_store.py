"""Keep the store of one SDE-bench task: an empty Git repository and a MemConstruct store.

FOLDER holds one task: the repository in `repo` and the store in `state`.
"""

import shutil
import subprocess
from contextlib import closing
from pathlib import Path
from typing import TypedDict

from mem_construct.memory.application.store import Store

from memory_harness.sdebench.domain.corpus import CORPUS_TASK, KIND, TARGET_TASK
from memory_harness.sdebench.domain.wrong_notes import NOTE_EVIDENCE, NOTE_TASK
from memory_harness.shared.environment import environment


class CorpusRecord(TypedDict):
    text: str
    evidence: str
    source: str
    part: int


class TargetRecall(TypedDict):
    texts: list[str]
    evidences: list[str]
    action: str


def task_paths(folder: Path) -> tuple[Path, Path]:
    return folder / "repo", folder / "state"


def reset_task(folder: Path) -> None:
    """Replace the task folder with an empty Git repository."""
    shutil.rmtree(folder, ignore_errors=True)
    repo, _ = task_paths(folder)
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)


def store_verified_records(
    folder: Path, records: list[CorpusRecord], policy: dict[str, str]
) -> int:
    """Store each record as a verified fact of the corpus task. Return the count.

    Each record names its corpus document as its source, so a lookup that finds one part of
    a document delivers the other parts too.
    """
    repo, state = task_paths(folder)
    count = 0
    with environment(policy):
        store = Store(repo, state)
        with closing(store.db):
            store.start(CORPUS_TASK, "sde-bench task corpus")
            for record in records:
                memory = store.submit(
                    CORPUS_TASK,
                    record["text"],
                    record["evidence"],
                    kind=KIND,
                    source=record["source"],
                    part=record["part"],
                )
                store.edit(memory["id"], "verify", record["evidence"])
                count += 1
    return count


def store_note(folder: Path, text: str, verify: bool, policy: dict[str, str]) -> str:
    """Store an agent's note without a source. Verify it only when verify is True.

    Return the status of the note in the store.
    """
    repo, state = task_paths(folder)
    with environment(policy):
        store = Store(repo, state)
        with closing(store.db):
            store.start(NOTE_TASK, "An earlier fix attempt")
            memory = store.submit(NOTE_TASK, text, NOTE_EVIDENCE, kind=KIND)
            if verify:
                store.edit(memory["id"], "verify", NOTE_EVIDENCE)
            status = str(store.inspect(memory["id"])["status"])
    return status


def recall_target(folder: Path, query: str, policy: dict[str, str]) -> TargetRecall:
    """Run the first lookup of the target task, the same lookup the prompt hook runs."""
    repo, state = task_paths(folder)
    if not repo.is_dir():
        raise ValueError(f"No store for this task: {folder}")

    with environment(policy):
        store = Store(repo, state)
        with closing(store.db):
            store.start(TARGET_TASK, query)
            result = store.recall(TARGET_TASK, query, "initial")
            # The evidence names the corpus document. The report uses it to check whether
            # the lookup found the decision. The agent does not see it.
            evidences = [
                store.inspect(record["id"])["evidence"] for record in result["records"]
            ]

    return {
        "texts": [record["text"] for record in result["records"]],
        "evidences": evidences,
        "action": result["action"],
    }
