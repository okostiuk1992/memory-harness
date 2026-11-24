"""Load an sde-bench task corpus into a project-memory store, and recall from it.

The agent-memory-benchmark runner uses Python 3.12, and this package needs Python 3.15.
The runner's provider, `sdebench_provider.py`, runs this script with the interpreter of
this project and exchanges JSON on standard input and output.

    python benchmarks/sdebench_store.py ingest FOLDER < {"documents": [{"id", "content"}]}
    python benchmarks/sdebench_store.py recall FOLDER < {"query": "..."}

FOLDER holds one task: an empty Git repository in `repo` and the store in `state`.
The store uses the frozen guarded configuration, like the frozen VibeMemBench arm.

Two settings exist for screens. Each default keeps the frozen behavior.

- `SDEBENCH_RECORD_CHARS`: the largest record, from 1 to 2,000 characters. Default 2,000.
- `SDEBENCH_RECALL_BYTES`: the recall budget in bytes. Default: the frozen 2,048 bytes.
- `SDEBENCH_INITIAL`: the first lookup, `learned` or `three`. Default: the frozen `learned`.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from longrun import environment
from project_memory.store import Store
from vibemembench import frozen_policy

# The store refuses a claim over 2,000 characters.
RECORD_CHARS = 2000
# Every corpus document becomes a fact. A separate kind for the decision commit would
# tell the store which document holds the answer.
KIND = "fact"
EVIDENCE = "sde-bench corpus document {id}"
CORPUS_TASK = "corpus"
TARGET_TASK = "target"


def parts(text: str, limit: int = RECORD_CHARS) -> list[str]:
    """Split a document at line breaks into parts of at most `limit` characters.

    A conversation has one turn on each line, so each part keeps whole turns. A line over
    the limit is split at spaces, and a word over the limit is cut.
    """
    pieces: list[str] = []
    for line in text.strip().splitlines():
        line = line.strip()
        while len(line) > limit:
            cut = line.rfind(" ", 0, limit + 1)
            if cut <= 0:
                cut = limit
            pieces.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            pieces.append(line)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        joined = f"{current}\n{piece}" if current else piece
        if len(joined) <= limit:
            current = joined
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def positive_setting(name: str, default: int, highest: int | None = None) -> int:
    """Read a positive integer setting from the environment."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) < 1:
        raise ValueError(f"{name} must be a positive integer.")
    value = int(raw)
    if highest is not None and value > highest:
        raise ValueError(f"{name} must be at most {highest}.")
    return value


def record_chars() -> int:
    return positive_setting("SDEBENCH_RECORD_CHARS", RECORD_CHARS, RECORD_CHARS)


def store_policy() -> dict[str, str]:
    """Return the frozen settings with the screen's recall budget, when one is set."""
    policy = frozen_policy()
    budget = positive_setting(
        "SDEBENCH_RECALL_BYTES", int(policy["MEMORY_RECALL_TOKEN_BUDGET"])
    )
    initial = (
        os.environ.get("SDEBENCH_INITIAL", "").strip()
        or policy["MEMORY_ADAPTIVE_INITIAL"]
    )
    if initial not in ("learned", "three"):
        raise ValueError("SDEBENCH_INITIAL must be learned or three.")
    return {
        **policy,
        "MEMORY_RECALL_TOKEN_BUDGET": str(budget),
        "MEMORY_ADAPTIVE_INITIAL": initial,
    }


def task_paths(folder: Path) -> tuple[Path, Path]:
    return folder / "repo", folder / "state"


def ingest(folder: Path, documents: list[dict]) -> dict[str, int]:
    """Replace the store of one task with active records for its documents."""
    shutil.rmtree(folder, ignore_errors=True)
    repo, state = task_paths(folder)
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    records = 0
    limit = record_chars()
    with environment(store_policy()):
        store = Store(repo, state)
        with closing(store.db):
            store.start(CORPUS_TASK, "sde-bench task corpus", "domain")
            for document in documents:
                evidence = EVIDENCE.format(id=document["id"])
                for text in parts(document["content"], limit):
                    memory = store.submit(CORPUS_TASK, text, evidence, kind=KIND)
                    store.edit(memory["id"], "verify", evidence)
                    records += 1
    return {"documents": len(documents), "records": records}


def recall(folder: Path, query: str) -> dict[str, object]:
    """Run the first lookup of the target task, the same lookup the prompt hook runs."""
    repo, state = task_paths(folder)
    if not repo.is_dir():
        raise ValueError(f"No store for this task: {folder}")

    with environment(store_policy()):
        store = Store(repo, state)
        with closing(store.db):
            store.start(TARGET_TASK, query, "domain")
            result = store.recall(TARGET_TASK, query, "initial")
            # The evidence names the corpus document. The report uses it to check whether
            # the lookup found the decision. The agent does not see it.
            sources = [
                store.inspect(record["id"])["evidence"].removeprefix(
                    EVIDENCE.format(id="")
                )
                for record in result["records"]
            ]
    texts = [record["text"] for record in result["records"]]
    return {
        "records": texts,
        "sources": sources,
        "action": result["action"],
        "bytes": sum(len(text.encode()) for text in texts),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("ingest", "recall"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        record_chars()
        store_policy()
    except ValueError as exc:
        parser.error(str(exc))
    request = json.load(sys.stdin)
    if args.command == "ingest":
        documents = request.get("documents")
        if not isinstance(documents, list) or not all(
            isinstance(d, dict)
            and isinstance(d.get("id"), str)
            and isinstance(d.get("content"), str)
            for d in documents
        ):
            parser.error("Send documents as a list of objects with an id and content.")
        result: dict = ingest(args.folder, documents)
    else:
        query = request.get("query")
        if not isinstance(query, str) or not query.strip():
            parser.error("Send a query.")
        result = recall(args.folder, query)
    json.dump(result, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
