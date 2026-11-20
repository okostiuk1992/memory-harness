"""Aggregate task outcomes and model usage across matched held-out runs."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from project_memory.cli import context
from project_memory.codex import uncached_tokens


def usage_metrics(usages, successes):
    costs = [uncached_tokens(u) for u in usages]
    total = sum(costs) if None not in costs else None
    return {
        "uncached_input_tokens": total,
        "uncached_input_per_success": total / successes
        if successes and total is not None
        else None,
    }


def aggregate(paths):
    groups = {}
    runs = []
    seen = set()
    for path in paths:
        manifest = json.loads(path.read_text())
        rows = manifest["cases"]
        if {r["task"] for r in rows} != {"stock", "approval", "job", "audit"} or len(
            rows
        ) != 4:
            raise ValueError(f"Incomplete print suite in {path}")
        key = ("previous-" if manifest["legacy"] else "") + manifest["mode"]
        for row in rows:
            if row["trace_sha256"] in seen:
                raise ValueError(f"Duplicate trial in {path}")
            seen.add(row["trace_sha256"])
        groups.setdefault(key, []).extend(rows)
        runs.append(manifest)
    scores = {}
    for mode, rows in groups.items():
        passed = sum(r["passed"] for r in rows)
        needed = [r for r in rows if r["expected_ids"]]
        scores[mode] = {
            "trials": len(rows),
            "passed": passed,
            "input_tokens": sum(r["usage"]["input_tokens"] for r in rows),
            **usage_metrics([r["usage"] for r in rows], passed),
            "initial_records": sum(len(r["initial_ids"]) for r in rows),
            "initial_context_bytes": sum(r["initial_context_bytes"] for r in rows),
            "all_expected_at_start": sum(
                set(r["expected_ids"]) <= set(r["initial_ids"]) for r in needed
            ),
            "tasks_needing_memory": len(needed),
            "followup_searches": sum(r["recall_calls_after_start"] for r in rows),
            "classifier_fallbacks": sum("fallback" in r["labels"] for r in rows),
        }
    return {"scores": scores, "runs": runs}


def followup_run(path):
    run = json.loads(path.read_text())
    if [case["case"] for case in run["cases"]] != [
        "handoff",
        "example",
        "identity",
        "revision",
    ]:
        raise ValueError(f"Incomplete follow-up suite in {path}")
    (database,) = (path.parent / "state").glob("*/store.sqlite3")
    with closing(
        sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for case in run["cases"]:
            name = case["case"]
            (initial,) = db.execute(
                "SELECT result FROM events WHERE task=? AND event='initial'", (name,)
            ).fetchone()
            case["initial_context_bytes"] = len(context(json.loads(initial)).encode())
            trace = (path.parent / (name + ".jsonl")).read_bytes()
            if hashlib.sha256(trace).hexdigest() != case["trace_sha256"]:
                raise ValueError(f"The trace for {name} changed.")
            case["inspected_ids"] = []
            case["tool_evidence_bytes"] = 0
            for line in trace.splitlines():
                event = json.loads(line)
                item = event.get("item", {})
                if (
                    event["type"] != "item.completed"
                    or item.get("server") != "project_memory"
                    or item.get("tool") not in ("inspect", "recall")
                    or item.get("error")
                ):
                    continue
                for block in (item.get("result") or {}).get("content", []):
                    if block.get("type") == "text":
                        case["tool_evidence_bytes"] += len(block["text"].encode())
                        if item["tool"] == "inspect":
                            record = json.loads(block["text"])
                            if (
                                isinstance(record, dict)
                                and record.get("status") == "active"
                            ):
                                case["inspected_ids"].append(record["id"])
    return run


def compare_followups(previous, revised):
    scores, runs = {}, {}
    seen, fixtures = set(), set()
    for version, paths in (("previous", previous), ("revised", revised)):
        runs[version], scores[version] = {}, {}
        for path in paths:
            run = followup_run(path)
            mode, rows = run["mode"], run["cases"]
            fixtures.add(
                (run["suite"], run["fixture_sha256"], run["model"], run["codex"])
            )
            if mode in runs[version]:
                raise ValueError(f"Duplicate {version} run for {mode}.")
            for row in rows:
                if row["trace_sha256"] in seen:
                    raise ValueError(f"Duplicate trial in {path}")
                seen.add(row["trace_sha256"])
            runs[version][mode] = run
            passed = sum(r["passed"] for r in rows)
            needed = [r for r in rows if r["expected_id"] is not None]
            delivered = [{i for event in r["event_ids"] for i in event} for r in needed]
            scores[version][mode] = {
                "passed": passed,
                "trials": len(rows),
                "input_tokens": sum(r["usage"]["input_tokens"] for r in rows),
                **usage_metrics([r["usage"] for r in rows], passed),
                "expected_rule_recalled": sum(
                    r["expected_id"] in ids for r, ids in zip(needed, delivered)
                ),
                "expected_rule_recalled_or_inspected": sum(
                    r["expected_id"] in ids.union(r["inspected_ids"])
                    for r, ids in zip(needed, delivered)
                ),
                "tasks_needing_memory": len(needed),
                "no_memory_task_records_at_start": sum(
                    len(r["event_ids"][0]) for r in rows if r["expected_id"] is None
                ),
                "retired_records_recalled": sum(
                    e.count(r["retired_id"]) for r in rows for e in r["event_ids"]
                ),
                "followup_searches": sum(len(r["event_ids"]) - 1 for r in rows),
                "initial_context_bytes": sum(r["initial_context_bytes"] for r in rows),
                "tool_evidence_bytes": sum(r["tool_evidence_bytes"] for r in rows),
                "classifier_fallbacks": sum("fallback" in r["labels"] for r in rows),
            }
    if len(fixtures) != 1 or runs["previous"].keys() != runs["revised"].keys():
        raise ValueError(
            "Match the fixture, model, Codex version, and modes across both implementations."
        )
    return {"scores": scores, "runs": runs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument(
        "--baseline",
        nargs="+",
        type=Path,
        help="Compare follow-up reports against these baseline reports.",
    )
    args = parser.parse_args()
    report = (
        compare_followups(args.baseline, args.reports)
        if args.baseline
        else aggregate(args.reports)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["scores"], indent=2))
