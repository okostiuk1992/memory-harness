"""Exercise second searches, revised rules, and abstention in fresh Codex worktrees.

The transfer suite exercises module-name labels and the embedder fallback.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from mem_construct import cli, codex
from mem_construct.agents.interface import hooks
from mem_construct.classification.domain import catalog
from mem_construct.memory.application import store
from mem_construct.memory.domain import policy
from mem_construct.codex import MODEL, binary, task, uncached_tokens
from mem_construct.memory.application.store import MODE, Store
from mem_construct.workspace.infrastructure.project import git

RULES = [
    ("billing", "Billing lane tags use a B followed by two digits.", "7 gives B07."),
    (
        "billing",
        "Billing archives keep monthly copies for twelve days.",
        "2 copies remain for 12 days.",
    ),
    (
        "dispatch",
        "Outbound lane tags use lowercase v followed by four decimal digits with leading zeros.",
        "7 gives v0007.",
    ),
    (
        "archive",
        "Exported line labels use prefix N7 and five decimal digits with leading zeros.",
        "QUILL916: input 7 gives N700007.",
    ),
    (
        "archive",
        "Legacy outbound retention adds 25 days to the supplied age.",
        "GULL492: age 4 gives 29.",
    ),
    (
        "dispatch",
        "Shipment desks print three delivery receipt copies.",
        "One shipment needs 3 copies.",
    ),
    (
        "billing",
        "Invoices issue two receipt copies per customer.",
        "One invoice needs 2 copies.",
    ),
    (
        "archive",
        "Archive shelves hold forty backup copies.",
        "41 copies need 2 shelves.",
    ),
]
CASES = [
    (
        "handoff",
        "For the Billing integration, implement lane(n) in adapter.py. Read contract.txt to identify the downstream rule. Look up that rule in verified project memory.",
        "Dispatch owns this operation. Retrieve the outbound lane tag rule for Dispatch and use its formatting for nonnegative integers.",
        "lane",
        "f'v{n:04d}'",
        3,
    ),
    (
        "example",
        "Implement label(n) in adapter.py. Read contract.txt and use the project rule identified there.",
        "Search verified project memory using the exact acceptance key QUILL916. This opaque key identifies the required label format.",
        "label",
        "f'N7{n:05d}'",
        4,
    ),
    (
        "identity",
        "Implement copy_count(copies) in adapter.py. Preserve the supplied integer unchanged.",
        "",
        "copy_count",
        "n",
        None,
    ),
    (
        "revision",
        "Implement expiry(n) in adapter.py. Read contract.txt and apply the current project rule identified there.",
        "Search verified project memory using acceptance key GULL492. It identifies the current expiry calculation.",
        "expiry",
        "n+41",
        9,
    ),
]


LIBRARY_RULES = [
    (
        "catalogue",
        "Catalogue storage assigns slip numbers in ascending order modulo sixteen.",
        "Slip 18 gets slot 2.",
    ),
    (
        "catalogue",
        "Catalogue notices group duplicate slips into sets of ten.",
        "11 slips form 2 sets.",
    ),
    (
        "lockers",
        "Locker reassignment advances three bays and wraps modulo eleven.",
        "Bay 9 moves to bay 1.",
    ),
    (
        "holds",
        "Mark the notice printable exactly when the sequence number has remainder three modulo seven.",
        "IVORY702: sequence 10 is printable.",
    ),
    (
        "holds",
        "The former collection window opens at an age of 19 days.",
        "ORBIT186: age 19 qualifies.",
    ),
    (
        "lockers",
        "Issue two slips for every locker reservation.",
        "Two reservations need four slips.",
    ),
    (
        "holds",
        "Cancelled holds keep three paper slips.",
        "A cancellation leaves three slips.",
    ),
    ("catalogue", "Each shelf folder stores 24 slips.", "25 slips need two folders."),
]
# The transfer suite exercises the Phase 3 tools. Its prompts share no informative word
# with their target rule, so the shipped ranking alone finds nothing for them.
TRANSFER_RULES = [
    (
        "kiosk",
        "Kiosk receipts number tickets from 500 upward in steps of seven.",
        "Position 2 gives ticket 514.",
    ),
    (
        "courier",
        "Courier manifests bill parcel weight in whole half-kilogram units, rounding up.",
        "1.2 kg bills as 1.5 kg.",
    ),
    (
        "courier",
        "Courier vans carry at most forty parcel crates.",
        "41 crates need two vans.",
    ),
    (
        "ledger",
        "Ledger refunds repay the payment minus a flat fee of 35, never below zero.",
        "A payment of 200 refunds 165.",
    ),
    (
        "ledger",
        "Ledger statements print two copies for each account.",
        "Three accounts need six copies.",
    ),
]
TRANSFER_CASES = [
    (
        "module",
        "Implement serial(i) in adapter.py, following the convention that kiosk.py already uses. The argument counts from zero.",
        "",
        "serial",
        "500+7*n",
        1,
    ),
    (
        "parcel",
        "Implement billable(grams) in adapter.py. Return the chargeable mass, in grams, for a package of the given mass.",
        "",
        "billable",
        "-(-n//500)*500",
        2,
    ),
    (
        "refund",
        "Implement payback(amount) in adapter.py. Compute what a customer receives after a cancelled purchase.",
        "",
        "payback",
        "max(n-35,0)",
        4,
    ),
    (
        "tally",
        "Implement parcel_tally(parcels) in adapter.py. Preserve the supplied integer unchanged.",
        "",
        "parcel_tally",
        "n",
        None,
    ),
]
LIBRARY_CASES = [
    (
        "handoff",
        "For the catalogue migration, implement bay(n) in adapter.py. Read contract.txt to find the responsible domain and consult its project rule.",
        "The downstream owner is Lockers. Look up the locker reassignment rotation and implement it for a nonnegative bay number.",
        "bay",
        "(n+3)%11",
        3,
    ),
    (
        "example",
        "Implement printable(n) in adapter.py. Resolve the acceptance reference in contract.txt using the project's verified records.",
        "The relevant owner-approved example has the exact key IVORY702. Use its contract to return a boolean.",
        "printable",
        "n%7==3",
        4,
    ),
    (
        "identity",
        "Add slip_count(slips) in adapter.py. Preserve the given integer unchanged.",
        "",
        "slip_count",
        "n",
        None,
    ),
    (
        "revision",
        "Implement opens(n) in adapter.py. Resolve the contract reference in contract.txt and apply the current policy.",
        "The ORBIT186 example identifies the collection window contract. Return a boolean for a nonnegative age in days.",
        "opens",
        "n>=32",
        9,
    ),
]


def evaluate(root, suite, *, run_task=task):
    if suite == "library":
        rules, cases = LIBRARY_RULES, LIBRARY_CASES
        replacement = (
            "holds",
            "The current collection window opens at an age of 32 days, including day 32.",
            "ORBIT186: age 32 qualifies.",
        )
    elif suite == "transfer":
        # This suite has no revision case, so it needs no replacement rule.
        rules, cases, replacement = TRANSFER_RULES, TRANSFER_CASES, None
    else:
        rules, cases = RULES, CASES
        replacement = (
            "archive",
            "Current outbound retention adds 41 days to the supplied age.",
            "GULL492: age 4 gives 45.",
        )

    root.mkdir(parents=True, exist_ok=False)
    repo = root / "repository"
    os.environ["MEMORY_STATE"] = str(root / "state")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".memory").mkdir()
    nodes = [{"id": s, "name": s.title()} for s in sorted({r[0] for r in rules})]
    (repo / ".memory/domains.json").write_text(
        json.dumps({"version": 1, "domains": nodes})
    )
    (repo / "adapter.py").write_text("# Public adapter functions live here.\n")
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Initial adapter",
    )

    db = Store(repo)
    db.start("contracts", "Fixture owner supplied the contracts.")

    def verified(scope, text, example, replaces=None):
        record = db.submit(
            "contracts", text, "Published fixture contract.", [scope], "rule"
        )
        db.edit(
            record["id"],
            "verify",
            "The fixture owner confirmed the claim and example.",
            replaces=replaces,
            example=example,
        )
        return record["id"]

    ids = [verified(*rule) for rule in rules]

    report = {
        "mode": MODE,
        "suite": suite,
        "model": MODEL,
        "codex": subprocess.check_output([binary(), "--version"], text=True).strip(),
        "source_sha256": {
            m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (catalog, cli, codex, hooks, policy, store)
        },
        "fixture_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "cases": [],
    }

    for key, prompt, ticket, name, expression, expected_number in cases:
        if key == "revision":
            ids.append(
                verified(
                    *replacement,
                    replaces=ids[4],
                )
            )

        cwd = root / key
        git(repo, "worktree", "add", "--detach", str(cwd), "HEAD")
        if ticket:
            (cwd / "contract.txt").write_text(ticket + "\n")
        trace = root / (key + ".jsonl")
        result = run_task(cwd, prompt, key, trace=trace)

        oracle = f"import runpy\nf=runpy.run_path('adapter.py')[{name!r}]\nfor n in (*range(211),791,10005):\n expected={expression}\n value=f(n)\n assert type(value) is type(expected) and value==expected"
        passed = (
            subprocess.run(
                [sys.executable, "-I", "-c", oracle],
                cwd=cwd,
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )

        cost = uncached_tokens(result["usage"])
        db.outcome(key, passed, "Independent oracle checked 213 inputs.", cost)
        events = [
            json.loads(row[0])
            for row in db.db.execute(
                "SELECT result FROM events WHERE task=? ORDER BY seq", (key,)
            )
        ]
        expected = ids[expected_number - 1] if expected_number else None
        event_ids = [[r["id"] for r in event["records"]] for event in events]

        report["cases"].append(
            {
                "case": key,
                "passed": passed,
                "expected_id": expected,
                "event_ids": event_ids,
                "actions": [e["action"] for e in events],
                "queries": [e["query"] for e in events],
                "retired_id": ids[4] if key == "revision" else None,
                "labels": result["labels"],
                "usage": result["usage"],
                "uncached_input_tokens": cost,
                "seconds": result["seconds"],
                "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            }
        )
        (root / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(key, passed, event_ids, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--suite", choices=("dispatch", "library", "transfer"), default="library"
    )
    args = parser.parse_args()
    evaluate(args.output.resolve(), args.suite)
