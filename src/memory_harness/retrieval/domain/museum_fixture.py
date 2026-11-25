"""The museum contracts and the queries of the offline retrieval check.

Each case lists every record that its last query requires.
"""

from typing import Any

RULES = [
    (
        "loans",
        "Courier deposits expire after 23 calendar days.",
        "Deposit 6 closes on day 29.",
    ),
    (
        "loans",
        "Return loaned objects in groups of four crates.",
        "Nine crates require three groups.",
    ),
    (
        "conservation",
        "Store wax objects below eighteen degrees.",
        "MOTH583: 17 degrees is acceptable.",
    ),
    (
        "conservation",
        "The old humidity alarm starts at fifty percent.",
        "CEDAR274: 50 triggers the alarm.",
    ),
    (
        "exhibitions",
        "Gallery labels use the accession prefix XF.",
        "Object 72 receives XF72.",
    ),
    ("exhibitions", "Stack empty crates in pairs.", "Five crates need three stacks."),
    ("loans", "Number each crate before loading.", "The first crate gets number one."),
    (
        "conservation",
        "The current humidity alarm starts at forty percent.",
        "CEDAR274: 40 triggers the alarm.",
    ),
]
SUPERSEDED = {8: 4}

# Each scenario specifies all required records for its last query.
CASES = [
    ("deposit", ["What is the courier deposit deadline?"], [1]),
    ("label", ["Retrieve the gallery accession prefix."], [5]),
    ("wax", ["Implement a calibration check.", "MOTH583"], [3]),
    ("alarm", ["Identify the sensor configuration.", "CEDAR274"], [8]),
    (
        "handoff",
        ["Update the Loans adapter.", "@domain(conservation) wax objects"],
        [3],
    ),
    (
        "joint",
        [
            "Find the courier deposit deadline and gallery accession prefix for @domain(loans) and @domain(exhibitions)."
        ],
        [1, 5],
    ),
    (
        "counter",
        ["Implement crate_count(crates). Preserve the supplied integer unchanged."],
        [],
    ),
    ("unrelated", ["Compute the median of three floats."], []),
    ("superseded_contract", ["Find the current rule for case CEDAR274."], [8]),
    ("cross_domain_prefix", ["Find the exhibitions gallery accession prefix XF."], [5]),
    ("self_contained_logging", ["Add logging. Keep behavior unchanged."], []),
]

OWNER_TASK = "owner"
OWNER_PROMPT = "Publish museum contracts."
CONTRACT_EVIDENCE = "Museum contract."
OWNER_VERDICT = "Museum owner confirmed."
RULE_KIND = "rule"


def museum_catalog() -> dict[str, Any]:
    """Return the domain catalog: one domain for each scope of the rules."""
    nodes = [{"id": s, "name": s.title()} for s in sorted({s for s, _, _ in RULES})]
    return {"version": 1, "domains": nodes}


def case_row(
    name: str,
    expected: list[int],
    final_ids: list[int],
    labels: dict[str, Any],
    initial_context_bytes: int,
) -> dict[str, Any]:
    """Score the records that the last query of a case delivered."""
    return {
        "task": name,
        "expected": expected,
        "final_ids": final_ids,
        "exact": set(final_ids) == set(expected),
        "extra_records": len(set(final_ids) - set(expected)),
        "missing_records": len(set(expected) - set(final_ids)),
        "classifier": labels["classifier"],
        "fallback": labels.get("fallback"),
        "initial_context_bytes": initial_context_bytes,
    }
