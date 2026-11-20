"""Evaluate the local classifier against fixed, human-readable software and domain labels."""

import argparse
import collections
import json
import os
import statistics
from pathlib import Path
from unittest.mock import patch

from project_memory.catalog import classify, REV

NODES = {
    "billing": {
        "name": "Billing",
        "description": "Customer payments and invoice accounting",
    },
    "refunds": {
        "name": "Refunds",
        "parent": "billing",
        "aliases": ["refund"],
        "description": "Reverse customer payments",
    },
    "shipping": {"name": "Shipping", "description": "Delivery and carrier tracking"},
}
CASES = [
    ("Fix a refund that double-credits a customer.", "fix", ["refunds"]),
    ("Add a customer refund preview.", "feature", ["refunds"]),
    (
        "Explain how we calculate a refund on a returned item.",
        "documentation",
        ["refunds"],
    ),
    ("Test the shipping carrier tracking number parser.", "test", ["shipping"]),
    (
        "Refactor the shipping estimator to remove duplication.",
        "refactor",
        ["shipping"],
    ),
    (
        "Fix disagreement between invoice totals and ledger balances.",
        "fix",
        ["billing"],
    ),
    ("Document the local setup procedure.", "documentation", ["unknown"]),
    (
        "Add a report of shipping credits and customer refunds.",
        "feature",
        ["refunds", "shipping"],
    ),
]
# These prompts avoid leading kind verbs and most catalog aliases.
# They were written before any Laya run and test whether the model adds value over keywords.
HELDOUT = [
    ("Customers get charged twice when a payment is reversed.", "fix", ["refunds"]),
    ("Labels for the carrier come out in the wrong order.", "fix", ["shipping"]),
    (
        "Let customers see how much money comes back before they send an item back.",
        "feature",
        ["refunds"],
    ),
    (
        "Ledger balances drift away from invoice totals after month end.",
        "fix",
        ["billing"],
    ),
    (
        "Write up how tracking numbers get parsed for new hires.",
        "documentation",
        ["shipping"],
    ),
    (
        "Make sure the delivery estimator handles parcels that weigh nothing.",
        "test",
        ["shipping"],
    ),
    ("The onboarding steps in the wiki are out of date.", "documentation", ["unknown"]),
    (
        "Split the invoice calculator into smaller pieces without changing behavior.",
        "refactor",
        ["billing"],
    ),
    (
        "Partial refunds should also credit the original shipping fee.",
        "feature",
        ["refunds", "shipping"],
    ),
    ("Payment receipts show the wrong currency symbol.", "fix", ["billing"]),
]
SUITES = {"original": CASES, "heldout": HELDOUT}


def scope_correct(row):
    return set(row["scopes"]) == set(row["expected_scopes"])


def summary(rows, baseline=None):
    result = {
        "revision": REV,
        "cases": rows,
        "kind_accuracy": statistics.mean(r["kind"] == r["expected_kind"] for r in rows),
        "exact_scope_accuracy": statistics.mean(scope_correct(r) for r in rows),
        # A label counts for the model only when the model produced it.
        "model_kind_correct": sum(
            r.get("kind_source") == "model" and r["kind"] == r["expected_kind"]
            for r in rows
        ),
        "model_scope_correct": sum(
            r.get("scope_source") == "model" and scope_correct(r) for r in rows
        ),
        "scope_sources": dict(
            collections.Counter(r.get("scope_source", "unrecorded") for r in rows)
        ),
        "by_type": {
            k: statistics.mean(r["kind"] == k for r in rows if r["expected_kind"] == k)
            for k in sorted({r["expected_kind"] for r in rows})
        },
        "fallback_rate": statistics.mean(r["classifier"] != "laya" for r in rows),
        "first_request_ms": rows[0]["latency_ms"],
        "warm_median_ms": statistics.median(r["latency_ms"] for r in rows[1:]),
    }
    if baseline is not None:
        result["keyword_kind_accuracy"] = statistics.mean(
            r["kind"] == r["expected_kind"] for r in baseline
        )
        result["keyword_scope_accuracy"] = statistics.mean(
            scope_correct(r) for r in baseline
        )
        result["cases_model_fixed"] = sum(
            (r["kind"] == r["expected_kind"] and scope_correct(r))
            and not (b["kind"] == b["expected_kind"] and scope_correct(b))
            for r, b in zip(rows, baseline)
        )
        result["cases_model_broke"] = sum(
            (b["kind"] == b["expected_kind"] and scope_correct(b))
            and not (r["kind"] == r["expected_kind"] and scope_correct(r))
            for r, b in zip(rows, baseline)
        )
    return result


def keyword_labels(text, mode):
    with patch.dict(os.environ, {"MEMORY_CLASSIFIER": "rules"}):
        return classify(text, NODES, mode)


def evaluate(compare=False, suite="original"):
    modes = ("laya", "domain") if compare else ("domain",)
    rows = {mode: [] for mode in modes}
    baseline = {mode: [] for mode in modes}
    for index, (text, kind, domains) in enumerate(SUITES[suite]):
        order = reversed(modes) if index % 2 else modes
        for mode in order:
            expected = {
                "prompt": text,
                "expected_kind": kind,
                "expected_scopes": domains,
            }
            rows[mode].append({**expected, **classify(text, NODES, mode)})
            baseline[mode].append({**expected, **keyword_labels(text, mode)})
    if compare:
        return {mode: summary(rows[mode], baseline[mode]) for mode in modes}
    return summary(rows["domain"], baseline["domain"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument(
        "--compare",
        action="store_true",
        help="Alternate task-only and domain classification on the same prompts.",
    )
    p.add_argument(
        "--suite",
        choices=sorted(SUITES),
        default="original",
        help="Select the original eight prompts or the held-out prompts.",
    )
    args = p.parse_args()
    result = evaluate(args.compare, args.suite)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2))
    print(args.output)
