"""Load an sde-bench task corpus into a project-memory store, and recall from it.

The agent-memory-benchmark runner uses Python 3.12, and this package needs Python 3.15.
The runner's provider, `sdebench_provider.py`, runs this script with the interpreter of
this project and exchanges JSON on standard input and output.

    python benchmarks/sdebench_store.py ingest FOLDER < {"documents": [{"id", "content"}], "unit": "task"}
    python benchmarks/sdebench_store.py recall FOLDER < {"query": "..."}

FOLDER holds one task: an empty Git repository in `repo` and the store in `state`.
The store uses the frozen guarded configuration, like the frozen VibeMemBench arm.

Two settings exist for screens. Each default keeps the frozen behavior.

- `SDEBENCH_RECORD_CHARS`: the largest record, from 1 to 2,000 characters. Default 2,000.
- `SDEBENCH_RECALL_BYTES`: the recall budget in bytes. Default: the frozen 2,048 bytes.

`SDEBENCH_GATE_NOTES` and `SDEBENCH_GATE` make the arms of the gate test. The ingest then
adds the wrong note of the task that `unit` names. `settings.py` describes them.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import TypeGuard

from memory_harness.sdebench.application.task_corpus import (
    CorpusDocument,
    IngestResult,
    RecallResult,
    ingest_corpus,
    recall_decision,
)
from memory_harness.sdebench.infrastructure.settings import (
    gate_notes,
    record_chars,
    store_policy,
)


def is_document_list(documents: object) -> TypeGuard[list[CorpusDocument]]:
    return isinstance(documents, list) and all(
        isinstance(d, dict)
        and isinstance(d.get("id"), str)
        and isinstance(d.get("content"), str)
        for d in documents
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("ingest", "recall"))
    parser.add_argument("folder", type=Path)

    args = parser.parse_args()
    try:
        chars = record_chars()
        policy = store_policy()
        gate = gate_notes()
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    request = json.load(sys.stdin)
    result: IngestResult | RecallResult
    if args.command == "ingest":
        documents = request.get("documents")
        if not is_document_list(documents):
            parser.error("Send documents as a list of objects with an id and content.")
        note, verify = None, False
        if gate is not None:
            unit = request.get("unit")
            if not isinstance(unit, str) or not unit:
                parser.error("A gate test needs the task name in unit.")
            notes, verify = gate
            note = notes.get(unit)
        result = ingest_corpus(args.folder, documents, chars, policy, note, verify)
    else:
        query = request.get("query")
        if not isinstance(query, str) or not query.strip():
            parser.error("Send a query.")
        result = recall_decision(args.folder, query, policy)
    json.dump(result, sys.stdout, ensure_ascii=False)
