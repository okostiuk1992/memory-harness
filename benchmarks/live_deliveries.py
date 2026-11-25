"""Replay the live suites without Codex and compare the first deliveries of each preset.

Each suite runs its own evaluate() with the seeded rules, worktrees, and case order. The
replayed task does what codex.task does before Codex starts: Store.start and the initial
recall. It then returns zero usage. Each independent check counts as passed, as in the
earlier live runs, so the learned first lookup sees the same outcomes. No Codex task runs.

It replays the frozen configuration, the only configuration of MemConstruct. Compare the
deliveries of two MemConstruct versions to find the cases that a change affects.
"""

import argparse
import json
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import followup
import heldout
from environment import environment

from mem_construct.memory.application.store import Store

# print uses heldout. The other suites use followup.
SUITES = {
    "print": heldout,
    "dispatch": followup,
    "library": followup,
    "transfer": followup,
}
# The name of the frozen configuration. The reports key the deliveries by it.
PRESET = "harness-filenames+minilm-l6-guarded"


def replay(cases: list[dict]):
    """Return a run_task that records the first delivery and starts no Codex task."""

    def run_task(cwd, prompt, task_id, *, trace):
        store = Store(cwd)
        labels = store.start(task_id, prompt)
        recalled = store.recall(task_id, prompt, "initial")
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


def deliveries(root: Path, suite: str) -> list[dict]:
    module = SUITES[suite]
    cases: list[dict] = []
    folder = root / suite / PRESET
    # evaluate() sets MEMORY_STATE for its own store. environment() restores it afterwards.
    with (
        environment({"MEMORY_STATE": str(folder / "state")}),
        patch.object(module, "binary", lambda: "/usr/bin/true"),
        patch.object(subprocess, "run", passing_checks()),
        redirect_stdout(sys.stderr),
    ):
        module.evaluate(folder, suite=suite, run_task=replay(cases))
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path, help="A new directory for the replays.")
    parser.add_argument("--suites", nargs="+", default=list(SUITES), choices=SUITES)

    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)

    # The report keeps the format of earlier multi-preset replays.
    report: dict = {"presets": [PRESET], "suites": {}}
    for suite in args.suites:
        runs = {PRESET: deliveries(root, suite)}
        report["suites"][suite] = {"deliveries": runs, "pairs": {}}
        delivered = sum(bool(case["delivered"]) for case in runs[PRESET])
        print(f"{suite:9} {delivered}/{len(runs[PRESET])} cases delivered records")
    (root / "summary.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
