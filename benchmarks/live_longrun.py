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
import sqlite3
import uuid
import subprocess
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import longrun  # noqa: E402
from project_memory import catalog, cli, codex, policy, store  # noqa: E402
from project_memory.codex import MODEL, binary, task  # noqa: E402
from project_memory.store import MODES, Store, git  # noqa: E402

VERBS = ("Fix", "Implement")
POLICY_KEYS = (
    "MEMORY_ADAPTIVE_POLICY",
    "MEMORY_ADAPTIVE_INITIAL",
    "MEMORY_CLASSIFIER",
    "MEMORY_RECALL_TOKEN_BUDGET",
    "MEMORY_LAYA_MIN_KIND_CONFIDENCE",
    "MEMORY_CLASSIFY_TIMEOUT",
    "MEMORY_SOCKET",
    "MEMORY_RETRIEVAL",
    "MEMORY_VECTOR_GUARD",
    "MEMORY_VECTOR_MIN_SIMILARITY",
    "MEMORY_INITIAL_SKIP",
    "MEMORY_LEARNED_WORDING",
)
# Record the value of a setting whose default changed, so an unset value stays clear.
# Runs before 2026-11-22 left MEMORY_INITIAL_SKIP unset and used "learned". Later the
# policy, the first lookup, and the classifier changed their defaults.
CHANGED_DEFAULTS = {
    "MEMORY_INITIAL_SKIP": "empty",
    "MEMORY_ADAPTIVE_POLICY": "ucb",
    "MEMORY_ADAPTIVE_INITIAL": "learned",
    "MEMORY_CLASSIFIER": "rules",
}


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


def fingerprint(mode, count, seed, oracle, run_task):
    return {
        "model": MODEL,
        "codex": codex_version() if run_task is task else "test runner",
        "mode": mode,
        "suite": "longrun",
        "tasks": count,
        "seed": seed,
        "oracle": oracle,
        "settings": {
            key: os.environ.get(key, CHANGED_DEFAULTS.get(key)) for key in POLICY_KEYS
        },
        "fixture_sha256": hashlib.sha256(
            Path(longrun.__file__).read_bytes() + Path(__file__).read_bytes()
        ).hexdigest(),
        "source_sha256": {
            module.__name__: hashlib.sha256(
                Path(module.__file__).read_bytes()
            ).hexdigest()
            for module in (catalog, cli, codex, policy, store)
        },
    }


def codex_version():
    return subprocess.check_output([binary(), "--version"], text=True).strip()


def checkpoint(db, path):
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    with closing(sqlite3.connect(temporary)) as snapshot:
        db.backup(snapshot)
    os.replace(temporary, path)


def recover(db, root, case_count):
    checkpoints = list(root.glob("pending-*.sqlite"))
    if not checkpoints:
        return
    if len(checkpoints) != 1:
        raise ValueError("More than one attempt checkpoint exists.")
    path = checkpoints[0]
    saved = int(path.stem.removeprefix("pending-"))
    if saved == case_count:
        with closing(sqlite3.connect(path)) as snapshot:
            snapshot.backup(db)
    elif saved != case_count - 1:
        raise ValueError("The checkpoint and benchmark report disagree.")
    path.unlink()


def evaluate(root, mode, count, seed, max_input, *, run_task=task, oracle=False):
    state = str(root.resolve() / "state")
    with longrun.environment({"MEMORY_STATE": state}):
        return evaluate_store(root, mode, count, seed, max_input, run_task, oracle)


def evaluate_store(root, mode, count, seed, max_input, run_task, oracle):
    root = root.resolve()
    setup = random.Random(seed)
    rules = longrun.build_rules(setup)
    shapes = longrun.build_tasks(setup, rules, count)
    change_at = count // 2
    changed = sorted(setup.sample(range(len(rules)), round(0.25 * len(rules))))
    verbs = random.Random(f"verbs:{seed}")
    verb_list = [verbs.choice(VERBS) for _ in range(count)]
    report_path = root / "report.json"
    repo = root / "repo"
    expected = fingerprint(mode, count, seed, oracle, run_task)
    if report_path.exists():
        manifest = json.loads(report_path.read_text())
        different = [k for k, v in expected.items() if manifest.get(k) != v]
        if different:
            raise ValueError(f"Run settings changed: {', '.join(different)}.")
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
            **expected,
            "ids": ids,
            "contract_change_before_task": change_at,
            "contract_change_applied": False,
            "cases": [],
        }
        save(report_path, manifest)
    rows = manifest["cases"]
    recover(db.db, root, len(rows))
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
        pending = root / f"pending-{len(rows)}.sqlite"
        checkpoint(db.db, pending)
        if item["index"] >= change_at and not manifest["contract_change_applied"]:
            for index in changed:
                rules[index]["value"] += 1
                ids[index] = add_rule(db, rules[index], replaces=ids[index])
            if len(set(ids)) != len(rules):
                raise AssertionError("A contract change merged two rules.")
            manifest["ids"] = ids
            manifest["contract_change_applied"] = True
        name = f"t{item['index']:04d}"
        needed = [rules[i] for i in item["needed"]]
        prompt = live_prompt(item["shape"], verb_list[item["index"]], needed)
        if oracle and needed:
            prompt += "\n\nVerified project rules:\n" + "\n".join(
                longrun.rule_text(rule) + " " + longrun.rule_example(rule)
                for rule in needed
            )
        path = root / "worktrees" / name
        if path.exists():
            # An interrupted task leaves its worktree. Start that task again from HEAD.
            git(repo, "worktree", "remove", "--force", str(path))
        git(repo, "worktree", "add", "-q", "--detach", str(path), "HEAD")
        attempt = f"{name}-{uuid.uuid4().hex}"
        trace = root / "traces" / (attempt + ".jsonl")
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
                "attempt": attempt,
                "trace": str(trace.relative_to(root)),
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
        pending.unlink()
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
    parser.add_argument(
        "--oracle", action="store_true", help="Supply the known rules directly."
    )
    args = parser.parse_args()
    manifest = evaluate(
        args.output,
        args.mode,
        args.tasks,
        args.seed,
        args.max_input_tokens,
        oracle=args.oracle,
    )
    print(json.dumps(windows(manifest["cases"], args.window), indent=2))
