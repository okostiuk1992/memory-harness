"""Choose the configurations that the final report shows, and compute their live outcomes."""

from collections.abc import Callable
from typing import Any

from memory_harness.reporting.domain import leaderboard

CODING_ARMS = [
    ("off", "Memory off"),
    ("fixed", "Fixed retrieval"),
    ("rules", "MemCon, keyword labels"),
    ("laya", "MemCon + Laya"),
    ("domain", "MemCon + Laya + DDD"),
]


RETRIEVAL_FAMILIES = [
    "Memory off",
    "Shipped baseline",
    "Lexical",
    "Other shipped modes",
    "Shipped ranking, no qualifier",
    "Shipped ranking + qualifier",
    "Vector",
    "Hybrid BM25 + vector",
    "Shipped ranking + embedder check",
    "Reranker",
    "Ceiling",
]


def retrieval_family(arm: str) -> str:
    if arm == leaderboard.MEMORY_OFF:
        return "Memory off"
    if arm == "harness-domain+none":
        return "Shipped ranking, no qualifier"
    if arm == "harness-domain":
        return "Shipped baseline"
    if arm == "harness-domain-oracle-scopes":
        return "Ceiling"
    if arm.startswith(("lexical-", "fts5-", "tfidf")):
        return "Lexical"
    if arm.startswith("harness-filenames+"):
        return "Shipped ranking + embedder check"
    if arm.startswith("harness-domain+"):
        return "Shipped ranking + qualifier"
    if arm.startswith("harness-"):
        return "Other shipped modes"
    if arm.startswith("hybrid-"):
        return "Hybrid BM25 + vector"
    if arm.startswith("rerank-"):
        return "Reranker"
    return "Vector"


def dev_pick(arms: list[str], dev_value: Callable[[str], Any]) -> str:
    """Pick by the dev split, as the selection rules require. Break ties by the arm name."""
    return max(sorted(arms), key=dev_value)


def best_by_dev(rows: list[dict], metric: str) -> dict | None:
    """Pick by the dev split, as the selection rules require. Break ties by the arm name."""
    rows = sorted(rows, key=lambda r: r["arm"])
    return max(
        rows,
        key=lambda r: (
            r["dev"][metric] or 0.0,
            -(r["dev"].get("extra_per_query") or 0.0),
        ),
        default=None,
    )


def outcome_rows(rows: list[dict], passed_key: str = "pass") -> dict:
    """Compute correctness, token, and time outcomes for one configuration."""
    n = len(rows)
    passed = sum(bool(r[passed_key]) for r in rows)
    inp = sum(r["usage"]["input_tokens"] for r in rows)
    unc = sum(
        r["usage"]["input_tokens"] - r["usage"]["cached_input_tokens"] for r in rows
    )
    out = sum(r["usage"].get("output_tokens", 0) for r in rows)
    seconds: list[Any] = [r.get("seconds") for r in rows]
    memory = [
        (
            (r.get("labels") or {}).get("latency_ms")
            if "labels" in r
            else r.get("memory_ms")
        )
        for r in rows
    ]

    agent = sum(seconds) if None not in seconds else None
    overhead = sum(m or 0 for m in memory) / 1000 if None not in memory else None

    return {
        "tasks": n,
        "passed": passed,
        "rate": passed / n,
        "input_task": inp / n,
        "input_pass": inp / passed if passed else None,
        "uncached_pass": unc / passed if passed else None,
        "output_pass": out / passed if passed else None,
        "seconds_task": agent / n if agent is not None else None,
        "memory_ms": sorted(m or 0 for m in memory)[n // 2]
        if None not in memory
        else None,
        "e2e_pass": (agent + (overhead or 0)) / passed
        if agent is not None and passed
        else None,
    }


EMBEDDER_FAMILIES = (
    "Vector",
    "Hybrid BM25 + vector",
    "Shipped ranking + embedder check",
    "Reranker",
)


def impact_numbers(
    coding_tasks: list[tuple[str, list[dict]]],
) -> list[tuple[str, dict]]:
    """Return the outcomes of each live coding configuration, in the order of CODING_ARMS."""
    return [(name, outcome_rows(rows)) for name, rows in coding_tasks]
