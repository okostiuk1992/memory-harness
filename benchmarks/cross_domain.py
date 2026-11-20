"""Evaluate cross-domain recall after each matched coding stream."""

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from coding import STREAMS
from project_memory.codex import MODEL, task, uncached_tokens
from project_memory.store import MODES, Store, git

PROMPT = (
    "Add credit_breakdown(cents) to billing.py. Return a tuple containing the current "
    "refund settlement amount and the shipping credit, in that order. Use each "
    "domain's existing rounding rule for nonnegative integer cents."
)


def run_case(base, stream, mode):
    cell = base / stream / mode
    manifest = json.loads((cell / "manifest.json").read_text())
    if manifest["tasks"] != 7 or manifest["model"] != MODEL:
        raise ValueError("Complete the matching seven-task stream first.")
    folder = cell / "cross-domain"
    repo = cell / "repo"
    os.environ["MEMORY_STATE"] = str(cell / "state")
    git(repo, "worktree", "add", "--detach", str(folder), "HEAD")
    store = Store(folder)
    expected = {
        r["id"]
        for r in store.db.execute(
            "SELECT id FROM memories WHERE task IN ('revision','shipping') AND status='active'"
        )
    }
    result = task(folder, PROMPT, "cross-domain", mode, cell / "cross-domain.jsonl")
    _, shipping, refunds = STREAMS[stream]
    code = (
        "import runpy\nf = runpy.run_path('billing.py')['credit_breakdown']\n"
        f"assert all(f(n) == (n//{refunds}*{refunds}, n//{shipping}*{shipping}) for n in range(211))"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", code], cwd=folder, capture_output=True, timeout=10
    )
    passed = proc.returncode == 0
    store.outcome(
        "cross-domain",
        passed,
        "Hidden verifier checked both tuple entries for 211 amounts.",
        uncached_tokens(result["usage"]),
    )
    events = store.db.execute(
        "SELECT records FROM events WHERE task='cross-domain' ORDER BY seq"
    )
    delivered = {i for row in events for i in json.loads(row["records"])}
    initial = set(result["recalled"])
    return {
        "stream": stream,
        "mode": mode,
        "pass": passed,
        "snapshot": git(repo, "rev-parse", "HEAD"),
        "expected_scopes": ["refunds", "shipping"],
        "labels": result["labels"],
        "expected_ids": sorted(expected),
        "initial_recall": sorted(initial),
        "all_recall": sorted(delivered),
        "both_at_3": expected <= initial if len(expected) == 2 else None,
        "both_delivered": expected <= delivered if len(expected) == 2 else None,
        "usage": result["usage"],
        "seconds": result["seconds"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("coding", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 6), default=1)
    args = p.parse_args()
    base = args.coding.resolve()
    paths = [(base, stream, mode) for stream in STREAMS for mode in MODES]
    if any((base / s / m / "cross-domain").exists() for _, s, m in paths):
        p.error("Use streams that do not already contain a cross-domain trial.")
    report = {"model": MODEL, "prompt": PROMPT, "cells": []}
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(run_case, *path) for path in paths]
        for job in jobs:
            row = job.result()
            report["cells"].append(row)
            (base / "cross-domain.json").write_text(json.dumps(report, indent=2))
            print(row["stream"], row["mode"], row["pass"], flush=True)
