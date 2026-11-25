"""Score the records that a retrieval arm delivers for each query of the memory world.

Abstention counts: a query without expected records scores exact when the arm delivers
nothing. The export holds labels for dev queries only. The headline scores use the test split.
"""

import statistics
from typing import Any

TYPES = ("id", "named", "alias", "paraphrase", "file", "multi", "none", "none_related")
MAX_DELIVERED = 3


def export(fixture: dict[str, Any]) -> dict[str, Any]:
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


def record_text(record: dict[str, Any]) -> str:
    return record["text"] + ("\n" + record["example"] if record["example"] else "")


def score(
    fixture: dict[str, Any], delivered: dict[str, list[int]]
) -> list[dict[str, Any]]:
    """Score delivered sets by split and query type."""
    records = {r["id"]: r for r in fixture["records"]}
    queries = {q["id"]: q for q in fixture["queries"]}

    if delivered.keys() != queries.keys():
        raise ValueError("Deliver a record list for every query exactly once.")
    rows: list[dict[str, Any]] = []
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


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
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


def breakdown(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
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


def outcome_bits(rows: list[dict[str, Any]], key: str = "exact") -> dict[str, str]:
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


def compact(report: dict[str, Any]) -> dict[str, Any]:
    """Drop the per-query rows. Keep the outcome strings for paired comparisons."""
    out = {k: v for k, v in report.items() if k != "cases"}
    out["note"] = (
        "Per-query rows are omitted. The outcomes field keeps exact-packet results per query "
        "in query ID order. Run `make screen` to regenerate the rows from the deterministic fixture."
    )
    return out


def new_report(fixture: dict[str, Any], protocol: dict[str, Any]) -> dict[str, Any]:
    """Return an empty screen report. protocol holds the run facts after the fixture hash."""
    return {
        "suite": "retrieval-screen",
        "protocol": {"fixture_sha256": fixture["fixture_sha256"], **protocol},
        "configurations": {},
        "scores": {},
        "detail": {},
        "cases": {},
        "outcomes": {},
    }


def add_arm(
    report: dict[str, Any],
    fixture: dict[str, Any],
    name: str,
    description: str,
    delivered: dict[str, list[int]],
    latency: float | None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Score the deliveries of one arm and add its rows and scores to the report."""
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
