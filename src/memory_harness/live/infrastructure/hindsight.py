"""Retain a shared history in Hindsight, recall from it once, and read its model usage."""

import time
from collections.abc import Callable
from typing import Any, TypedDict
from urllib.parse import quote, urlencode

from memory_harness.live.infrastructure.http_json import json_request

RETAIN_TIMEOUT_SECONDS = 360
RECALL_BUDGET = "mid"
RECALL_MAX_TOKENS = 768

# Consolidation runs in the background after a retain. Wait for it before reading the usage.
OPEN_OPERATION_STATES = ("pending", "processing")
OPERATIONS_WAIT_SECONDS = 900
OPERATIONS_POLL_SECONDS = 5
# Hindsight writes its trace rows in batches every 0.5 seconds.
TRACE_FLUSH_SECONDS = 2
# Only chat-model calls cost API tokens. Embedding and rerank calls run locally.
USAGE_QUERY = {"period": "30d", "call_type": "llm", "split_by": "operation"}


class OperationUsage(TypedDict):
    calls: int
    total_tokens: int


class HindsightUsage(TypedDict):
    """The chat-model calls of one bank: retain extraction and background consolidation."""

    calls: int
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    thoughts_tokens: int
    total_tokens: int
    operations: dict[str, OperationUsage]
    # Days that Hindsight keeps its trace rows. None: it keeps them.
    retention_days: int | None


def hindsight_recall(
    endpoint: str,
    bank: str,
    records: list[dict[str, Any]],
    query: str,
    query_timestamp: str,
) -> dict[str, Any]:
    path = f"{endpoint}/v1/default/banks/{bank}/memories"
    start = time.monotonic()
    retained = json_request(
        path,
        {
            "items": [
                {
                    "content": item["text"],
                    "document_id": item["id"],
                    "timestamp": item["merged_at"],
                }
                for item in records
            ],
            "async": False,
        },
        timeout=RETAIN_TIMEOUT_SECONDS,
    )
    if not retained["success"] or retained["items_count"] != len(records):
        raise RuntimeError("Hindsight did not retain the shared history.")

    prep_time = time.monotonic() - start
    start = time.monotonic()
    result = json_request(
        path + "/recall",
        {
            "query": query,
            "query_timestamp": query_timestamp,
            "budget": RECALL_BUDGET,
            "max_tokens": RECALL_MAX_TOKENS,
        },
    )

    return {
        "records": [item["text"] for item in result["results"]],
        "bank": bank,
        "retain_usage": retained.get("usage"),
        "prepare_seconds": round(prep_time, 3),
        "recall_seconds": round(time.monotonic() - start, 3),
    }


def bank_path(endpoint: str, bank: str) -> str:
    return f"{endpoint}/v1/default/banks/{quote(bank, safe='')}"


def count(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Hindsight reported an invalid {name}: {value!r}.")
    return value


def open_operations(endpoint: str, bank: str) -> int:
    total = 0
    for state in OPEN_OPERATION_STATES:
        query = urlencode({"status": state, "limit": 1})
        listed = json_request(f"{bank_path(endpoint, bank)}/operations?{query}")
        total += count(listed.get("total"), "operation count")
    return total


def wait_for_operations(
    endpoint: str,
    bank: str,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Wait until the bank has no pending or running operation."""
    deadline = clock() + OPERATIONS_WAIT_SECONDS
    while open_operations(endpoint, bank):
        if clock() >= deadline:
            raise RuntimeError(
                f"Hindsight bank {bank} still had open operations after "
                f"{OPERATIONS_WAIT_SECONDS} seconds."
            )
        sleep(OPERATIONS_POLL_SECONDS)
    sleep(TRACE_FLUSH_SECONDS)


def usage_from_stats(stats: dict[str, Any]) -> HindsightUsage:
    """Add the time buckets of an llm-requests stats response."""
    buckets = stats.get("buckets")
    if not isinstance(buckets, list):
        raise ValueError("Hindsight returned LLM request stats without buckets.")
    retention = stats.get("retention_days")
    usage: HindsightUsage = {
        "calls": 0,
        "input_tokens": 0,
        "cached_tokens": 0,
        "output_tokens": 0,
        "thoughts_tokens": 0,
        "total_tokens": 0,
        "operations": {},
        "retention_days": None if retention is None else count(retention, "retention"),
    }

    for bucket in buckets:
        tokens = bucket.get("tokens")
        if not isinstance(tokens, dict):
            raise ValueError("Hindsight returned a stats bucket without tokens.")
        usage["calls"] += count(bucket.get("total"), "call count")
        usage["input_tokens"] += count(tokens.get("input"), "input token count")
        usage["cached_tokens"] += count(tokens.get("cached"), "cached token count")
        usage["output_tokens"] += count(tokens.get("output"), "output token count")
        # Servers before reasoning usage omit this field.
        usage["thoughts_tokens"] += count(
            tokens.get("thoughts") or 0, "reasoning count"
        )
        usage["total_tokens"] += count(tokens.get("total"), "total token count")

        for operation, sums in (bucket.get("series") or {}).items():
            known = usage["operations"].setdefault(
                str(operation), {"calls": 0, "total_tokens": 0}
            )
            known["calls"] += count(sums.get("calls"), "operation call count")
            known["total_tokens"] += count(sums.get("tokens"), "operation token count")
    return usage


def hindsight_bank_usage(
    endpoint: str,
    bank: str,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> HindsightUsage:
    """Wait for the background work of the bank, then add the tokens of its model calls."""
    wait_for_operations(endpoint, bank, clock, sleep)
    query = urlencode(USAGE_QUERY)
    stats = json_request(f"{bank_path(endpoint, bank)}/llm-requests/stats?{query}")
    if not isinstance(stats, dict):
        raise ValueError("Hindsight returned LLM request stats that are not an object.")
    return usage_from_stats(stats)
