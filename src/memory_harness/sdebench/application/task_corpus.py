"""Load an SDE-bench task corpus into its own store, and recall from that store."""

from pathlib import Path
from typing import TypedDict

from memory_harness.sdebench.domain.corpus import evidence_of, parts, source_of
from memory_harness.sdebench.infrastructure.task_store import (
    CorpusRecord,
    recall_target,
    reset_task,
    store_note,
    store_verified_records,
)


class CorpusDocument(TypedDict):
    id: str
    content: str


class IngestResult(TypedDict, total=False):
    documents: int
    records: int
    # The store status of the wrong note of a gate test. Absent without a note.
    note: str


class RecallResult(TypedDict):
    records: list[str]
    sources: list[str]
    action: str
    bytes: int


def ingest_corpus(
    folder: Path,
    documents: list[CorpusDocument],
    record_chars: int,
    policy: dict[str, str],
    note: str | None = None,
    verify_note: bool = False,
) -> IngestResult:
    """Replace the store of one task with active records for its documents.

    A gate test also adds a wrong note. It stays a candidate unless verify_note is True.
    """
    reset_task(folder)

    split = {
        document["id"]: parts(document["content"], record_chars)
        for document in documents
    }
    records: list[CorpusRecord] = [
        {"text": text, "evidence": evidence_of(source), "source": source, "part": part}
        for source, texts in split.items()
        for part, text in enumerate(texts)
    ]
    stored = store_verified_records(folder, records, policy)

    result: IngestResult = {"documents": len(documents), "records": stored}
    if note is not None:
        result["note"] = store_note(folder, note, verify_note, policy)
    return result


def recall_decision(folder: Path, query: str, policy: dict[str, str]) -> RecallResult:
    """Run the first lookup of the target task and name the source of each record."""
    found = recall_target(folder, query, policy)
    sources = [source_of(evidence) for evidence in found["evidences"]]
    return {
        "records": found["texts"],
        "sources": sources,
        "action": found["action"],
        "bytes": sum(len(text.encode()) for text in found["texts"]),
    }
