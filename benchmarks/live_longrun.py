"""Run many real Codex tasks in sequence on one project store.

Each task uses a fresh Codex session and a fresh worktree. All worktrees share one store,
so the adaptive policy can learn from earlier verdicts. Each task changes small functions
whose correct values exist only in verified project memory. An independent check runs the
changed functions in a separate Python process.

The run appends each result to report.json. If the process stops, run the same command
again to resume. The --max-input-tokens limit stops the run before it spends more quota.
"""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import longrun  # noqa: E402
from project_memory.codex import MODEL, task  # noqa: E402
from project_memory.store import MODES, Store, git  # noqa: E402

VERBS = ("Fix", "Implement")
POLICY_KEYS = (
    "MEMORY_ADAPTIVE_POLICY",
    "MEMORY_ADAPTIVE_INITIAL",
    "MEMORY_CLASSIFIER",
    "MEMORY_RECALL_TOKEN_BUDGET",
)


def function(topic):
    return re.sub(r"\W+", "_", topic).strip("_")


def live_prompt(shape, verb, rules):
    def target(rule):
        return f"`{function(rule['topic'])}()` in `{rule['domain']}.py`"

    if shape == "self":
        return "Add a docstring to `log()` in `logging_helper.py`. Keep its behavior."
    if shape == "pair":
        a, b = rules
        return (
            f"{verb} the {a['topic']} for {a['name']} and the {b['topic']} for {b['name']}. "
            f"Make {target(a)} and {target(b)} return the project values as ints."
        )
    (rule,) = rules
    if shape == "named":
        return (
            f"{verb} the {rule['topic']} handling for {rule['name']}. "
            f"Make {target(rule)} return the project value as an int."
        )
    if shape == "unnamed":
        # Only the filename names the domain. The classifier ignores filenames by design.
        return f"{verb} {target(rule)} so that it returns the project value as an int."
    return (
        f"{verb} the handling for case {rule['ref']}. "
        f"Make {target(rule)} return the value for that case as an int."
    )


def check(path, shape, rules):
    if shape == "self":
        code = (
            "import runpy\nf=runpy.run_path('logging_helper.py')['log']\n"
            "assert (f.__doc__ or '').strip()\nf('ok')"
        )
    else:
        code = "import runpy\n" + "".join(
            f"v=runpy.run_path({r['domain'] + '.py'!r})[{function(r['topic'])!r}]()\n"
            f"assert type(v) is int and v=={r['value']}\n"
            for r in rules
        )
    run = subprocess.run(
        [sys.executable, "-I", "-c", code], cwd=path, capture_output=True, timeout=20
    )
    return run.returncode == 0


def seed_repository(repo, rules):
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".memory").mkdir()
    (repo / ".memory/domains.json").write_text(
        json.dumps({"version": 1, "domains": longrun.DOMAINS}, indent=2) + "\n"
    )
    by_domain = {}
    for rule in rules:
        by_domain.setdefault(rule["domain"], []).append(function(rule["topic"]))
    for domain in longrun.DOMAINS:
        names = by_domain.get(domain["id"], [])
        body = "".join(
            f"def {n}():\n    # Return the project value.\n    return None\n\n\n"
            for n in names
        )
        (repo / f"{domain['id']}.py").write_text(body.rstrip() + "\n" if body else "")
    (repo / "logging_helper.py").write_text("def log(message):\n    print(message)\n")
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Seed fixture",
    )


def add_rule(db, rule, replaces=None):
    return longrun.seed_rule(db, rule, "Fixture owner contract.", replaces=replaces)


def save(path, manifest):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    os.replace(temporary, path)


def evaluate(root, mode, count, seed, max_input, *, run_task=task):
    root = root.resolve()
    os.environ["MEMORY_STATE"] = str(root / "state")
    setup = random.Random(seed)
    rules = longrun.build_rules(setup)
    shapes = longrun.build_tasks(setup, rules, count)
    change_at = count // 2
    changed = sorted(setup.sample(range(len(rules)), round(0.25 * len(rules))))
    verbs = random.Random(f"verbs:{seed}")
    verb_list = [verbs.choice(VERBS) for _ in range(count)]
    report_path = root / "report.json"
    repo = root / "repo"
    settings = {k: os.environ.get(k) for k in POLICY_KEYS}
    if report_path.exists():
        manifest = json.loads(report_path.read_text())
        expected = {"mode": mode, "tasks": count, "seed": seed, "settings": settings}
        if {k: manifest[k] for k in expected} != expected:
            raise ValueError(
                "Resume with the same mode, task count, seed, and settings."
            )
        db = Store(repo)
        ids = manifest["ids"]
    else:
        root.mkdir(parents=True, exist_ok=False)
        seed_repository(repo, rules)
        db = Store(repo)
        ids = [add_rule(db, r) for r in rules]
        if len(set(ids)) != len(rules):
            raise AssertionError("Distinct fixture rules received the same record.")
        manifest = {
            "model": MODEL,
            "mode": mode,
            "tasks": count,
            "seed": seed,
            "settings": settings,
            "fixture_sha256": hashlib.sha256(
                Path(longrun.__file__).read_bytes() + Path(__file__).read_bytes()
            ).hexdigest(),
            "ids": ids,
            "contract_change_before_task": change_at,
            "contract_change_applied": False,
            "cases": [],
        }
        save(report_path, manifest)
    rows = manifest["cases"]
    # The manifest records whether the store already holds the changed contracts.
    # A resumed run then restores the changed values once and never applies the change again.
    if manifest["contract_change_applied"]:
        for index in changed:
            rules[index]["value"] += 1
    spent = sum(r["usage"]["input_tokens"] for r in rows)
    for item in shapes[len(rows) :]:
        if spent >= max_input:
            print(
                f"Stopped before task {item['index']}: input limit reached.", flush=True
            )
            break
        if item["index"] >= change_at and not manifest["contract_change_applied"]:
            for index in changed:
                rules[index]["value"] += 1
                ids[index] = add_rule(db, rules[index], replaces=ids[index])
            if len(set(ids)) != len(rules):
                raise AssertionError("A contract change merged two rules.")
            manifest["ids"] = ids
            manifest["contract_change_applied"] = True
            save(report_path, manifest)
        name = f"t{item['index']:04d}"
        needed = [rules[i] for i in item["needed"]]
        prompt = live_prompt(item["shape"], verb_list[item["index"]], needed)
        path = root / "worktrees" / name
        if path.exists():
            # An interrupted task leaves its worktree. Start that task again from HEAD.
            git(repo, "worktree", "remove", "--force", str(path))
        git(repo, "worktree", "add", "-q", "--detach", str(path), "HEAD")
        trace = root / "traces" / (name + ".jsonl")
        trace.parent.mkdir(exist_ok=True)
        result = run_task(path, prompt, name, mode, trace)
        passed = check(path, item["shape"], needed)
        usage = result["usage"]
        cost = usage["input_tokens"] - usage["cached_input_tokens"]
        db.outcome(name, passed, "Independent check ran the changed functions.", cost)
        events = [
            json.loads(x[0])
            for x in db.db.execute(
                "SELECT result FROM events WHERE task=? ORDER BY seq", (name,)
            )
        ]
        rows.append(
            {
                "task": name,
                "shape": item["shape"],
                "prompt": prompt,
                "passed": passed,
                "expected_ids": [ids[i] for i in item["needed"]],
                "expected_values": [r["value"] for r in needed],
                "initial_ids": result["recalled"],
                "initial_action": events[0]["action"] if events else None,
                "recall_calls_after_start": max(0, len(events) - 1),
                "labels": result["labels"],
                "usage": usage,
                "uncached_input_tokens": cost,
                "seconds": result.get("seconds"),
                "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            }
        )
        spent += usage["input_tokens"]
        save(report_path, manifest)
        print(item["index"], item["shape"], passed, cost, flush=True)
    return manifest


def windows(rows, size):
    out = []
    for start in range(0, len(rows), size):
        part = rows[start : start + size]
        out.append(
            {
                "tasks": f"{start + 1}-{start + len(part)}",
                "pass_rate": round(sum(r["passed"] for r in part) / len(part), 4),
                "mean_uncached": round(
                    sum(r["uncached_input_tokens"] for r in part) / len(part)
                ),
                "initial_actions": {
                    a: sum(r["initial_action"] == a for r in part)
                    for a in sorted(
                        {r["initial_action"] for r in part if r["initial_action"]}
                    )
                },
            }
        )
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=MODES, default="domain")
    parser.add_argument("--tasks", type=int, default=120)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--window", type=int, default=20)
    parser.add_argument(
        "--max-input-tokens",
        type=int,
        default=25_000_000,
        help="Stop before a task when the run has used this many input tokens, cached included.",
    )
    args = parser.parse_args()
    manifest = evaluate(
        args.output, args.mode, args.tasks, args.seed, args.max_input_tokens
    )
    print(json.dumps(windows(manifest["cases"], args.window), indent=2))
