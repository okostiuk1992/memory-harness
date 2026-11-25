"""Load an SDE-bench task corpus into its own store, and recall from that store."""

from pathlib import Path
from typing import TypedDict

from memory_harness.sdebench.domain.corpus import evidence_of, parts, source_of
from memory_harness.sdebench.infrastructure.task_store import (
    CorpusRecord,
    recall_target,
    reset_task,
    store_verified_records,
)


class CorpusDocument(TypedDict):
    id: str
    content: str


class IngestResult(TypedDict):
    documents: int
    records: int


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
) -> IngestResult:
    """Replace the store of one task with active records for its documents."""
    reset_task(folder)

    records: list[CorpusRecord] = [
        {"text": text, "evidence": evidence_of(document["id"])}
        for document in documents
        for text in parts(document["content"], record_chars)
    ]
    stored = store_verified_records(folder, records, policy)

    return {"documents": len(documents), "records": stored}


def recall_decision(folder: Path, query: str, policy: dict[str, str]) -> RecallResult:
    """Run the first lookup of the target task and name the source of each record."""
    found = recall_target(folder, query, policy)
    texts = found["texts"]
    return {
        "records": texts,
        "sources": [source_of(evidence) for evidence in found["evidences"]],
        "action": found["action"],
        "bytes": sum(len(text.encode()) for text in texts),
    }
