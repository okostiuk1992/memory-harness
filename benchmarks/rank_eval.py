"""Compare initial ranking on verified project records without invoking Codex."""

import argparse
import hashlib
import json
import platform
import sqlite3
import statistics
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from retrieval import CASES, RULES, SUPERSEDED

from project_memory.catalog import terms
from project_memory.store import INSTRUCTION_WORDS, STOP_WORDS


def keywords(text: str) -> set[str]:
    return set(terms(text)) - STOP_WORDS - INSTRUCTION_WORDS


def corpus() -> dict[int, str]:
    return {
        index: f"{claim}\n{example}"
        for index, (_, claim, example) in enumerate(RULES, 1)
        if index not in SUPERSEDED.values()
    }


def lexical_index(records: dict[int, str], limit: int) -> Callable[[str], list[int]]:
    words = {record_id: keywords(text) for record_id, text in records.items()}

    def search(query: str) -> list[int]:
        requested = keywords(query)
        ranks = sorted((-len(requested & tokens), key) for key, tokens in words.items())
        return [key for score, key in ranks if score < 0][:limit]

    return search


def sqlite_index(
    db: sqlite3.Connection, records: dict[int, str], limit: int
) -> Callable[[str], list[int]]:
    db.execute("CREATE VIRTUAL TABLE corpus USING fts5(text)")
    db.executemany("INSERT INTO corpus(rowid, text) VALUES (?, ?)", records.items())

    def search(query: str) -> list[int]:
        match = " OR ".join(f'"{word}"' for word in sorted(keywords(query)))
        if not match:
            return []
        rows = db.execute(
            "SELECT rowid FROM corpus WHERE corpus MATCH ? ORDER BY bm25(corpus), rowid LIMIT ?",
            (match, limit),
        )
        return [row[0] for row in rows]

    return search


def metrics(
    cases: dict, ranked: dict, records: dict[int, str], limit: int
) -> tuple[dict, list]:
    if cases.keys() != ranked.keys():
        raise ValueError("Rankings must cover every query exactly once.")
    rows = []
    for name, expected in cases.items():
        ids = ranked[name]
        if (
            not isinstance(ids, list)
            or any(type(record) is not int or record not in records for record in ids)
            or len(ids) > limit
            or len(ids) != len(set(ids))
        ):
            raise ValueError(f"The rankings contain invalid record IDs for {name}.")
        needed, selected = set(expected), set(ids)
        first = next((i for i, record in enumerate(ids, 1) if record in needed), None)
        rows.append(
            {
                "task": name,
                "ranked_ids": ids,
                "expected": expected,
                "exact": selected == needed,
                "missing": len(needed - selected),
                "extra": len(selected - needed),
                "reciprocal_rank": (1 / first if first else 0.0) if expected else None,
                "context_bytes": sum(len(records[record].encode()) for record in ids),
            }
        )
    positive = [
        row["reciprocal_rank"] for row in rows if row["reciprocal_rank"] is not None
    ]
    return {
        "trials": len(rows),
        "exact": sum(row["exact"] for row in rows),
        "missing_records": sum(row["missing"] for row in rows),
        "extra_records": sum(row["extra"] for row in rows),
        "mean_reciprocal_rank": statistics.fmean(positive) if positive else None,
        "context_bytes": sum(row["context_bytes"] for row in rows),
    }, rows


def run(
    limit: int, repeats: int, predictions: list[str], export: Path | None = None
) -> dict:
    records = corpus()
    queries = {name: queries[-1] for name, queries, _ in CASES}
    expected = {name: ids for name, _, ids in CASES}
    fixture = hashlib.sha256(
        json.dumps([records, queries, expected], sort_keys=True).encode()
    ).hexdigest()
    if export:
        data = {
            "fixture_sha256": fixture,
            "records": records,
            "queries": queries,
            "limit": limit,
        }
        export.write_text(json.dumps(data, indent=2) + "\n")
    report = {
        "suite": "initial-ranking",
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol": {
            "fixture_sha256": fixture,
            "limit": limit,
            "repeats": repeats,
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "host": [platform.system(), platform.machine()],
        },
        "configurations": {
            "lexical-scan": "Keyword overlap",
            "sqlite-fts5": "SQLite BM25",
        },
        "scores": {},
        "cases": {},
    }

    def record(name: str, ranked: dict, timings: list[int]) -> None:
        scores, rows = metrics(expected, ranked, records, limit)
        scores["median_lookup_us"] = (
            statistics.median(timings) / 1000 if timings else None
        )
        report["scores"][name] = scores
        report["cases"][name] = rows

    with closing(sqlite3.connect(":memory:")) as db:
        for name, search in (
            ("lexical-scan", lexical_index(records, limit)),
            ("sqlite-fts5", sqlite_index(db, records, limit)),
        ):
            ranked = {key: search(query) for key, query in queries.items()}
            timings = []
            for _ in range(repeats):
                for query in queries.values():
                    start = time.perf_counter_ns()
                    search(query)
                    timings.append(time.perf_counter_ns() - start)
            record(name, ranked, timings)
    for spec in predictions:
        name, separator, path = spec.partition("=")
        if not separator or not name or name in report["scores"]:
            raise ValueError("Give each prediction file a distinct NAME=PATH.")
        data = json.loads(Path(path).read_text())
        if data["fixture_sha256"] != fixture or data["limit"] != limit:
            raise ValueError(f"The fixture or ranking limit differs for {name}.")
        if (
            not isinstance(data["configuration"], str)
            or not data["configuration"].strip()
        ):
            raise ValueError(f"Supply a configuration description for {name}.")
        report["configurations"][name] = data["configuration"]
        record(name, data["ranked_ids"], [])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=40)
    parser.add_argument("--export-queries", type=Path)
    parser.add_argument(
        "--predictions", metavar="NAME=PATH", action="append", default=[]
    )
    args = parser.parse_args()
    if min(args.limit, args.repeats) < 1:
        parser.error("Use a positive ranking limit and repeat count.")
    try:
        report = run(args.limit, args.repeats, args.predictions, args.export_queries)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
