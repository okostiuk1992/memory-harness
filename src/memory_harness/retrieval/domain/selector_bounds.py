"""Bound what a judge of applicability can add to an arm, from its screen cases.

Exact means that the delivered set equals the expected set.
"""

from collections import Counter
from typing import Any

ARM = "harness-filenames+minilm-l6-guarded"
EMBEDDERS = ("minilm-l6", "gte-small", "bge-small")


def bounds(
    cases: list[dict[str, Any]], top3: dict[str, dict[str, list[int]]]
) -> dict[str, Any]:
    """Return the failures and the bounds for the cases of one split."""
    exact = sum(c["exact"] for c in cases)
    verifier = sum(set(c["expected"]) <= set(c["delivered"]) for c in cases)
    paraphrases = [c for c in cases if c["type"] == "paraphrase"]
    related = [c for c in cases if c["type"] == "none_related" and c["delivered"]]

    result: dict[str, Any] = {
        "queries": len(cases),
        "exact": exact,
        "failures": dict(Counter(c["type"] for c in cases if not c["exact"])),
        "type_totals": dict(Counter(c["type"] for c in cases)),
        "perfect_verifier_exact": verifier,
        "related_no_memory_with_a_record": len(related),
        "selector": {},
    }

    for name, delivered in top3.items():
        pool = sum(
            set(c["expected"]) <= set(c["delivered"]) | set(delivered[c["query"]])
            for c in cases
        )
        result["selector"][name] = {
            "perfect_selector_exact": pool,
            "paraphrase_top3_hits": sum(
                set(c["expected"]) <= set(delivered[c["query"]]) for c in paraphrases
            ),
            "paraphrases": len(paraphrases),
            "related_top1_agrees": sum(
                delivered[c["query"]][0] in c["delivered"] for c in related
            ),
        }

    return result
