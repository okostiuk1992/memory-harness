"""The first delivery of a replayed live case."""

from typing import Any, TypedDict

# The name of the frozen configuration. The reports key the deliveries by it.
PRESET = "harness-filenames+minilm-l6-guarded"


class DeliveredCase(TypedDict):
    case: str
    delivered: list[int]
    action: str
    scopes: list[str]
    scope_source: str
    vector_scores: dict[str, Any]


def delivered_case(
    task_id: str, labels: dict[str, Any], recalled: dict[str, Any]
) -> DeliveredCase:
    return {
        "case": task_id,
        "delivered": [r["id"] for r in recalled["records"]],
        "action": recalled["action"],
        "scopes": labels["scopes"],
        "scope_source": labels["scope_source"],
        "vector_scores": recalled.get("vector_scores", {}),
    }


def cases_with_records(cases: list[DeliveredCase]) -> int:
    return sum(bool(case["delivered"]) for case in cases)
