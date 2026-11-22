"""Compare coding agents on new tasks that share a store of competing rules."""

import argparse
import hashlib
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

from project_memory import catalog, cli, codex, policy, store
from project_memory.codex import MODEL, binary, task
from project_memory.store import Store, git

RULES = [
    (
        "cartons",
        "A carton dispatch requires one carton per six units, including a partially filled last carton.",
        "7 dispatch units require 2 cartons.",
    ),
    (
        "trays",
        "The tray service releases only full trays. Each tray holds nine units.",
        "10 service units release 1 tray.",
    ),
    (
        "cartons",
        "A carton label sheet contains 13 printed carton labels.",
        "14 printed carton labels use 2 sheets.",
    ),
    (
        "trays",
        "A tray wash cycle accepts four empty trays at once.",
        "5 empty trays require 2 wash cycles.",
    ),
    (
        "returns",
        "A return carton collects twelve damaged units before dispatch.",
        "12 damaged units fill 1 return carton.",
    ),
    (
        "returns",
        "A return tray holds thirteen returned units.",
        "13 returned units fill 1 return tray.",
    ),
    (
        "labels",
        "Carton dispatch manifests print a copy for each batch of eight labels.",
        "9 manifest labels require 2 copies.",
    ),
    (
        "labels",
        "Tray service labels come in rolls of twenty.",
        "21 service labels require 2 rolls.",
    ),
]
CASES = [
    (
        "carton",
        "Implement carton_count(units) for carton dispatch in capacity.py. Return the number of cartons needed for nonnegative units.",
        [0],
    ),
    (
        "tray",
        "Implement tray_count(units) for tray service in capacity.py. Return the number of trays released for nonnegative units.",
        [1],
    ),
    (
        "both",
        "Add dispatch_plan(units) in capacity.py. Return a tuple with the cartons needed for carton dispatch and the trays released for tray service.",
        [0, 1],
    ),
    (
        "identity",
        "Add scanned_units(units) in capacity.py. Return the original nonnegative integer unchanged.",
        [],
    ),
]
DISPATCH_CHECKS = {
    "carton": ("carton_count(n)", "(n+5)//6"),
    "tray": ("tray_count(n)", "n//9"),
    "both": ("dispatch_plan(n)", "((n+5)//6,n//9)"),
    "identity": ("scanned_units(n)", "n"),
}
PRINT_RULES = [
    (
        "posters",
        "A poster press assigns the oversize stock code XL at widths of 37 cm or greater. Smaller posters use code S.",
        "A 37 cm poster uses XL.",
    ),
    (
        "banners",
        "A banner proof requires manual approval when its run exceeds 43 copies. Shorter runs and runs of exactly 43 clear automatically.",
        "A 44-copy banner run requires manual approval.",
    ),
    (
        "posters",
        "A poster proof sheet uses the archive label P for runs over 67 copies.",
        "68 poster proof copies use archive label P.",
    ),
    (
        "banners",
        "The banner press selects wide stock for widths of at least 52 cm.",
        "A 51 cm banner uses regular stock.",
    ),
    (
        "tickets",
        "The ticket press labels stock XL for widths over 27 cm.",
        "A 27 cm ticket uses standard stock.",
    ),
    (
        "tickets",
        "Ticket proof approval becomes manual for runs over 19 copies.",
        "20 ticket copies need manual approval.",
    ),
    (
        "brochures",
        "Brochure stock labels use S for widths below 45 cm.",
        "A 40 cm brochure uses S.",
    ),
    (
        "brochures",
        "A brochure proof requires manual approval at 30 copies or more.",
        "30 brochure copies need manual approval.",
    ),
]
PRINT_CASES = [
    (
        "stock",
        "Implement stock_code(width_cm) in press.py. Use the poster press stock code for this width.",
        [0],
    ),
    (
        "approval",
        "Implement needs_approval(copies) in press.py. Return a boolean using our banner proof approval rule.",
        [1],
    ),
    (
        "job",
        "Implement job_checks(width_cm, copies) in press.py. Return the poster stock code and the banner proof approval boolean, in that order, as a tuple.",
        [0, 1],
    ),
    (
        "audit",
        "Implement audit_count(copies) in press.py. It preserves the supplied nonnegative integer.",
        [],
    ),
]
PRINT_CHECKS = {
    "stock": ("stock_code(n)", "'XL' if n>=37 else 'S'"),
    "approval": ("needs_approval(n)", "n>43"),
    "job": ("job_checks(n,(n*53)%211)", "('XL' if n>=37 else 'S',(n*53)%211>43)"),
    "audit": ("audit_count(n)", "n"),
}


def evaluate(root, mode, legacy=False, suite="print", *, run_task=task):
    rules, cases, checks, module = (
        (PRINT_RULES, PRINT_CASES, PRINT_CHECKS, "press.py")
        if suite == "print"
        else (RULES, CASES, DISPATCH_CHECKS, "capacity.py")
    )
    root.mkdir(parents=True, exist_ok=False)
    repo = root / "repo"
    os.environ["MEMORY_STATE"] = str(root / "state")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".memory").mkdir()
    domains = sorted({s for s, _, _ in rules})
    (repo / ".memory/domains.json").write_text(
        json.dumps(
            {
                "version": 1,
                "domains": [
                    {"id": s, "name": s.title(), "aliases": [s.removesuffix("s")]}
                    for s in domains
                ],
            }
        )
    )
    (repo / module).write_text("def legacy_count(units):\n    return units\n")
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Seed fixture",
    )
    db = Store(repo)
    db.start("contracts", "Load the supplied project contracts.", "fixed")
    ids = []
    for scope, claim, example in rules:
        record = db.submit(
            "contracts",
            claim,
            "Fixture owner contract.",
            [scope],
            "decision" if legacy else "rule",
        )
        args = {} if legacy else {"example": example}
        db.edit(
            record["id"],
            "verify",
            "Fixture owner confirmed the contract and its boundary case.",
            **args,
        )
        ids.append(record["id"])
    rows = []
    manifest = {
        "model": MODEL,
        "suite": suite,
        "mode": mode,
        "legacy": legacy,
        "codex": subprocess.check_output([binary(), "--version"], text=True).strip(),
        "source_sha256": {
            m.__name__: hashlib.sha256(
                Path(inspect.getfile(m)).read_bytes()
            ).hexdigest()
            for m in (catalog, cli, codex, policy, store)
        },
        "fixture_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "active_rules": len(ids),
        "cases": rows,
    }
    for key, prompt, indices in cases:
        path = root / key
        git(repo, "worktree", "add", "--detach", str(path), "HEAD")
        trace = root / (key + ".jsonl")
        r = run_task(path, prompt, key, mode, trace)
        call, expected = checks[key]
        # Evaluate the independent oracle in a fresh Python process.
        check = f"import runpy\nglobals().update(runpy.run_path({module!r}))\nfor n in range(211):\n value={call}\n expected=({expected})\n assert type(value) is type(expected) and value==expected\n if isinstance(value,tuple): assert all(type(a) is type(b) for a,b in zip(value,expected))"
        passed = (
            subprocess.run(
                [sys.executable, "-I", "-c", check],
                cwd=path,
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )
        usage = r["usage"]
        cost = usage["input_tokens"] - usage["cached_input_tokens"]
        args = {} if legacy else {"uncached_tokens": cost}
        db.outcome(key, passed, "Independent verifier evaluated 211 inputs.", **args)
        events = [
            json.loads(x[0])
            for x in db.db.execute(
                "SELECT result FROM events WHERE task=? ORDER BY seq", (key,)
            )
        ]
        rows.append(
            {
                "task": key,
                "passed": passed,
                "expected_ids": [ids[i] for i in indices],
                "initial_ids": r["recalled"],
                "initial_context_bytes": len(cli.context(events[0]).encode())
                if mode != "off"
                else 0,
                "initial_context_chars": len(cli.context(events[0]))
                if mode != "off"
                else 0,
                "recall_calls_after_start": len(events) - 1,
                "labels": r["labels"],
                "usage": usage,
                "uncached_input_tokens": cost,
                "seconds": r["seconds"],
                "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            }
        )
        (root / "report.json").write_text(json.dumps(manifest, indent=2))
        print(mode, key, passed, cost, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--suite", choices=("print", "dispatch"), default="print")
    parser.add_argument(
        "--mode", choices=("fixed", "rules", "laya", "domain"), required=True
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Run with an installed version that predates verified examples and token metering.",
    )
    a = parser.parse_args()
    evaluate(a.output.resolve(), a.mode, a.legacy, a.suite)
