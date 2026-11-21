"""Compare memory calls and token usage after Codex receives the required project rules."""

import argparse
import hashlib
import json
from pathlib import Path

import followup
import heldout

from project_memory.codex import uncached_tokens

# The case keys of each live suite come from the suite definitions.
SUITE_TASKS = {
    "print": {case[0] for case in heldout.PRINT_CASES},
    "dispatch": {case[0] for case in followup.CASES},
    "library": {case[0] for case in followup.LIBRARY_CASES},
    "transfer": {case[0] for case in followup.TRANSFER_CASES},
}


def memory_calls(events, initial, required):
    seen = set(initial)
    calls = []
    for event in events:
        item = event.get("item", {})
        tool = item.get("tool")
        if item.get("server") != "project_memory" or tool not in ("recall", "inspect"):
            continue
        if event["type"] == "item.started":
            calls.append(
                {
                    "tool": tool,
                    "after_rules": bool(required) and seen.issuperset(required),
                }
            )
        elif event["type"] == "item.completed" and not item.get("error"):
            for block in (item.get("result") or {}).get("content", []):
                if block.get("type") != "text":
                    continue
                try:
                    data = json.loads(block["text"])
                except ValueError:
                    continue
                if isinstance(data, dict):
                    if tool == "recall":
                        seen.update(r["id"] for r in data.get("records", []))
                    elif data.get("status") == "active":
                        seen.add(data["id"])
    return calls, seen


def read_run(folder):
    run = json.loads((folder / "report.json").read_text())
    rows = []
    for r in run["cases"]:
        if "expected_ids" in r:
            task, initial, required = r["task"], r["initial_ids"], r["expected_ids"]
        else:
            task, initial = r["case"], r["event_ids"][0]
            required = [] if r["expected_id"] is None else [r["expected_id"]]
        trace = (folder / (task + ".jsonl")).read_bytes()
        if hashlib.sha256(trace).hexdigest() != r["trace_sha256"]:
            raise ValueError(f"The trace for {task} changed.")
        events = list(map(json.loads, trace.splitlines()))
        completed_turns = [e["usage"] for e in events if e["type"] == "turn.completed"]
        if completed_turns != [r["usage"]]:
            raise ValueError(
                f"The reported usage does not match the completed turn for {task}."
            )
        calls, seen = memory_calls(events, initial, required)
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        shell = [i for i in items if i["type"] == "command_execution"]
        rows.append(
            {
                "task": task,
                "passed": r["passed"],
                "required": required,
                "initial": initial,
                "received_all": set(required) <= seen if required else None,
                "calls": calls,
                "submissions": sum(
                    i.get("server") == "project_memory" and i.get("tool") == "submit"
                    for i in items
                ),
                "shell_commands": len(shell),
                "shell_output_bytes": sum(
                    len((i.get("aggregated_output") or "").encode()) for i in shell
                ),
                "usage": r["usage"],
                # Older reports lack these fields. The final report shows them as not recorded.
                "initial_context_bytes": r.get("initial_context_bytes"),
                "initial_context_chars": r.get("initial_context_chars"),
                # Codex wall time, and the classifier time before Codex starts.
                "seconds": r.get("seconds"),
                "memory_ms": (r.get("labels") or {}).get("latency_ms"),
                "classifier": r["labels"]["classifier"],
                "trace_sha256": r["trace_sha256"],
            }
        )
    expected_tasks = SUITE_TASKS.get(run["suite"], set())
    if (
        run["suite"] not in SUITE_TASKS
        or run["mode"] not in ("off", "fixed", "rules", "laya", "domain")
        or len(rows) != len(expected_tasks)
        or {r["task"] for r in rows} != expected_tasks
    ):
        raise ValueError(f"Incomplete memory suite in {folder}.")
    return {
        **{
            k: run[k]
            for k in (
                "suite",
                "mode",
                "model",
                "codex",
                "fixture_sha256",
                "source_sha256",
            )
        },
        "cases": rows,
    }


def totals(rows):
    calls = [c for r in rows for c in r["calls"]]
    passed = sum(r["passed"] for r in rows)
    uncached = sum(uncached_tokens(r["usage"]) for r in rows)
    input_tokens = sum(r["usage"]["input_tokens"] for r in rows)
    cached = sum(r["usage"]["cached_input_tokens"] for r in rows)
    return {
        "trials": len(rows),
        "passed": passed,
        "requiring_memory": sum(bool(r["required"]) for r in rows),
        "received_all": sum(r["received_all"] is True for r in rows),
        "recalls": sum(c["tool"] == "recall" for c in calls),
        "recalls_on_self_contained_tasks": sum(
            c["tool"] == "recall" for r in rows if not r["required"] for c in r["calls"]
        ),
        "recalls_after_rules": sum(
            c["tool"] == "recall" and c["after_rules"] for c in calls
        ),
        "inspections_after_rules": sum(
            c["tool"] == "inspect" and c["after_rules"] for c in calls
        ),
        "submissions": sum(r["submissions"] for r in rows),
        "submissions_on_self_contained_tasks": sum(
            r["submissions"] for r in rows if not r["required"]
        ),
        "shell_commands": sum(r["shell_commands"] for r in rows),
        "shell_output_bytes": sum(r["shell_output_bytes"] for r in rows),
        "input_tokens": input_tokens,
        "cached_input_tokens": cached,
        "cached_fraction": cached / input_tokens if input_tokens else None,
        "uncached_input_tokens": uncached,
        "uncached_input_per_success": uncached / passed if passed else None,
        "output_tokens": sum(r["usage"]["output_tokens"] for r in rows),
    }


def compare(folders, *, compare_modes=False):
    runs = []
    hashes = set()
    versions = {}
    for folder in folders:
        before, after = (read_run(folder / version) for version in ("before", "after"))
        if any(
            before[k] != after[k]
            for k in ("suite", "mode", "fixture_sha256", "model", "codex")
            if k != "mode" or not compare_modes
        ):
            raise ValueError(f"The paired conditions differ in {folder}.")
        for version, run in (("before", before), ("after", after)):
            source = (run["source_sha256"], run["model"], run["codex"])
            if versions.setdefault(version, source) != source:
                raise ValueError(f"The {version} installation changed between pairs.")
            for r in run["cases"]:
                if r["trace_sha256"] in hashes:
                    raise ValueError("A trace appears more than once.")
                hashes.add(r["trace_sha256"])
        runs.append({"pair": folder.name, "before": before, "after": after})

    def scores(pairs):
        return {
            v: totals([r for pair in pairs for r in pair[v]["cases"]])
            for v in ("before", "after")
        }

    suites = sorted({p["before"]["suite"] for p in runs})
    arms = ("before", "after")
    modes = sorted({p[arm]["mode"] for p in runs for arm in arms})
    return {
        "scores": scores(runs),
        "by_mode": {
            mode: {
                arm: totals(
                    [
                        row
                        for pair in runs
                        if pair[arm]["mode"] == mode
                        for row in pair[arm]["cases"]
                    ]
                )
                for arm in arms
            }
            for mode in modes
        },
        "by_suite": {
            suite: scores([p for p in runs if p["before"]["suite"] == suite])
            for suite in suites
        },
        "pairs": runs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "pairs",
        type=Path,
        nargs="+",
        help="Supply directories with matched before and after runs.",
    )
    args = parser.parse_args()
    report = compare(args.pairs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["scores"], indent=2))
