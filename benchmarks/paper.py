"""Run the pinned Lobster benchmarks through local Codex in isolated checkouts."""

import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# A separate environment holds the upstream benchmark dependencies. The package
# comes from the sibling pebbletrail checkout, as in pyproject.toml.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pebbletrail" / "src"))
from project_memory.codex import MODEL, binary, run
from project_memory.store import git

UPSTREAM = "aa15afc9406aab8854b957ebfea08816997de882"
COUNTS = {
    "alfworld": 134,
    "pddl": 100,
    "sciworld": 100,
    "triviaqa": 200,
    "webwalkerqa": 200,
    "gaia": 165,
}
MEMORIES = ("empty", "g-memory", "memcon")
INTERACTIVE = ("alfworld", "pddl", "sciworld")


def write_report(base, manifest):
    phase = manifest["phase"]
    (base / (phase + ".json")).write_text(json.dumps(manifest, indent=2))
    cells = {(r["workload"], r["memory"]): r for r in manifest["cells"]}
    lines = [
        "# MemCon paper workloads with Codex Sol 6.2",
        "",
        f"The {phase} phase used `{manifest['model']}` and MemCon commit `{manifest['upstream']}`.",
        "",
        "| Workload | Tasks per condition | Empty | G-Memory | MemCon |",
        "|---|---:|---:|---:|---:|",
    ]
    for b in COUNTS:
        values = []
        for m in MEMORIES:
            cell = cells.get((b, m))
            if cell is None:
                values.append("Pending")
            elif cell["status"] != "passed":
                values.append("Blocked")
            else:
                summary = cell["summary"]
                score = summary["success_rate" if b in INTERACTIVE else "accuracy"]
                values.append(f"{score:.4g}")
        lines.append(
            "| "
            + " | ".join([b, str(1 if phase == "smoke" else COUNTS[b]), *values])
            + " |"
        )
    lines += [
        "",
        "Interactive scores show the share of tasks that succeeded. QA scores use the upstream answer scorer.",
        "Each smoke cell starts with an empty store and runs one task. Scores from this phase cannot measure learning across tasks.",
        "The pinned PDDL loader enumerates 60 tasks. The paper specifies 100. The full PDDL phase requires the published split.",
        "The released QA runner uses the bundled prompts. Web browsing and attachment processing are outside this runner.",
    ]
    for cell in cells.values():
        if cell["status"] != "passed":
            lines += ["", f"{cell['workload']} / {cell['memory']}: {cell['reason']}"]
    (base / (phase + ".md")).write_text("\n".join(lines) + "\n")


def route_interactive(checkout, benchmark):
    """Select the published environment and prompts in a private copy of Lobster's loop."""
    path = checkout / "hmf/alfworld_runners/base.py"
    code = path.read_text()
    for before in (
        '"alfworld_config.yaml"',
        'get_env("alfworld",',
        'get_task("alfworld")',
        'get_dataset_system_prompt("alfworld",',
        'get_task_few_shots("alfworld",',
    ):
        if code.count(before) != 1:
            raise ValueError("The pinned upstream runner has changed.")
        code = code.replace(before, before.replace("alfworld", benchmark))
    path.write_text(code)


def execute(source, output, bench, memory, count):
    if git(source, "rev-parse", "HEAD") != UPSTREAM:
        raise ValueError("Use the pinned upstream revision " + UPSTREAM)
    pddl_labels = Path(
        os.environ.get("MEMCON_PDDL_LABELS", source / "data/pddl/test.jsonl")
    )
    if bench == "pddl" and not pddl_labels.is_file():
        raise FileNotFoundError(
            "The pinned upstream checkout lacks data/pddl/test.jsonl."
        )
    if bench == "pddl" and count > 60:
        raise ValueError(
            "Upstream enumerates 60 PDDL tasks. The published 100-task split is required for a full comparison."
        )
    if bench == "alfworld" and not list(
        (
            Path(os.getenv("ALFWORLD_DATA", str(Path.home() / ".cache/alfworld")))
            / "json_2.1.1/valid_unseen"
        ).glob("*/*/game.tw-pddl")
    ):
        raise FileNotFoundError("The ALFWorld valid_unseen split is missing.")
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp) / "source"
        subprocess.run(
            ["git", "clone", "--quiet", "--local", str(source), str(checkout)],
            check=True,
        )
        if bench == "pddl":
            import shutil

            (checkout / "data/pddl").mkdir(exist_ok=True)
            shutil.copyfile(pddl_labels, checkout / "data/pddl/test.jsonl")
        if bench in INTERACTIVE:
            route_interactive(checkout, bench)
        blank = Path(tmp) / "model"
        subprocess.run(["git", "init", "-q", str(blank)], check=True)
        os.environ.update(
            {
                "LLM_MODEL": MODEL,
                "OPENAI_API_KEY": "local-adapter",
                "OPENAI_API_BASE": "http://127.0.0.1:1/v1",
                "OPENAI_BASE_URL": "http://127.0.0.1:1/v1",
            }
        )
        sys.path.insert(0, str(checkout))
        n = 0
        failures = []
        all_usage = {}

        class Client:
            def __init__(self, *args, **kwargs):
                self.chat = SimpleNamespace(completions=self)

            def create(self, *, messages, **kwargs):
                nonlocal n
                n += 1
                trace = output / f"call-{n}.jsonl"
                prompt = (
                    "Answer the following benchmark messages using only their content. Respond directly without tools.\n"
                    + json.dumps(messages)
                )
                try:
                    r = run(blank, prompt, trace=trace, sandbox="read-only")
                    events = [
                        json.loads(line) for line in trace.read_text().splitlines()
                    ]
                    if any(
                        e.get("item", {}).get("type")
                        in (
                            "command_execution",
                            "mcp_tool_call",
                            "web_search",
                            "file_change",
                        )
                        for e in events
                    ):
                        raise ValueError("Tool use invalidates this model-only trial.")
                    for field, value in r["usage"].items():
                        all_usage[field] = all_usage.get(field, 0) + value
                except Exception as exc:
                    failures.append(str(exc))
                    raise
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(message=SimpleNamespace(content=r["answer"]))
                    ],
                    usage=SimpleNamespace(
                        prompt_tokens=r["usage"]["input_tokens"],
                        completion_tokens=r["usage"]["output_tokens"],
                    ),
                )

        from hmf.alfworld_runners import run_full_experiment as upstream

        # Keep the upstream SDK types for libraries that inspect them. Replace the client only in
        # the modules that perform experiment calls.
        import openai

        with patch.object(openai, "OpenAI", Client):
            if bench in INTERACTIVE:
                runner = upstream.get_runner("lobster")
                mem = upstream.get_memory(memory, "lobster", bench)
                path = output / "summary.json"
                summary = runner.run_alfworld(mem, str(path), max_tasks=count)
            else:
                summary = upstream._run_qa_simple(
                    bench, memory, str(output), "lobster", limit=count
                )
        if failures or summary["total_tasks"] != count or n < count:
            raise RuntimeError(
                f"Incomplete run: {len(failures)} call failures and {summary['total_tasks']} tasks."
            )
        return {**summary, "codex_calls": n, "all_calls_usage": all_usage}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--phase", choices=("smoke", "full"), default="smoke")
    parser.add_argument("--workloads", nargs="+", choices=COUNTS, default=list(COUNTS))
    parser.add_argument("--memories", nargs="+", choices=MEMORIES, default=MEMORIES)
    parser.add_argument("--cell", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    source, base = args.source.resolve(), args.output.resolve()
    if args.cell:
        b, m = args.workloads[0], args.memories[0]
        count = 1 if args.phase == "smoke" else COUNTS[b]
        with (base / "runner.log").open("w") as log, contextlib.redirect_stdout(log):
            result = execute(source, base, b, m, count)
        if "[MEM-WARN]" in (base / "runner.log").read_text():
            raise RuntimeError("Upstream logged a memory failure. See runner.log.")
        (base / "validated.json").write_text(json.dumps(result, indent=2))
        return
    base.mkdir(parents=True, exist_ok=True)
    cells = []
    manifest = {
        "upstream": UPSTREAM,
        "model": MODEL,
        "phase": args.phase,
        "cells": cells,
    }
    (base / "environment.json").write_text(
        json.dumps(
            {
                "python": sys.version,
                "codex": subprocess.check_output(
                    [binary(), "--version"], text=True
                ).strip(),
                "adapter_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "packages": {
                    d.metadata["Name"]: d.version
                    for d in importlib.metadata.distributions()
                    if d.metadata["Name"]
                },
            },
            indent=2,
        )
    )
    for b in args.workloads:
        for m in args.memories:
            out = base / args.phase / b / m
            if (
                args.phase == "full"
                and not (base / "smoke" / b / m / "validated.json").is_file()
            ):
                cells.append(
                    {
                        "workload": b,
                        "memory": m,
                        "status": "blocked",
                        "reason": "The smoke test must pass first.",
                    }
                )
                continue
            out.mkdir(parents=True, exist_ok=False)
            proc = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    str(source),
                    str(out),
                    "--cell",
                    "--phase",
                    args.phase,
                    "--workloads",
                    b,
                    "--memories",
                    m,
                ],
                text=True,
                stderr=subprocess.PIPE,
            )
            status = "blocked" if proc.returncode else "passed"
            item = {"workload": b, "memory": m, "status": status}
            if proc.returncode:
                item["reason"] = (
                    proc.stderr.strip().splitlines()[-1]
                    if proc.stderr.strip()
                    else "Child process interrupted."
                )
                (out / "error.log").write_text(proc.stderr)
            else:
                item["summary"] = json.loads((out / "validated.json").read_text())
            cells.append(item)
            print(b, m, status, flush=True)
            write_report(base, manifest)
    write_report(base, manifest)
    return int(any(c["status"] != "passed" for c in cells))


if __name__ == "__main__":
    raise SystemExit(main())
