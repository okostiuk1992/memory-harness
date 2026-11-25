"""Seed one MemConstruct store per memory-world project and search it."""

import contextlib
import json
import subprocess
import tempfile
import time
import statistics
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from mem_construct.embedding.infrastructure.embedder import embed, worker_socket
from mem_construct.memory.application.store import Store

from memory_harness.shared.environment import environment

# A search receives a query and returns the delivered fixture record IDs.
Search = Callable[[dict[str, Any]], list[int]]
WORKER_PROBE = "Check the worker."
NANOSECONDS_PER_MS = 1e6


def worker_is_running() -> bool:
    return embed([WORKER_PROBE]) is not None


def worker_socket_path() -> str:
    return str(worker_socket())


def project_records(fixture: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in fixture["records"]:
        grouped.setdefault(record["project"], []).append(record)
    return grouped


@contextlib.contextmanager
def seeded_stores(
    fixture: dict[str, Any], settings: dict[str, str] | None = None
) -> Iterator[tuple[dict[str, Store], dict[tuple[str, int], int]]]:
    """Seed one shipped store per project. Yield the stores and the fixture record IDs.

    The stores run the frozen configuration. By default they have no worker, so the
    vector fallback cannot run. settings overrides the defaults.
    """
    with tempfile.TemporaryDirectory() as folder:
        values = {
            "MEMORY_SOCKET": str(Path(folder) / "absent.sock"),
            **(settings or {}),
        }

        with environment(values):
            stores: dict[str, Store] = {}
            mapping: dict[tuple[str, int], int] = {}
            for project, cat in fixture["catalogs"].items():
                root = Path(folder) / project
                subprocess.run(["git", "init", "-q", str(root)], check=True)
                (root / ".memory").mkdir()
                (root / ".memory/domains.json").write_text(json.dumps(cat))
                store = Store(root, Path(folder) / ("state-" + project))
                store.start("fixture", "Load fixture records.")
                for r in project_records(fixture)[project]:
                    mid = store.submit(
                        "fixture", r["text"], "Fixture owner.", r["scopes"], r["kind"]
                    )["id"]
                    store.edit(mid, "verify", "Fixture check.", example=r["example"])
                    mapping[(project, mid)] = r["id"]
                stores[project] = store

            try:
                yield stores, mapping
            finally:
                for store in stores.values():
                    store.db.close()


@contextlib.contextmanager
def harness_stores(
    fixture: dict[str, Any], settings: dict[str, str] | None = None
) -> Iterator[Search]:
    """Seed one shipped store per project and yield a search function."""
    with seeded_stores(fixture, settings) as (stores, mapping):

        def search(query: dict[str, Any]) -> list[int]:
            store = stores[query["project"]]
            store.start(query["id"], query["text"])
            result = store.recall(query["id"], query["text"], "initial")
            return [mapping[(query["project"], r["id"])] for r in result["records"]]

        yield search


def timed(
    fixture: dict[str, Any], search: Search
) -> tuple[dict[str, list[int]], float]:
    """Run the search for each query. Return the deliveries and the median lookup in ms."""
    delivered, times = {}, []
    for q in fixture["queries"]:
        start = time.perf_counter_ns()
        delivered[q["id"]] = search(q)
        times.append(time.perf_counter_ns() - start)
    return delivered, statistics.median(times) / NANOSECONDS_PER_MS
