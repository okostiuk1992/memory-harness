"""Load a project history into a MemConstruct store, warm it up, and recall once."""

import time
from contextlib import closing
from pathlib import Path
from threading import Lock
from typing import Any

from mem_construct.memory.application.store import Store

from memory_harness.live.infrastructure.store_routing import routing
from memory_harness.shared.environment import environment

# The store reads its settings from the process environment, which all threads share.
POLICY_LOCK = Lock()


def learned_recall(
    base: Path,
    state: Path,
    records: list[dict[str, Any]],
    query: str,
    policy: dict[str, str],
) -> dict[str, Any]:
    start = time.monotonic()

    with POLICY_LOCK, environment(policy):
        store = Store(base, state)
    with POLICY_LOCK, environment(policy), closing(store.db):
        ids = {}
        for record in records:
            task = f"history-{record['id']}"
            store.start(task, record["title"])
            memory = store.submit(task, record["text"], record["proof"])
            store.edit(memory["id"], "verify", record["proof"])
            ids[record["id"]] = memory["id"]

        warmups = 0
        for record in records:
            example_queries = [
                record["title"],
                " ".join([record["title"], *record["files"]]),
            ]
            for index, example in enumerate(example_queries):
                task = f"warmup-{record['id']}-{index}"
                store.start(task, example)
                found = store.recall(task, example, "initial")
                success = any(
                    item["id"] == ids[record["id"]] for item in found["records"]
                )
                store.outcome(task, success, record["proof"])
                warmups += 1

        prep_time = time.monotonic() - start
        store.start("target", query)
        start = time.monotonic()
        result = store.recall("target", query, "initial")
        elapsed = time.monotonic() - start
        route = {"catalog_domains": len(store.nodes), **routing(store.db)}

    return {
        "records": [item["text"] for item in result["records"]],
        "action": result["action"],
        "routing": route,
        "warmups": warmups,
        "prepare_seconds": round(prep_time, 3),
        "recall_seconds": round(elapsed, 3),
    }
