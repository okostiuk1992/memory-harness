"""Repeat a read-only Codex request with identical harness inputs in one directory."""

import argparse
import hashlib
import json
from pathlib import Path

from project_memory.cli import MEMORY_POLICY, RULE_USE, context, memory_data
from project_memory.codex import MODEL, required_user_guidance, run, uncached_tokens
from project_memory.store import git


def probe(output, compare_guidance=False):
    output.mkdir(parents=True, exist_ok=False)
    repo = output / "repository"
    repo.mkdir()
    git(repo, "init", "-q")
    memory = {
        "task": "stock",
        "mode": "domain",
        "records": [
            {
                "id": 1,
                "kind": "rule",
                "scopes": '["posters"]',
                "revision": "fixture",
                "text": "Assign XL at widths of 37 cm or greater. Assign S below 37 cm.",
                "example": "A 37 cm poster uses XL.",
            }
        ],
    }
    prompt = "Return only the project stock code for a 38 cm poster."
    config = ["-c", "developer_instructions=" + json.dumps(context(memory))]
    report = {"model": MODEL, "trials": []}
    arms = ["original"] * 4
    guidance = ""
    if compare_guidance:
        guidance = required_user_guidance()
        if not guidance:
            raise ValueError(
                "This comparison requires an explicit base guidance directive."
            )
        memory["mode"] = "fixed"
        prompt += "\n\nProject memory:\n" + memory_data(memory)
        config = [
            "-c",
            "developer_instructions=" + json.dumps(MEMORY_POLICY + " " + RULE_USE),
        ]
        arms = [
            "before",
            "after",
            "after",
            "before",
            "after",
            "before",
            "before",
            "after",
        ]
    for i, arm in enumerate(arms):
        trace = output / f"{i}.jsonl"
        request = guidance + prompt if arm == "after" else prompt
        inputs = [MODEL, str(repo.resolve()), "read-only", request, config]
        digest = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
        if not compare_guidance:
            report["input_sha256"] = digest
        result = run(repo, request, trace=trace, sandbox="read-only", config=config)
        items = [
            event["item"]["type"]
            for event in map(json.loads, trace.read_bytes().splitlines())
            if event["type"] == "item.completed"
        ]
        report["trials"].append(
            {
                "arm": arm,
                "input_sha256": digest,
                "correct": result["answer"].strip() == "XL",
                "items": items,
                "usage": result["usage"],
                "uncached_input_tokens": uncached_tokens(result["usage"]),
                "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            }
        )
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--compare-guidance", action="store_true")
    args = parser.parse_args()
    probe(args.output.resolve(), args.compare_guidance)
