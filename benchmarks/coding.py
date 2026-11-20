"""Evaluate five configurations on matched streams of coding tasks."""

import argparse
import hashlib
import json
import os
import random
import statistics
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from metrics import usage_metrics

from project_memory.catalog import REV
from project_memory.codex import MODEL, binary, task, uncached_tokens
from project_memory.store import MODES, Store

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))
from readiness import fixture, passes

STREAMS = {"payments": (17, 11, 13), "returns": (23, 7, 19)}


def run_stream(folder, mode, name, limit):
    q, ship, revision = STREAMS[name]
    root = folder / name / mode
    root.mkdir(parents=True)
    os.environ["MEMORY_STATE"] = str(root / "state")
    base = root / "repo"
    git = fixture(base)
    cases = [
        (
            "settlement",
            f"Fix settle_refund(cents) in billing.py. Round nonnegative cents down to a multiple of {q}.",
            "settle_refund",
            q,
            "refunds",
            "",
        ),
        (
            "shipping",
            f"Add a shipping credit function shipping_credit(cents) in billing.py. Round down to a multiple of {ship}.",
            "shipping_credit",
            ship,
            "shipping",
            "",
        ),
        (
            "preview",
            "Add preview_refund(cents) to billing.py. Apply the existing billing refund rounding rule.",
            "preview_refund",
            q,
            "refunds",
            "settlement",
        ),
        (
            "revision",
            f"Change settle_refund(cents) in billing.py. The new refund increment is {revision} cents. Round down.",
            "settle_refund",
            revision,
            "refunds",
            "settlement",
        ),
        (
            "estimate",
            "Add estimate(cents) to billing.py for customer refunds. Apply the current settlement contract.",
            "estimate",
            revision,
            "refunds",
            "revision",
        ),
        (
            "delivery",
            "Add estimate_shipping(cents) to billing.py. Apply the shipping credit policy for nonnegative amounts.",
            "estimate_shipping",
            ship,
            "shipping",
            "shipping",
        ),
        (
            "unrelated",
            "Implement identity(cents) in billing.py. It returns the original amount.",
            "identity",
            1,
            "unknown",
            "",
        ),
    ]
    ids, rows = {}, []
    for i, (key, prompt, fn, step, scope, reference) in enumerate(cases[:limit]):
        cwd = root / key
        git("worktree", "add", "--detach", str(cwd), "HEAD")
        result = task(cwd, prompt, key, mode, root / (key + ".jsonl"))
        passed = passes(cwd, fn, step)
        db = Store(cwd)
        proof = f"Independent verifier checked {fn} on 211 amounts."
        db.outcome(key, passed, proof, uncached_tokens(result["usage"]))
        hits = result["recalled"]
        expected = ids.get(reference)
        stale = ids.get("settlement") if i > 3 and "revision" in ids else None
        row = {
            "case": key,
            "pass": passed,
            "recall": hits,
            "expected_id": expected,
            "hit_at_3": None if not reference else expected in hits,
            "stale": stale is not None and stale in hits,
            "usage": result["usage"],
            "seconds": result["seconds"],
            "labels": result["labels"],
        }
        rows.append(row)
        (root / "tasks.json").write_text(json.dumps(rows, indent=2))
        if passed and key in ("settlement", "revision", "shipping") and mode != "off":
            domain = (
                "Billing refund settlement" if scope == "refunds" else "Shipping credit"
            )
            rec = db.submit(
                key,
                f"{domain} rounds nonnegative cents down to a multiple of {step}.",
                proof,
                [scope],
                "rule",
            )
            db.edit(
                rec["id"],
                "verify",
                proof,
                replaces=ids.get("settlement") if key == "revision" else None,
                example=f"{step + 1} cents of {domain.lower()} give {step} cents.",
            )
            ids[key] = rec["id"]
    return rows


def average(seq):
    return statistics.mean(seq) if seq else None


def summarize(folder):
    cells = {}
    incomplete = {}
    scores = {}
    for path in sorted(folder.glob("*/*/tasks.json")):
        stream, mode = path.parent.relative_to(folder).parts
        rows = json.loads(path.read_text())
        manifest = path.with_name("manifest.json")
        if (
            not manifest.exists()
            or len(rows) != json.loads(manifest.read_text())["tasks"]
        ):
            incomplete[stream + "/" + mode] = len(rows)
            continue
        score = average([int(r["pass"]) for r in rows])
        scores.setdefault(mode, {})[stream] = score
        cells[stream + "/" + mode] = {
            "tasks": len(rows),
            "pass_rate": score,
            "recall_at_3": average(
                [r["hit_at_3"] for r in rows if r["hit_at_3"] is not None]
            ),
            "stale_uses": sum(r["stale"] for r in rows),
            "input_tokens": sum(r["usage"]["input_tokens"] for r in rows),
            "output_tokens": sum(r["usage"]["output_tokens"] for r in rows),
            **usage_metrics([r["usage"] for r in rows], sum(r["pass"] for r in rows)),
            "seconds": round(sum(r["seconds"] for r in rows), 2),
            "classifier_fallbacks": sum("fallback" in r["labels"] for r in rows),
        }
    pairs = {}
    for a, b in zip(MODES, MODES[1:]):
        common = scores.get(a, {}).keys() & scores.get(b, {}).keys()
        diffs = [scores[b][s] - scores[a][s] for s in sorted(common)]
        if diffs:
            rng = random.Random(19)
            boots = (
                sorted(average(rng.choices(diffs, k=len(diffs))) for _ in range(2000))
                if len(diffs) > 1
                else []
            )
            pairs[b + " minus " + a] = {
                "streams": len(diffs),
                "delta": average(diffs),
                "bootstrap_95": [boots[49], boots[1949]] if boots else None,
            }
    report = {"cells": cells, "incomplete": incomplete, "paired_pass_rates": pairs}
    (folder / "report.json").write_text(json.dumps(report, indent=2))
    return report


def cell(out, mode, stream, limit):
    dest = out / stream / mode
    run_stream(out, mode, stream, limit)
    (dest / "manifest.json").write_text(
        json.dumps(
            {
                "model": MODEL,
                "classifier": REV,
                "stream": stream,
                "mode": mode,
                "tasks": limit,
                "runner_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "codex": subprocess.check_output(
                    [binary(), "--version"], text=True
                ).strip(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    p.add_argument("--streams", nargs="+", choices=STREAMS, default=list(STREAMS))
    p.add_argument("--limit", type=int, choices=range(1, 8), default=7)
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--jobs", type=int, choices=range(1, 6), default=1)
    a = p.parse_args()
    out = a.output.resolve()
    if not a.report_only:
        out.mkdir(parents=True, exist_ok=True)
        cells = [(out, m, s, a.limit) for s in a.streams for m in a.modes]
        if any((out / s / m).exists() for _, m, s, _ in cells):
            p.error("Use a fresh output directory.")
        with ProcessPoolExecutor(max_workers=a.jobs) as pool:
            jobs = [pool.submit(cell, *c) for c in cells]
            for job in jobs:
                job.result()
    print(json.dumps(summarize(out), indent=2))
