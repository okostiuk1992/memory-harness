"""Check retrieval on museum contracts without invoking Codex or training the policy.

The check runs the frozen configuration without the worker, so the vector fallback never
runs and the result does not depend on the embedder.
"""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from mem_construct.classification.domain import catalog
from mem_construct.memory.application import store
from mem_construct.memory.domain import policy
from mem_construct.agents.interface.hooks import context
from mem_construct.memory.application.store import MODE, Store
from mem_construct.workspace.infrastructure.project import git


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


def evaluate(folder):
    root = folder / MODE
    root.mkdir()
    git(root, "init", "-q")
    (root / ".memory").mkdir()

    nodes = [{"id": s, "name": s.title()} for s in sorted({s for s, _, _ in RULES})]
    (root / ".memory/domains.json").write_text(
        json.dumps({"version": 1, "domains": nodes})
    )

    db = Store(root, folder / "state")
    try:
        db.start("owner", "Publish museum contracts.")
        for index, (scope, claim, example) in enumerate(RULES, 1):
            mid = db.submit("owner", claim, "Museum contract.", [scope], "rule")["id"]
            assert mid == index
            db.edit(
                mid,
                "verify",
                "Museum owner confirmed.",
                replaces=SUPERSEDED.get(index),
                example=example,
            )

        rows = []
        for name, queries, expected in CASES:
            labels = db.start(name, queries[0])
            events = [db.recall(name, query, str(i)) for i, query in enumerate(queries)]
            ids = [r["id"] for r in events[-1]["records"]]
            rows.append(
                {
                    "task": name,
                    "expected": expected,
                    "final_ids": ids,
                    "exact": set(ids) == set(expected),
                    "extra_records": len(set(ids) - set(expected)),
                    "missing_records": len(set(expected) - set(ids)),
                    "classifier": labels["classifier"],
                    "fallback": labels.get("fallback"),
                    "initial_context_bytes": len(context(events[0]).encode()),
                }
            )
        return rows
    finally:
        db.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        os.environ["MEMORY_SOCKET"] = str(Path(folder) / "no-worker.sock")
        runs = {MODE: evaluate(Path(folder))}
    report = {
        "fixture_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_sha256": {
            m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (store, catalog, policy)
        },
        "runs": runs,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print({mode: sum(row["exact"] for row in rows) for mode, rows in runs.items()})
