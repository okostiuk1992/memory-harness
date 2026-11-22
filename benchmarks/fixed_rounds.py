"""Run each pair of fixed-retrieval tasks consecutively with alternating version order."""

import argparse
import json
import os
import random
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path


# Each preset is (mode, classifier, first lookup, retrieval, vector guard). The Phase 3
# presets carry the exact names of their offline arms, so the leaderboard joins offline
# and live results.
PRESETS = {
    "off": ("off", "rules", "fixed", "lexical", "off"),
    "fixed": ("fixed", "rules", "fixed", "lexical", "off"),
    "learned": ("domain", "rules", "learned", "lexical", "off"),
    "learned-laya": ("domain", "laya", "learned", "lexical", "off"),
    # The first lookup returns up to three records with no policy choice (plan item 12).
    "learned-three": ("domain", "rules", "three", "lexical", "off"),
    "harness-domain+keywords-filenames": (
        "domain",
        "rules-modules",
        "learned",
        "lexical",
        "off",
    ),
    "harness-filenames+minilm-l6-fallback": (
        "domain",
        "rules-modules",
        "learned",
        "hybrid",
        "off",
    ),
    "harness-filenames+minilm-l6-guarded": (
        "domain",
        "rules-modules",
        "learned",
        "hybrid",
        "on",
    ),
}


def worker(output, suite):
    from project_memory.codex import task

    if suite == "print":
        from heldout import evaluate
    else:
        from followup import evaluate

    def on_release(cwd, prompt, task_id, mode, trace):
        print(task_id, file=sys.__stdout__, flush=True)
        if sys.stdin.readline().strip() != task_id:
            raise RuntimeError("The benchmark coordinator did not release this task.")
        return task(cwd, prompt, task_id, mode, trace)

    with redirect_stdout(sys.stderr):
        mode = os.environ.get("MEMORY_BENCHMARK_MODE", "fixed")
        evaluate(output, mode=mode, suite=suite, run_task=on_release)


def paired_round(folder, suite, pythons, start, presets=None):
    folder.mkdir(parents=True, exist_ok=False)
    processes = {}
    schedule = []
    try:
        for arm, python in pythons.items():
            env = os.environ.copy()
            if presets:
                mode, classifier, initial, retrieval, guard = PRESETS[presets[arm]]
                env.update(
                    MEMORY_BENCHMARK_MODE=mode,
                    MEMORY_CLASSIFIER=classifier,
                    MEMORY_ADAPTIVE_INITIAL=initial,
                    MEMORY_ADAPTIVE_POLICY="ucb",
                    MEMORY_RETRIEVAL=retrieval,
                    MEMORY_VECTOR_GUARD=guard,
                )
            processes[arm] = subprocess.Popen(
                [python, __file__, str(folder / arm), "--suite", suite, "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env=env,
            )
        pending = {
            arm: proc.stdout.readline().strip() for arm, proc in processes.items()
        }
        while any(pending.values()):
            if pending["before"] != pending["after"]:
                raise RuntimeError(f"The fixtures requested different tasks: {pending}")
            task_id = pending["before"]
            order = (
                ("before", "after")
                if (start + len(schedule)) % 2 == 0
                else ("after", "before")
            )
            for arm in order:
                proc = processes[arm]
                proc.stdin.write(task_id + "\n")
                proc.stdin.flush()
                pending[arm] = proc.stdout.readline().strip()
                if not pending[arm] and proc.wait() != 0:
                    raise RuntimeError(f"The {arm} fixture failed on {task_id}.")
            schedule.append({"task": task_id, "first": order[0]})
        if not schedule or any(proc.wait() != 0 for proc in processes.values()):
            raise RuntimeError("A benchmark fixture did not complete.")
        (folder / "order.json").write_text(json.dumps(schedule, indent=2) + "\n")
    finally:
        for proc in processes.values():
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    suites = ("library", "dispatch", "print", "transfer")
    parser.add_argument("--suite", choices=suites, required=True)
    parser.add_argument("--before-python", type=Path)
    parser.add_argument("--after-python", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--baseline", choices=PRESETS)
    parser.add_argument("--candidate", choices=PRESETS)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Rebuild comparison.json from finished rounds. Start no Codex task.",
    )
    args = parser.parse_args()
    if args.worker:
        worker(args.output.resolve(), args.suite)
    else:
        presets = None
        if args.baseline or args.candidate:
            if not (args.baseline and args.candidate):
                parser.error("Supply both comparison presets.")
            presets = {"before": args.baseline, "after": args.candidate}
        elif not (args.before_python and args.after_python):
            parser.error("Supply both Python interpreters.")
        if args.rounds < 1:
            parser.error("Choose at least one round.")
        folders = []
        for i in range(args.rounds):
            folder = args.output / f"r{i + 1}-fixed-{args.suite}"
            if args.report_only:
                if not folder.is_dir():
                    parser.error(f"{folder} does not exist. Run the rounds first.")
            else:
                paired_round(
                    folder,
                    args.suite,
                    {
                        "before": args.before_python or sys.executable,
                        "after": args.after_python or sys.executable,
                    },
                    i + suites.index(args.suite),
                    presets,
                )
            folders.append(folder)
        if presets:
            from rule_reuse import compare
            from stats import difference, load_rows

            report = compare(folders, compare_modes=True)
            report["presets"] = presets
            groups = {
                arm: [
                    row
                    for folder in folders
                    for row in load_rows(folder / arm / "report.json")
                ]
                for arm in presets
            }
            report["paired_difference"] = difference(
                groups["before"], groups["after"], random.Random(0), 10000
            )
            (args.output / "comparison.json").write_text(
                json.dumps(report, indent=2) + "\n"
            )
