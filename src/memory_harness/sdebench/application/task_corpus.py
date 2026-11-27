"""Load an SDE-bench task corpus into its own store, and recall from that store."""

from pathlib import Path
from typing import TypedDict

from memory_harness.sdebench.domain.corpus import (
    append_source,
    evidence_of,
    expand_by_source,
    parts,
    source_of,
)
from memory_harness.sdebench.domain.linking import linked_document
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
        {"text": text, "evidence": evidence_of(source), "source": source, "part": part}
        for source, texts in split.items()
        for part, text in enumerate(texts)
    ]
    stored = store_verified_records(folder, records, policy)
    save_source_parts(folder, split)

    return {"documents": len(documents), "records": stored}


def recall_decision(
    folder: Path,
    query: str,
    policy: dict[str, str],
    expand_bytes: int | None = None,
    link: bool = False,
) -> RecallResult:
    """Run the first lookup of the target task and name the source of each record.

    MemConstruct `3f00440` and later delivers the other parts of each matched document and
    the linked amendment itself. With `expand_bytes`, the prototype arm of E1 adds the
    same parts to the lookup of an earlier MemConstruct, within that many bytes in all.
    With `link` as well, the linked prototype arm then adds the document that continues the
    first delivered document, for example a later conversation that amends the decision.
    """
    found = recall_target(folder, query, policy)
    delivered = [
        (text, source_of(evidence))
        for text, evidence in zip(found["texts"], found["evidences"])
    ]
    if expand_bytes is None:
        return result_of(delivered, found["action"])

    split = read_source_parts(folder)
    delivered = expand_by_source(delivered, split, expand_bytes)
    if link and delivered:
        texts = {source: "\n".join(pieces) for source, pieces in split.items()}
        linked = linked_document(delivered[0][1], texts)
        if linked is not None:
            delivered = append_source(delivered, linked, split[linked], expand_bytes)
    return result_of(delivered, found["action"])


def result_of(delivered: list[tuple[str, str]], action: str) -> RecallResult:
    return {
        "records": [text for text, _ in delivered],
        "sources": [source for _, source in delivered],
        "action": action,
        "bytes": sum(len(text.encode()) for text, _ in delivered),
    }
