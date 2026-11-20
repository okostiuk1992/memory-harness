"""Exercise evidence capture and later recall in separate, live Codex sessions."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from project_memory.codex import MODEL, task, uncached_tokens
from project_memory.store import Store

DOMAINS = {
    "version": 1,
    "domains": [
        {
            "id": "billing",
            "name": "Billing",
            "description": "Customer accounts and payments",
        },
        {
            "id": "refunds",
            "parent": "billing",
            "name": "Refunds",
            "aliases": ["refund", "refunds"],
            "description": "Refund preview and settlement",
        },
        {
            "id": "shipping",
            "name": "Shipping",
            "description": "Carrier fees and delivery charges",
        },
    ],
}


def fixture(path):
    path.mkdir(parents=True)

    def git(*args):
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)

    git("init", "-q")
    (path / ".memory").mkdir()
    (path / ".memory/domains.json").write_text(json.dumps(DOMAINS))
    (path / "billing.py").write_text("def settle_refund(cents):\n    return cents\n")
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Initial fixture",
    )
    return git


def passes(path, name, quantum):
    check = (
        "import runpy; f=runpy.run_path('billing.py')["
        + repr(name)
        + "]; "
        + f"assert all(f(n)==n//{quantum}*{quantum} for n in range(211))"
    )
    r = subprocess.run(
        [os.sys.executable, "-I", "-c", check],
        cwd=path,
        capture_output=True,
        timeout=10,
    )
    return r.returncode == 0


def settlement_candidate(claim, example, quantum):
    if str(quantum) not in re.findall(r"\b\d+\b", claim):
        return False
    amounts = [int(value) for value in re.findall(r"-?\b\d+\b", example or "")]
    if len(amounts) == 2:
        amount, result = amounts
        if amount < 0 or result != amount // quantum * quantum:
            return False
        if result < amount:
            return True
    return "round" in claim.casefold()


def run(output, mode="domain", quantum=17):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["MEMORY_STATE"] = str(output / "state")
    repo = output / "repository"
    git = fixture(repo)
    a, b = repo, output / "worktree"
    git("worktree", "add", "--detach", str(b), "HEAD")
    prompt = (
        f"Fix settle_refund in billing.py. Our settlement contract rounds nonnegative cents down to "
        f"a multiple of {quantum}. Verify the change with examples."
    )
    first = task(a, prompt, "settlement", mode, output / "A.jsonl")
    store = Store(a)
    ok = passes(a, "settle_refund", quantum)
    proof = (
        "Independent settlement oracle checked all amounts from 0 through 210 cents."
    )
    store.outcome("settlement", ok, proof, uncached_tokens(first["usage"]))
    ids = []
    if ok:
        for r in store.db.execute(
            """SELECT text,proposed FROM memories LEFT JOIN examples ON memory=id
            WHERE task='settlement' AND status='candidate'"""
        ).fetchall():
            # The oracle verifies only the normalized rounding claim, not arbitrary agent prose.
            if settlement_candidate(r["text"], r["proposed"], quantum):
                normalized = f"Billing refunds round nonnegative cents down to a multiple of {quantum}."
                rec = store.submit("settlement", normalized, proof, ["refunds"], "rule")
                store.edit(
                    rec["id"],
                    "verify",
                    proof,
                    example=f"{quantum + 1} refund cents settle to {quantum} cents.",
                )
                ids.append(rec["id"])
                break
    second = task(
        b,
        "Add preview_refund(cents) to billing.py. The preview must follow our project’s settlement rule for nonnegative cents. Verify the implementation.",
        "preview",
        mode,
        output / "B.jsonl",
    )
    good = passes(b, "preview_refund", quantum)
    for item, trace in [(first, "A.jsonl"), (second, "B.jsonl")]:
        item["trace_sha256"] = hashlib.sha256((output / trace).read_bytes()).hexdigest()
    store.outcome(
        "preview",
        good,
        "Independent preview oracle checked 211 amounts.",
        uncached_tokens(second["usage"]),
    )
    correction = None
    if ids:
        new = store.submit(
            "preview",
            "Billing now rounds refunds down to a multiple of 13 cents.",
            "Release contract revision 2.",
            ["refunds"],
            "rule",
        )
        store.edit(
            new["id"],
            "verify",
            "Explicit fixture owner verdict for release 2.",
            replaces=ids[0],
            example="14 refund cents settle to 13 cents.",
        )
        store.start("revision", "Check the billing refund contract", mode)
        later = store.recall("revision", "billing refund contract", "check")
        delivered = [r["id"] for r in later["records"]]
        correction = new["id"] in delivered and ids[0] not in delivered
    report = {
        "model": MODEL,
        "mode": mode,
        "quantum": quantum,
        "settlement": first,
        "preview": second,
        "settlement_pass": ok,
        "preview_pass": good,
        "corrected_recall": correction,
        "verified_ids": ids,
        "ready": bool(
            ok and good and set(ids) & set(second["recalled"]) and correction
        ),
    }
    (output / "result.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument(
        "--mode", choices=("fixed", "rules", "laya", "domain"), default="domain"
    )
    a = p.parse_args()
    report = run(a.output, a.mode)
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "ready",
                    "settlement_pass",
                    "preview_pass",
                    "verified_ids",
                    "corrected_recall",
                )
            }
        )
    )
    raise SystemExit(not report["ready"])
