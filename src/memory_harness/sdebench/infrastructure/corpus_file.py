"""Read the task corpora that `benchmarks/sdebench_corpus.py` writes."""

from pathlib import Path
from typing import TypedDict

from memory_harness.shared.files import read_json_object


class CorpusFileDocument(TypedDict):
    id: str
    content: str


class TaskCorpus(TypedDict):
    # The bug report of the task. The target lookup uses it.
    query: str
    docs: list[CorpusFileDocument]


def read_task_corpora(path: Path) -> dict[str, TaskCorpus]:
    """Return the query and the documents of each task, by task name."""
    corpora: dict[str, TaskCorpus] = {}
    for task, value in read_json_object(path).items():
        query = value.get("query") if isinstance(value, dict) else None
        documents = value.get("docs") if isinstance(value, dict) else None
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"{path}: task {task} has no query.")
        if not isinstance(documents, list) or not documents:
            raise ValueError(f"{path}: task {task} has no documents.")
        if not all(
            isinstance(d, dict)
            and isinstance(d.get("id"), str)
            and isinstance(d.get("content"), str)
            for d in documents
        ):
            raise ValueError(
                f"{path}: task {task} has a document without an id or content."
            )
        corpora[task] = {
            "query": query,
            "docs": [{"id": d["id"], "content": d["content"]} for d in documents],
        }

    if not corpora:
        raise ValueError(f"{path} holds no task.")
    return corpora
