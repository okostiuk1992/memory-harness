"""Write the query and the corpus documents of each sde-bench task to one JSON file.

Run this script from the agent-memory-benchmark checkout with the runner's Python:

    uv run python ../../../benchmarks/sdebench_corpus.py OUTPUT.json

The file holds one object for each task: `query`, the bug report, and `docs`, the corpus
documents as objects with an `id` and `content`. `benchmarks/sdebench_gate_doses.py` reads
this file, because the Python of this repository does not have the runner's dataset code.
"""

import argparse
import json
from pathlib import Path

from memory_bench.dataset.sdebench import SdebenchDataset

SPLIT = "boltons"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    dataset = SdebenchDataset()
    documents: dict[str, list[dict[str, str]]] = {}
    for document in dataset.load_documents(SPLIT):
        documents.setdefault(document.user_id, []).append(
            {"id": document.id, "content": document.content}
        )

    corpora = {
        query.user_id: {"query": query.query, "docs": documents[query.user_id]}
        for query in dataset.load_queries(SPLIT)
    }
    args.output.write_text(json.dumps(dict(sorted(corpora.items())), indent=1) + "\n")
    print(f"{len(corpora)} tasks. Wrote {args.output}.")


if __name__ == "__main__":
    main()
