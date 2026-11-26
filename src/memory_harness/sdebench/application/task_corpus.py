"""Load an SDE-bench task corpus into its own store, and recall from that store."""

from pathlib import Path
from typing import TypedDict

from memory_harness.sdebench.domain.corpus import (
    evidence_of,
    expand_by_source,
    parts,
    source_of,
)
from memory_harness.sdebench.infrastructure.task_store import (
    CorpusRecord,
    read_source_parts,
    recall_target,
    reset_task,
    save_source_parts,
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

    split = {
        document["id"]: parts(document["content"], record_chars)
        for document in documents
    }
    records: list[CorpusRecord] = [
        {"text": text, "evidence": evidence_of(source)}
        for source, texts in split.items()
        for text in texts
    ]
    stored = store_verified_records(folder, records, policy)
    save_source_parts(folder, split)

    return {"documents": len(documents), "records": stored}


def recall_decision(
    folder: Path,
    query: str,
    policy: dict[str, str],
    expand_bytes: int | None = None,
) -> RecallResult:
    """Run the first lookup of the target task and name the source of each record.

    With `expand_bytes`, the prototype arm also sends the other parts of each delivered
    document, within that many bytes in all. MemConstruct itself has no such step.
    """
    found = recall_target(folder, query, policy)
    delivered = [
        (text, source_of(evidence))
        for text, evidence in zip(found["texts"], found["evidences"])
    ]
    if expand_bytes is not None:
        delivered = expand_by_source(delivered, read_source_parts(folder), expand_bytes)

    return {
        "records": [text for text, _ in delivered],
        "sources": [source for _, source in delivered],
        "action": found["action"],
        "bytes": sum(len(text.encode()) for text, _ in delivered),
    }
