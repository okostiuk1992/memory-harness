"""Screen the frozen configuration on the labeled memory world without invoking Codex.

The arm returns the records that the shipped store delivers for each query, so
abstention counts. The export contains labels for dev queries only. The headline scores
use the test split. The arm needs the running worker.
"""

import argparse
import contextlib
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import memory_world
from environment import environment

from mem_construct.embedding.infrastructure.embedder import embed, worker_socket
from mem_construct.memory.application.store import Store

Search = Callable[[dict], list[int]]
TYPES = ("id", "named", "alias", "paraphrase", "file", "multi", "none", "none_related")
MAX_DELIVERED = 3


def export(fixture: dict) -> dict:
    """Return the predictor input. Test labels stay out of the export."""
    fields = ("id", "project", "kind", "scopes", "text", "example")
    return {
        "fixture_sha256": fixture["fixture_sha256"],
        "max_delivered": MAX_DELIVERED,
        "catalogs": fixture["catalogs"],
        "records": [{k: r[k] for k in fields} for r in fixture["records"]],
        "queries": [
            {k: q[k] for k in ("id", "project", "text", "split")}
            | ({"expected": q["expected"]} if q["split"] == "dev" else {})
            for q in fixture["queries"]
        ],
    }


def record_text(record: dict) -> str:
    return record["text"] + ("\n" + record["example"] if record["example"] else "")


def score(fixture: dict, delivered: dict[str, list[int]]) -> dict:
    """Score delivered sets by split and query type."""
    records = {r["id"]: r for r in fixture["records"]}
    queries = {q["id"]: q for q in fixture["queries"]}

    if delivered.keys() != queries.keys():
        raise ValueError("Deliver a record list for every query exactly once.")
    rows = []
    for qid, ids in delivered.items():
        query = queries[qid]

        if (
            not isinstance(ids, list)
            or len(ids) > MAX_DELIVERED
            or len(set(ids)) != len(ids)
            or any(
                type(i) is not int
                or records.get(i, {}).get("project") != query["project"]
                for i in ids
            )
        ):
            raise ValueError(f"Invalid delivered records for {qid}.")

        expected = set(query["expected"])
        got = set(ids)
        first = next((n for n, i in enumerate(ids, 1) if i in expected), None)
        rows.append(
            {
                "query": qid,
                "type": query["type"],
                "split": query["split"],
                "shared_topic": query["shared_topic"],
                "delivered": ids,
                "expected": query["expected"],
                "complete": expected <= got,
                "exact": expected == got,
                "extra": len(got - expected),
                "missing": len(expected - got),
                "reciprocal_rank": (1 / first if first else 0.0) if expected else None,
                "context_bytes": sum(
                    len(record_text(records[i]).encode()) for i in ids
                ),
                "context_chars": sum(len(record_text(records[i])) for i in ids),
            }
        )

    return rows


def summary(rows: list[dict]) -> dict:
    positive = [r for r in rows if r["expected"]]
    negative = [r for r in rows if not r["expected"]]
    return {
        "queries": len(rows),
        "complete": round(statistics.fmean(r["complete"] for r in positive), 4)
        if positive
        else None,
        "exact": round(statistics.fmean(r["exact"] for r in rows), 4),
        "extra_per_query": round(statistics.fmean(r["extra"] for r in rows), 3),
        "mrr": round(statistics.fmean(r["reciprocal_rank"] for r in positive), 4)
        if positive
        else None,
        "none_abstained": round(
            statistics.fmean(not r["delivered"] for r in negative), 4
        )
        if negative
        else None,
        "context_bytes_per_query": round(
            statistics.fmean(r["context_bytes"] for r in rows), 1
        ),
        # These two use the same measures as the live tables: records and characters delivered.
        "records_per_query": round(
            statistics.fmean(len(r["delivered"]) for r in rows), 3
        ),
        "context_chars_per_query": round(
            statistics.fmean(r["context_chars"] for r in rows), 1
        ),
    }


def breakdown(rows: list[dict]) -> dict:
    out = {}
    for split in ("dev", "test"):
        part = [r for r in rows if r["split"] == split]
        out[split] = {"all": summary(part)}
        for kind in TYPES:
            subset = [r for r in part if r["type"] == kind]
            if subset:
                out[split][kind] = summary(subset)
        shared = [r for r in part if r["shared_topic"]]
        if shared:
            out[split]["shared_topic"] = summary(shared)
    return out


def outcome_bits(rows: list[dict], key: str = "exact") -> dict[str, str]:
    """Encode one outcome per query as a string of 0 and 1, in query ID order, per split.

    The ledger keeps these strings so that any two arms on the same fixture can be compared
    query by query later, without the full per-query rows.
    """
    out = {}
    for split in ("dev", "test"):
        part = sorted(
            (r for r in rows if r["split"] == split), key=lambda r: r["query"]
        )
        out[split] = "".join("1" if r[key] else "0" for r in part)
    return out


def compact(report: dict) -> dict:
    """Drop the per-query rows. Keep the outcome strings for paired comparisons."""
    out = {k: v for k, v in report.items() if k != "cases"}
    out["note"] = (
        "Per-query rows are omitted. The outcomes field keeps exact-packet results per query "
        "in query ID order. Run `make screen` to regenerate the rows from the deterministic fixture."
    )
    return out


# Built-in arms. Each search function receives a query and returns delivered record IDs.


def project_records(fixture: dict) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for record in fixture["records"]:
        grouped.setdefault(record["project"], []).append(record)
    return grouped


@contextlib.contextmanager
def seeded_stores(fixture: dict, settings: dict[str, str] | None = None):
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
            stores, mapping = {}, {}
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
def harness_stores(fixture: dict, settings: dict[str, str] | None = None):
    """Seed one shipped store per project and yield a search function."""
    with seeded_stores(fixture, settings) as (stores, mapping):

        def search(query: dict, scopes: list[str] | None = None) -> list[int]:
            store = stores[query["project"]]
            store.start(query["id"], query["text"], scopes=scopes)
            result = store.recall(query["id"], query["text"], "initial")
            return [mapping[(query["project"], r["id"])] for r in result["records"]]

        yield search


def timed(fixture: dict, search: Search) -> tuple[dict[str, list[int]], float]:
    delivered, times = {}, []
    for q in fixture["queries"]:
        start = time.perf_counter_ns()
        delivered[q["id"]] = search(q)
        times.append(time.perf_counter_ns() - start)
    return delivered, statistics.median(times) / 1e6


# The name of the frozen configuration. Earlier screens also had other built arms.
BUILT_ARMS = {
    "built-harness-filenames+minilm-l6-guarded": (
        "Built: the frozen configuration, through the running worker",
        {},
    ),
}


def built_arms(fixture: dict) -> dict[str, tuple[str, dict[str, list[int]], float]]:
    """Run the built settings through the shipped store, with no scopes from the screen."""
    if embed(["Check the worker."]) is None:
        raise ValueError(
            "Start the worker with `MemConstruct worker` before the screen."
        )
    arms = {}
    for name, (description, settings) in BUILT_ARMS.items():
        settings = {**settings, "MEMORY_SOCKET": str(worker_socket())}
        with harness_stores(fixture, settings) as search:
            arms[name] = (description, *timed(fixture, search))
    return arms


def run(export_path: Path | None, seed: int = memory_world.SEED) -> dict:
    fixture = memory_world.build(seed)

    if export_path:
        export_path.parent.mkdir(parents=True, exist_ok=True)
        export_path.write_text(json.dumps(export(fixture), indent=2) + "\n")

    report = {
        "suite": "retrieval-screen",
        "protocol": {
            "fixture_sha256": fixture["fixture_sha256"],
            "world_version": memory_world.VERSION,
            "max_delivered": MAX_DELIVERED,
            "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "host": [platform.system(), platform.machine()],
        },
        "configurations": {},
        "scores": {},
        "detail": {},
        "cases": {},
        "outcomes": {},
    }

    def add(
        name: str,
        description: str,
        delivered: dict,
        latency: float | None,
        extra: dict | None = None,
    ) -> None:
        rows = score(fixture, delivered)
        detail = breakdown(rows)

        report["configurations"][name] = description
        report["detail"][name] = detail
        report["cases"][name] = rows
        report["outcomes"][name] = {"exact": outcome_bits(rows)}

        test = detail["test"]
        report["scores"][name] = {
            "test_complete": test["all"]["complete"],
            "test_exact": test["all"]["exact"],
            "test_extra_per_query": test["all"]["extra_per_query"],
            "test_mrr": test["all"]["mrr"],
            "test_none_abstained": test["all"]["none_abstained"],
            "test_related_none_abstained": test.get("none_related", {}).get(
                "none_abstained"
            ),
            "test_paraphrase_complete": test.get("paraphrase", {}).get("complete"),
            "test_shared_topic_exact": test.get("shared_topic", {}).get("exact"),
            "test_context_bytes_per_query": test["all"]["context_bytes_per_query"],
            "test_records_per_query": test["all"]["records_per_query"],
            "test_context_chars_per_query": test["all"]["context_chars_per_query"],
            "test_multi_complete": test.get("multi", {}).get("complete"),
            "median_lookup_ms": round(latency, 4) if latency is not None else None,
            **(extra or {}),
        }

    for name, (description, delivered, latency) in built_arms(fixture).items():
        add(name, description, delivered, latency)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--export", type=Path, help="Write the predictor input with dev labels only."
    )
    parser.add_argument(
        "--track",
        type=Path,
        help="Also write a compact copy without per-query rows, for results/.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=memory_world.SEED,
        help="Fixture seed. Use another seed to confirm a selection on a fresh fixture.",
    )
    args = parser.parse_args()
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    try:
        result = run(args.export, args.seed)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    if args.track:
        args.track.parent.mkdir(parents=True, exist_ok=True)
        args.track.write_text(json.dumps(compact(result), indent=2) + "\n")
    width = max(map(len, result["scores"]))
    print(
        f"{'arm':{width}}  complete  exact  extra  para   shared  none   rel-none  bytes   ms"
    )
    for name, s in result["scores"].items():
        print(
            f"{name:{width}}  {s['test_complete']:.3f}     {s['test_exact']:.3f}  "
            f"{s['test_extra_per_query']:.2f}   {s['test_paraphrase_complete'] or 0:.3f}  "
            f"{s['test_shared_topic_exact'] or 0:.3f}   {s['test_none_abstained'] or 0:.2f}   "
            f"{s['test_related_none_abstained'] or 0:.2f}     "
            f"{s['test_context_bytes_per_query']:6.1f}  {s['median_lookup_ms'] or 0:.3f}"
        )
