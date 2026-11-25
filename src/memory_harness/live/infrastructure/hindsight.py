"""Retain a shared history in Hindsight and recall from it once."""

import time
from typing import Any

from memory_harness.live.infrastructure.http_json import json_request

RETAIN_TIMEOUT_SECONDS = 360
RECALL_BUDGET = "mid"
RECALL_MAX_TOKENS = 768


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
