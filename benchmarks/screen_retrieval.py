"""Screen retrieval components on the labeled memory world without invoking Codex.

Each arm returns the records that it would deliver for each query, so abstention counts.
Arms may tune thresholds on the dev split. The export contains labels for dev queries
only. The headline scores use the test split.

Built-in arms need no model. Other arms, such as embedders, vector indexes, rerankers,
and hybrids, write a prediction file with the exported fixture hash and their delivered
record IDs. See ``benchmarks/screen_models.py``.
"""

import argparse
import contextlib
import hashlib
import json
import math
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
import screen_qualifier
from longrun import environment

from project_memory.catalog import MODULE_CLASSIFIER, embed, worker_socket
from project_memory.store import Store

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


def lexical(fixture: dict, k: int) -> Search:
    words = {
        r["id"]: memory_world.informative(record_text(r)) for r in fixture["records"]
    }
    grouped = project_records(fixture)

    def search(query: dict) -> list[int]:
        wanted = memory_world.informative(query["text"])
        ranks = sorted(
            (-len(wanted & words[r["id"]]), r["id"]) for r in grouped[query["project"]]
        )
        return [i for s, i in ranks if s < 0][:k]

    return search


def fts5(fixture: dict, k: int) -> Search:
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE corpus USING fts5(text, project UNINDEXED)")
    db.executemany(
        "INSERT INTO corpus(rowid, text, project) VALUES (?, ?, ?)",
        [(r["id"], record_text(r), r["project"]) for r in fixture["records"]],
    )

    def search(query: dict) -> list[int]:
        words = sorted(memory_world.informative(query["text"]))
        if not words:
            return []
        rows = db.execute(
            """SELECT rowid FROM corpus WHERE corpus MATCH ? AND project=?
            ORDER BY bm25(corpus), rowid LIMIT ?""",
            (" OR ".join(f'"{w}"' for w in words), query["project"], k),
        )
        return [row[0] for row in rows]

    return search


def tfidf(fixture: dict) -> tuple[Callable[[dict], list[tuple[float, int]]], dict]:
    """Rank by TF-IDF cosine within the project. Return scored candidates."""
    grouped = project_records(fixture)
    vectors, idf = {}, {}
    for project, recs in grouped.items():
        docs = {r["id"]: memory_world.informative(record_text(r)) for r in recs}
        df: dict[str, int] = {}
        for words in docs.values():
            for w in words:
                df[w] = df.get(w, 0) + 1
        idf[project] = {
            w: math.log((1 + len(docs)) / (1 + n)) + 1 for w, n in df.items()
        }
        for rid, words in docs.items():
            vec = {w: idf[project][w] for w in words}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            vectors[rid] = {w: v / norm for w, v in vec.items()}

    def ranked(query: dict) -> list[tuple[float, int]]:
        table = idf[query["project"]]
        vec = {
            w: table[w] for w in memory_world.informative(query["text"]) if w in table
        }
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        out = []
        for r in grouped[query["project"]]:
            sim = sum(v * vectors[r["id"]].get(w, 0.0) for w, v in vec.items()) / norm
            if sim > 0:
                out.append((sim, r["id"]))
        return sorted(out, key=lambda x: (-x[0], x[1]))

    return ranked, {}


def tune_cutoff(
    ranked: Callable[[dict], list[tuple[float, int]]], dev: list[dict]
) -> tuple[float, int, float]:
    """Pick a similarity cutoff and depth on dev queries. Maximize complete minus extras."""
    best = (-math.inf, 0.0, 1)
    cache = {q["id"]: ranked(q) for q in dev}
    for k in (1, 2, 3):
        for step in range(0, 41):
            cutoff = step / 40
            value = 0.0
            for q in dev:
                got = {i for s, i in cache[q["id"]][:k] if s >= cutoff}
                expected = set(q["expected"])
                value += (expected <= got if expected else not got) - 0.25 * len(
                    got - expected
                )
            if value > best[0]:
                best = (value, cutoff, k)
    return best[1], best[2], best[0]


def thresholded(ranked, cutoff: float, k: int) -> Search:
    return lambda q: [i for s, i in ranked(q)[:k] if s >= cutoff]


@contextlib.contextmanager
def seeded_stores(fixture: dict, settings: dict[str, str] | None = None):
    """Seed one shipped store per project. Yield the stores and the fixture record IDs.

    The defaults use keywords, no worker, and lexical retrieval. settings overrides them.
    """
    with tempfile.TemporaryDirectory() as folder:
        values = {
            "MEMORY_CLASSIFIER": "rules",
            "MEMORY_SOCKET": str(Path(folder) / "absent.sock"),
            "MEMORY_RETRIEVAL": "lexical",
            "MEMORY_VECTOR_GUARD": "off",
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
                store.start("fixture", "Load fixture records.", "fixed")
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
def harness_stores(fixture: dict, mode: str, settings: dict[str, str] | None = None):
    """Seed one shipped store per project and yield a search function."""
    with seeded_stores(fixture, settings) as (stores, mapping):

        def search(query: dict, scopes: list[str] | None = None) -> list[int]:
            store = stores[query["project"]]
            store.start(query["id"], query["text"], mode, scopes)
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


def with_scopes(
    fixture: dict, scopes: dict[str, list[str]]
) -> tuple[dict[str, list[int]], float]:
    """Run shipped domain retrieval with domain labels from a qualifier."""
    with harness_stores(fixture, "domain") as search:
        return timed(fixture, lambda q: search(q, scopes[q["id"]]))


BUILT_ARMS = {
    "built-harness-domain+keywords-filenames": (
        "Built: Store.recall in domain mode with MEMORY_CLASSIFIER=rules-modules",
        {"MEMORY_CLASSIFIER": MODULE_CLASSIFIER},
    ),
    "built-harness-filenames+minilm-l6-fallback": (
        "Built: Store.recall in domain mode with MEMORY_CLASSIFIER=rules-modules and "
        "MEMORY_RETRIEVAL=hybrid, through the running worker",
        {"MEMORY_CLASSIFIER": MODULE_CLASSIFIER, "MEMORY_RETRIEVAL": "hybrid"},
    ),
    "built-harness-filenames+minilm-l6-guarded": (
        "Built: the hybrid arm with MEMORY_VECTOR_GUARD=on, through the running worker",
        {
            "MEMORY_CLASSIFIER": MODULE_CLASSIFIER,
            "MEMORY_RETRIEVAL": "hybrid",
            "MEMORY_VECTOR_GUARD": "on",
        },
    ),
}


def built_arms(fixture: dict) -> dict[str, tuple[str, dict[str, list[int]], float]]:
    """Run the built settings through the shipped store, with no scopes from the screen."""
    if embed(["Check the worker."]) is None:
        raise ValueError(
            "Start the worker with `poetry run project-memory worker .model` before --built."
        )
    arms = {}
    for name, (description, settings) in BUILT_ARMS.items():
        settings = {**settings, "MEMORY_SOCKET": str(worker_socket())}
        with harness_stores(fixture, "domain", settings) as search:
            arms[name] = (description, *timed(fixture, search))
    return arms


def builtin_arms(fixture: dict) -> dict[str, tuple[str, dict[str, list[int]], float]]:
    arms = {
        "memory-off": (
            "Memory off. No records are delivered for any query.",
            *timed(fixture, lambda q: []),
        )
    }
    for k in (1, 2, 3):
        arms[f"lexical-top{k}"] = (
            f"Keyword overlap, top {k}",
            *timed(fixture, lexical(fixture, k)),
        )
        arms[f"fts5-bm25-top{k}"] = (
            f"SQLite FTS5 BM25, top {k}",
            *timed(fixture, fts5(fixture, k)),
        )
    ranked, _ = tfidf(fixture)
    dev = [q for q in fixture["queries"] if q["split"] == "dev"]
    cutoff, k, _ = tune_cutoff(ranked, dev)
    arms["tfidf-cutoff"] = (
        f"TF-IDF cosine, top {k}, cutoff {cutoff:.3f} tuned on dev",
        *timed(fixture, thresholded(ranked, cutoff, k)),
    )
    for mode in ("fixed", "rules", "domain"):
        with harness_stores(fixture, mode) as search:
            arms[f"harness-{mode}"] = (
                f"Shipped Store.recall, {mode} mode, keyword classifier",
                *timed(fixture, search),
            )
    queries = {q["id"]: q for q in fixture["queries"]}
    records = {r["id"]: r for r in fixture["records"]}
    with harness_stores(fixture, "domain") as search:

        def oracle(q: dict) -> list[int]:
            scopes = sorted(
                {s for i in queries[q["id"]]["expected"] for s in records[i]["scopes"]}
            )
            return search(q, scopes or ["unknown"])

        arms["harness-domain-oracle-scopes"] = (
            "Shipped domain mode with the true domains supplied. This bounds a perfect qualifier.",
            *timed(fixture, oracle),
        )
    arms["harness-domain+none"] = (
        "Shipped domain mode without a qualifier. Every query has the unknown domain.",
        *with_scopes(fixture, {q["id"]: ["unknown"] for q in fixture["queries"]}),
    )
    filename_scopes = {
        q["id"]: screen_qualifier.filename_labels(
            q["text"], fixture["catalogs"][q["project"]]
        )["scopes"]
        for q in fixture["queries"]
    }
    arms["harness-domain+keywords-filenames"] = (
        "Shipped domain mode with keyword labels, then module names as weak domain evidence",
        *with_scopes(fixture, filename_scopes),
    )
    return arms


def run(
    predictions: list[str],
    export_path: Path | None,
    qualifiers: list[str] = (),
    seed: int = memory_world.SEED,
    built: bool = False,
) -> dict:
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

    arms = builtin_arms(fixture)
    if built:
        arms |= built_arms(fixture)
    for name, (description, delivered, latency) in arms.items():
        add(name, description, delivered, latency)
    for spec in predictions:
        name, separator, path = spec.partition("=")
        if not separator or not name or name in report["scores"]:
            raise ValueError("Give each prediction file a distinct NAME=PATH.")
        data = json.loads(Path(path).read_text())
        if data.get("fixture_sha256") != fixture["fixture_sha256"]:
            raise ValueError(f"The fixture differs for {name}.")
        if (
            not isinstance(data.get("configuration"), str)
            or not data["configuration"].strip()
        ):
            raise ValueError(f"Supply a configuration description for {name}.")
        add(
            name,
            data["configuration"],
            data["delivered"],
            data.get("median_lookup_ms"),
            data.get("metrics"),
        )
    for spec in qualifiers:
        name, separator, path = spec.partition("=")
        arm = f"harness-domain+{name}"
        if not separator or not name or arm in report["scores"]:
            raise ValueError("Give each qualifier label file a distinct NAME=PATH.")
        data = json.loads(Path(path).read_text())
        if data.get("fixture_sha256") != fixture["fixture_sha256"]:
            raise ValueError(f"The fixture differs for {name}.")
        labels = data["query_labels"]
        queries = fixture["queries"]
        screen_qualifier.validate(name, labels, fixture, queries)
        delivered, latency = with_scopes(
            fixture, {k: v["scopes"] for k, v in labels.items()}
        )
        add(
            arm,
            f"Shipped domain mode with labels from {data['configuration']}",
            delivered,
            latency,
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--export", type=Path, help="Write the predictor input with dev labels only."
    )
    parser.add_argument(
        "--predictions", metavar="NAME=PATH", action="append", default=[]
    )
    parser.add_argument(
        "--track",
        type=Path,
        help="Also write a compact copy without per-query rows, for results/.",
    )
    parser.add_argument(
        "--qualifier",
        metavar="NAME=PATH",
        action="append",
        default=[],
        help="Run domain retrieval with query labels from a qualifier label file.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=memory_world.SEED,
        help="Fixture seed. Use another seed to confirm a selection on a fresh fixture.",
    )
    parser.add_argument(
        "--built",
        action="store_true",
        help="Add the built settings as arms. They need the running worker.",
    )
    args = parser.parse_args()
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    try:
        result = run(
            args.predictions, args.export, args.qualifier, args.seed, args.built
        )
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
