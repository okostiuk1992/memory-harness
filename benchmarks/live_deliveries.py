"""Replay the live suites without Codex and compare the first deliveries of each preset.

Each suite runs its own evaluate() with the seeded rules, worktrees, and case order. The
replayed task does what codex.task does before Codex starts: Store.start and the initial
recall. It then returns zero usage. Each independent check counts as passed, as in the
earlier live runs, so the learned first lookup sees the same outcomes. No Codex task runs.

If two presets deliver the same records on every case, a live comparison of them can
measure only Codex variance.
"""

import argparse
import itertools
import json
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import followup
import heldout
from fixed_rounds import PRESETS
from longrun import environment

from project_memory.cli import prompt_recall
from project_memory.store import Store

# The same suite modules as fixed_rounds.py: print uses heldout, the others use followup.
SUITES = {
    "print": heldout,
    "dispatch": followup,
    "library": followup,
    "transfer": followup,
}
DEFAULT_PRESETS = (
    "off",
    "learned",
    "harness-domain+keywords-filenames",
    "harness-filenames+minilm-l6-fallback",
    "harness-filenames+minilm-l6-guarded",
)


def replay(cases: list[dict]):
    """Return a run_task that records the first delivery and starts no Codex task."""

    def run_task(cwd, prompt, task_id, mode, trace):
        store = Store(cwd)
        labels = store.start(task_id, prompt, mode)
        recalled = prompt_recall(store, cwd, task_id, prompt, mode, "initial")
        Path(trace).write_text("")
        ids = [r["id"] for r in recalled["records"]]
        cases.append(
            {
                "case": task_id,
                "delivered": ids,
                "action": recalled["action"],
                "scopes": labels["scopes"],
                "scope_source": labels["scope_source"],
                "vector_scores": recalled.get("vector_scores", {}),
            }
        )
        usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
        return {
            "answer": "",
            "usage": usage,
            "seconds": 0.0,
            "task": task_id,
            "labels": labels,
            "recalled": ids,
        }

    return run_task


def passing_checks():
    """Count the independent checks as passed. Every other subprocess runs as usual."""
    real = subprocess.run

    def run(args, *rest, **options):
        if isinstance(args, list) and args[:3] == [sys.executable, "-I", "-c"]:
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return real(args, *rest, **options)

    return run


def deliveries(root: Path, suite: str, preset: str) -> list[dict]:
    mode, classifier, initial, retrieval, guard = PRESETS[preset]
    module = SUITES[suite]
    cases: list[dict] = []
    folder = root / suite / preset
    # evaluate() sets MEMORY_STATE for its own store. environment() restores it afterwards.
    settings = {
        "MEMORY_CLASSIFIER": classifier,
        "MEMORY_ADAPTIVE_INITIAL": initial,
        "MEMORY_ADAPTIVE_POLICY": "ucb",
        "MEMORY_RETRIEVAL": retrieval,
        "MEMORY_VECTOR_GUARD": guard,
        "MEMORY_STATE": str(folder / "state"),
    }
    with (
        environment(settings),
        patch.object(module, "binary", lambda: "/usr/bin/true"),
        patch.object(subprocess, "run", passing_checks()),
        redirect_stdout(sys.stderr),
    ):
        if module is heldout:
            module.evaluate(folder, mode, suite=suite, run_task=replay(cases))
        else:
            module.evaluate(folder, mode, suite, run_task=replay(cases))
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path, help="A new directory for the replays.")
    parser.add_argument("--suites", nargs="+", default=list(SUITES), choices=SUITES)
    parser.add_argument(
        "--presets", nargs="+", default=list(DEFAULT_PRESETS), choices=PRESETS
    )
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)

    report: dict = {"presets": args.presets, "suites": {}}
    for suite in args.suites:
        runs = {p: deliveries(root, suite, p) for p in args.presets}
        pairs = {}
        for a, b in itertools.combinations(args.presets, 2):
            changed = [
                x["case"]
                for x, y in zip(runs[a], runs[b])
                if x["delivered"] != y["delivered"]
            ]
            pairs[f"{a} -> {b}"] = {"cases": len(runs[a]), "changed": changed}
        report["suites"][suite] = {"deliveries": runs, "pairs": pairs}
        for name, pair in pairs.items():
            print(f"{suite:9} {name:70} changed {len(pair['changed'])}/{pair['cases']}")
    (root / "summary.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
