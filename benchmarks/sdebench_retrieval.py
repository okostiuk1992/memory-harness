"""Screen sde-bench retrieval offline: one lookup with the bug report, and no agent.

Run this script from the agent-memory-benchmark checkout with the runner's Python:

    uv run python ../../../benchmarks/sdebench_retrieval.py OUTPUT.json \
        --arm frozen=2000:2048 --arm small=1000:2048 --provider bm25

Each `--arm NAME=CHARS:BYTES` runs the project-memory provider with records of at most
CHARS characters and a recall budget of BYTES. Add `:three` to send up to three records
on the first lookup instead of the learned depth. `--provider` adds another runner provider
with its own settings. The script writes the rows to OUTPUT.json and a summary beside it.

A lookup hits when it delivers a record of the decision document. A record can come from
that document and still miss the decision, so the script also scores coverage. Coverage
is the share of the informative words of the task's `policy`, its one-line statement of
the decision, that the delivered text contains,
divided by the same share for the whole decision document. A lookup delivers the decision
when its coverage is at least 0.8.
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

from memory_bench.dataset.sdebench import SdebenchDataset
from memory_bench.memory import get_memory_provider

DELIVERED = 0.8
STOP = {
    "the",
    "and",
    "for",
    "not",
    "but",
    "are",
    "was",
    "with",
    "that",
    "this",
    "from",
    "into",
    "only",
    "its",
    "our",
    "out",
    "any",
    "all",
    "one",
    "two",
    "has",
    "have",
    "will",
    "would",
    "should",
    "must",
    "keep",
    "than",
    "then",
    "when",
    "what",
    "which",
    "why",
    "who",
    "how",
    "can",
    "does",
    "did",
    "also",
    "just",
    "over",
    "under",
    "per",
}


def words(text: str) -> set[str]:
    found = re.findall(r"[a-z0-9][a-z0-9._-]*", text.lower())
    return {w.strip("._-") for w in found if len(w) >= 3 and w not in STOP}


def coverage(decision: set[str], text: str) -> float:
    return len(decision & words(text)) / len(decision) if decision else 0.0


def parse_arm(raw: str) -> tuple[str, int, int, str]:
    name, _, sizes = raw.partition("=")
    chars, _, rest = sizes.partition(":")
    budget, _, initial = rest.partition(":")
    initial = initial or "learned"
    if (
        not name
        or not chars.isdigit()
        or not budget.isdigit()
        or initial not in ("learned", "three")
    ):
        raise argparse.ArgumentTypeError(
            "Write an arm as NAME=CHARS:BYTES or NAME=CHARS:BYTES:three."
        )
    return name, int(chars), int(budget), initial


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--arm", type=parse_arm, action="append", default=[])
    parser.add_argument("--provider", action="append", default=[])
    args = parser.parse_args()
    arms = [
        (name, "project-memory", chars, (budget, initial))
        for name, chars, budget, initial in args.arm
    ]
    arms += [(name, name, None, None) for name in args.provider]
    if not arms:
        parser.error("Name at least one --arm or --provider.")

    dataset = SdebenchDataset()
    queries = dataset.load_queries("boltons")
    by_unit: dict[str, list] = {}
    for document in dataset.load_documents("boltons"):
        by_unit.setdefault(document.user_id, []).append(document)

    # The budget applies at recall only, so arms with the same record size share a store.
    groups: dict[tuple[str, int | None], list[tuple[str, tuple[int, str] | None]]] = {}
    for name, provider_name, chars, recall in arms:
        groups.setdefault((provider_name, chars), []).append((name, recall))

    rows = []
    stores = args.output.parent / (args.output.stem + "-stores")
    for (provider_name, chars), members in groups.items():
        if chars is not None:
            os.environ["SDEBENCH_RECORD_CHARS"] = str(chars)
        provider = get_memory_provider(provider_name)
        if hasattr(provider, "prepare"):
            provider.prepare(stores / f"{provider_name}-{chars}", set(by_unit))

        for query in queries:
            task = json.loads(Path(query.meta["task_json"]).read_text())
            documents = by_unit[query.user_id]
            gold = [
                d
                for d in documents
                if d.id.endswith(":decision-commit") or ":chat" in d.id
            ]
            # Every task states its decision in `policy`, for example "exactly 7".
            decision = words(task["policy"])
            ceiling = coverage(decision, "\n".join(d.content for d in gold))

            start = time.time()
            provider.ingest(documents)
            ingest_s = time.time() - start
            for name, recall in members:
                if recall is not None:
                    os.environ["SDEBENCH_RECALL_BYTES"] = str(recall[0])
                    os.environ["SDEBENCH_INITIAL"] = recall[1]
                start = time.time()
                found, _ = provider.retrieve(query.query, k=10, user_id=query.user_id)
                recall_s = time.time() - start

                sources = [s for f in found for s in (f.source_ids or [f.id])]
                text = "\n\n---\n\n".join(f.content for f in found if f.content)
                share = coverage(decision, text) / ceiling if ceiling else 0.0
                rows.append(
                    {
                        "arm": name,
                        "task": query.user_id,
                        "source": task.get("source"),
                        "hit": any(s in {d.id for d in gold} for s in sources),
                        "coverage": round(share, 3),
                        "delivered": share >= DELIVERED,
                        "records": len(found),
                        "bytes": len(text.encode()),
                        "ingest_s": round(ingest_s, 2),
                        "recall_s": round(recall_s, 3),
                    }
                )
                print(
                    name,
                    query.user_id,
                    rows[-1]["hit"],
                    rows[-1]["coverage"],
                    flush=True,
                )
        os.environ.pop("SDEBENCH_RECORD_CHARS", None)
        os.environ.pop("SDEBENCH_RECALL_BYTES", None)
        os.environ.pop("SDEBENCH_INITIAL", None)
        args.output.write_text(json.dumps(rows, indent=1))

    summary = {}
    for name, *_ in arms:
        mine = [r for r in rows if r["arm"] == name]
        for source in sorted({r["source"] for r in mine}) + ["all"]:
            part = [r for r in mine if source == "all" or r["source"] == source]
            summary[f"{name}/{source}"] = {
                "tasks": len(part),
                "hit": sum(r["hit"] for r in part),
                "delivered": sum(r["delivered"] for r in part),
                "mean_coverage": round(sum(r["coverage"] for r in part) / len(part), 3),
                "mean_records": round(sum(r["records"] for r in part) / len(part), 2),
                "mean_bytes": round(sum(r["bytes"] for r in part) / len(part)),
            }
    print(json.dumps(summary, indent=1))
    args.output.with_suffix(".summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
