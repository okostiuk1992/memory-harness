"""Run hundreds of simulated tasks through one store to test whether a memory policy learns.

The store, the classifier rules, the ranking, and the policy are the shipped code.
Only the coding agent is simulated. The agent model has stated assumptions:

- With every required rule, a task passes with probability ``p_ok``.
- Without a required rule, it passes with probability ``p_miss``. Codex can infer some rules from code.
- If a same-topic rule from another domain arrives instead, the agent applies it with
  probability ``p_confuse``. The task then passes with probability ``p_wrong``.
- The agent notices that a rule is missing with probability ``p_search``. It then searches,
  at most twice. The second search sets ``stuck``. Codex cannot search for a rule that it does not know about.
- Uncached input is a base cost plus a cost per delivered record and per follow-up search.
  A lognormal factor adds the variation seen between identical Codex sessions.

The defaults approximate the recorded coding runs. They do not predict Codex behavior.
Use the results to compare policies under the same assumptions, not to estimate real costs.
"""

import argparse
import contextlib
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import tempfile
from pathlib import Path

import project_memory
from project_memory.store import Store

DOMAINS = [
    {"id": "billing", "name": "Billing", "aliases": ["invoice"]},
    {"id": "refunds", "name": "Refunds", "parent": "billing", "aliases": ["refund"]},
    {"id": "shipping", "name": "Shipping", "aliases": ["delivery"]},
    {
        "id": "carriers",
        "name": "Carriers",
        "parent": "shipping",
        "aliases": ["carrier"],
    },
    {"id": "inventory", "name": "Inventory", "aliases": ["stock"]},
    {"id": "payroll", "name": "Payroll", "aliases": ["salary"]},
    {"id": "support", "name": "Support", "aliases": ["ticket"]},
    {"id": "compliance", "name": "Compliance", "aliases": ["audit"]},
]
TOPICS = [
    ("settlement window", "days"),
    ("rounding quantum", "cents"),
    ("grace period", "hours"),
    ("batch size", "items"),
    ("retry limit", "attempts"),
    ("approval threshold", "units"),
    ("escalation delay", "minutes"),
    ("archive horizon", "months"),
    ("label prefix length", "characters"),
    ("reminder interval", "days"),
    ("credit ceiling", "dollars"),
    ("sampling rate", "percent"),
]
VERBS = (("Fix", "fix"), ("Add", "feature"), ("Test", "test"))
MIX = {"named": 0.35, "unnamed": 0.25, "reference": 0.15, "pair": 0.10, "self": 0.15}
# Each variant names its policy and first lookup, so a change of a default changes no variant.
GREEDY_FIXED = {"MEMORY_ADAPTIVE_POLICY": "greedy", "MEMORY_ADAPTIVE_INITIAL": "fixed"}
VARIANTS = {
    "off": ("off", {}),
    "fixed": ("fixed", {}),
    "rules-ucb": ("rules", {}),
    "laya-greedy": ("laya", GREEDY_FIXED),
    "domain-greedy": ("domain", GREEDY_FIXED),
    "domain-greedy-learned": (
        "domain",
        {**GREEDY_FIXED, "MEMORY_ADAPTIVE_INITIAL": "learned"},
    ),
    "domain-ucb": ("domain", {**GREEDY_FIXED, "MEMORY_ADAPTIVE_POLICY": "ucb"}),
    "domain-ucb-learned": (
        "domain",
        {"MEMORY_ADAPTIVE_POLICY": "ucb", "MEMORY_ADAPTIVE_INITIAL": "learned"},
    ),
    # The first lookup always returns up to three records. No policy chooses its depth.
    "domain-greedy-three": (
        "domain",
        {**GREEDY_FIXED, "MEMORY_ADAPTIVE_INITIAL": "three"},
    ),
}
DEFAULTS = {
    "p_ok": 0.97,
    "p_miss": 0.45,
    "p_wrong": 0.10,
    "p_confuse": 0.5,
    "p_search": 0.6,
    "base": 24000,
    "per_record": 700,
    "per_followup": 4500,
    "sigma": 0.3,
}


def reference(rng):
    letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
    return f"{letters}{rng.randrange(1000, 9999)}"


def build_rules(rng, per_topic=3):
    """Assign each topic to several domains, so a topic alone is ambiguous."""
    rules = []
    used = set()
    for topic, unit in TOPICS:
        for domain in rng.sample(DOMAINS, per_topic):
            ref = reference(rng)
            while ref in used:
                ref = reference(rng)
            used.add(ref)
            rules.append(
                {
                    "domain": domain["id"],
                    "name": domain["name"],
                    "topic": topic,
                    "unit": unit,
                    "value": rng.randrange(2, 97),
                    "ref": ref,
                    # Half of the rules omit the domain name, as many real rules do.
                    "named": rng.random() < 0.5,
                }
            )
    return rules


def fixture_task(rule):
    # The store merges records with the same task and text. Two domains can share a text.
    return "fixture-" + rule["ref"].lower()


def seed_rule(store, rule, evidence, replaces=None):
    task = fixture_task(rule)
    store.start(task, "Load one fixture rule.", "fixed")
    mid = store.submit(task, rule_text(rule), evidence, [rule["domain"]], "rule")["id"]
    store.edit(
        mid, "verify", "Fixture check.", replaces=replaces, example=rule_example(rule)
    )
    return mid


def rule_text(rule):
    subject = rule["name"] if rule["named"] else "The"
    return f"{subject} {rule['topic']} is {rule['value']} {rule['unit']}."


def rule_example(rule):
    return f"{rule['ref']}: {rule['value']} {rule['unit']} applies."


def build_tasks(rng, rules, count):
    tasks = []
    names = list(MIX)
    weights = [MIX[n] for n in names]
    for i in range(count):
        shape = rng.choices(names, weights)[0]
        verb, _ = rng.choice(VERBS)
        if shape == "self":
            prompt = f"{verb} the docstring of the logging helper."
            needed = []
        elif shape == "pair":
            first = rng.randrange(len(rules))
            second = rng.choice(
                [
                    j
                    for j, r in enumerate(rules)
                    if r["domain"] != rules[first]["domain"]
                ]
            )
            a, b = rules[first], rules[second]
            prompt = (
                f"{verb} a report that combines the {a['topic']} for {a['name']} "
                f"with the {b['topic']} for {b['name']}."
            )
            needed = [first, second]
        else:
            index = rng.randrange(len(rules))
            rule = rules[index]
            if shape == "named":
                prompt = f"{verb} the {rule['topic']} handling for {rule['name']}."
            elif shape == "unnamed":
                prompt = f"{verb} the {rule['topic']} handling."
            else:
                prompt = f"{verb} the handling for case {rule['ref']}."
            needed = [index]
        tasks.append({"index": i, "shape": shape, "prompt": prompt, "needed": needed})
    return tasks


@contextlib.contextmanager
def environment(values):
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def simulate(variant, seed, count, params, change_share=0.25):
    mode, env = VARIANTS[variant]
    setup = random.Random(seed)
    rules = build_rules(setup)
    tasks = build_tasks(setup, rules, count)
    change_at = count // 2
    changed = set(setup.sample(range(len(rules)), round(change_share * len(rules))))
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "repo"
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".memory").mkdir()
        (root / ".memory/domains.json").write_text(
            json.dumps({"version": 1, "domains": DOMAINS})
        )
        values = {
            "MEMORY_CLASSIFIER": "rules",
            "MEMORY_SOCKET": str(Path(folder) / "absent.sock"),
            **env,
        }
        with environment(values):
            store = Store(root, Path(folder) / "state")
            ids = [seed_rule(store, rule, "Fixture owner.") for rule in rules]
            if len(set(ids)) != len(rules):
                raise AssertionError("Distinct fixture rules received the same record.")
            log = []
            for task in tasks:
                if task["index"] == change_at:
                    for index in sorted(changed):
                        rule = rules[index]
                        rule["value"] += 1
                        ids[index] = seed_rule(
                            store, rule, "Contract change.", replaces=ids[index]
                        )
                    if len(set(ids)) != len(rules):
                        raise AssertionError("A contract change merged two rules.")
                log.append(run_task(store, mode, task, rules, ids, seed, params))
            store.db.close()
    return log


def run_task(store, mode, task, rules, ids, seed, params):
    # One random stream per task and seed gives every variant the same draws.
    rng = random.Random(f"{seed}:{task['index']}")
    name = f"t{task['index']}"
    needed = {ids[i] for i in task["needed"]}
    topic_of = {ids[i]: rules[i]["topic"] for i in range(len(rules))}
    store.start(name, task["prompt"], mode)
    delivered, seen, followups, confused = set(), 0, 0, False
    action = None
    if mode != "off":
        result = store.recall(name, task["prompt"], "initial")
        action = result["action"]
        delivered = {r["id"] for r in result["records"]}
        seen = len(result["records"])
    at_start = needed <= delivered
    aware = rng.random() < params["p_search"]
    if mode != "off" and aware:
        for attempt in range(2):
            missing = sorted(needed - delivered)
            if not missing:
                break
            target = rules[ids.index(missing[0])]
            lookalike = any(
                topic_of.get(d) == target["topic"] and d not in needed
                for d in delivered
            )
            if lookalike and rng.random() < params["p_confuse"]:
                confused = True
                break
            query = (
                f"@domain({target['domain']}) {target['topic']}"
                if rng.random() < 0.7
                else f"{target['topic']} for {target['name']}"
            )
            result = store.recall(name, query, stuck=attempt == 1)
            followups += 1
            delivered |= {r["id"] for r in result["records"]}
            seen += len(result["records"])
    complete = needed <= delivered
    if confused:
        chance = params["p_wrong"]
    else:
        chance = params["p_ok"] if complete else params["p_miss"]
    passed = rng.random() < chance
    noise = math.exp(rng.gauss(-(params["sigma"] ** 2) / 2, params["sigma"]))
    cost = round(
        (
            params["base"]
            + params["per_record"] * seen
            + params["per_followup"] * followups
        )
        * noise
    )
    store.outcome(name, passed, "Simulated verifier.", cost)
    return {
        "index": task["index"],
        "shape": task["shape"],
        "passed": passed,
        "uncached": cost,
        "records": seen,
        "followups": followups,
        "at_start": at_start,
        "confused": confused,
        "initial_action": action,
    }


def bootstrap(values, rng, samples=4000):
    if len(values) < 2:
        return None
    means = sorted(
        statistics.fmean(rng.choices(values, k=len(values))) for _ in range(samples)
    )
    return [
        round(means[int(0.025 * samples)], 4),
        round(means[int(0.975 * samples) - 1], 4),
    ]


def summarize(logs, window):
    """Average each window over seeds. Report the change from the first to the last window."""
    rng = random.Random(0)
    flat = [row for log in logs for row in log]
    needing = [r for r in flat if r["shape"] != "self"]
    passed = sum(r["passed"] for r in flat)
    result = {
        "tasks": len(flat),
        "pass_rate": round(passed / len(flat), 4),
        "mean_uncached": round(statistics.fmean(r["uncached"] for r in flat)),
        "uncached_per_success": round(sum(r["uncached"] for r in flat) / passed)
        if passed
        else None,
        "required_at_start": round(statistics.fmean(r["at_start"] for r in needing), 4),
        "followups_per_task": round(statistics.fmean(r["followups"] for r in flat), 3),
        "records_per_task": round(statistics.fmean(r["records"] for r in flat), 3),
        "confused_share": round(statistics.fmean(r["confused"] for r in flat), 4),
    }
    count = len(logs[0])
    windows = []
    for start in range(0, count, window):
        rows = [r for log in logs for r in log[start : start + window]]
        actions = {}
        for r in rows:
            if r["initial_action"]:
                actions[r["initial_action"]] = actions.get(r["initial_action"], 0) + 1
        windows.append(
            {
                "tasks": f"{start + 1}-{min(start + window, count)}",
                "pass_rate": round(statistics.fmean(r["passed"] for r in rows), 4),
                "mean_uncached": round(statistics.fmean(r["uncached"] for r in rows)),
                "followups_per_task": round(
                    statistics.fmean(r["followups"] for r in rows), 3
                ),
                "initial_actions": dict(sorted(actions.items())),
            }
        )
    result["windows"] = windows

    def per_seed(rows, key):
        return statistics.fmean(r[key] for r in rows)

    for key in ("passed", "uncached"):
        deltas = [
            per_seed(log[-window:], key) - per_seed(log[:window], key) for log in logs
        ]
        label = "pass_rate" if key == "passed" else "mean_uncached"
        result[f"{label}_last_minus_first"] = {
            "mean": round(statistics.fmean(deltas), 4),
            "ci95_over_seeds": bootstrap(deltas, rng),
        }
    return result


def paired(logs, baseline):
    """Compare a variant with the baseline seed by seed over the same task stream."""
    rng = random.Random(1)
    out = {}
    for key, label in (("passed", "pass_rate"), ("uncached", "mean_uncached")):
        deltas = [
            statistics.fmean(r[key] for r in a) - statistics.fmean(r[key] for r in b)
            for a, b in zip(logs, baseline)
        ]
        ci = bootstrap(deltas, rng)
        out[label] = {
            "difference": round(statistics.fmean(deltas), 4),
            "ci95_over_seeds": ci,
            "ci_excludes_zero": bool(ci and (ci[0] > 0 or ci[1] < 0)),
        }
    return out


def cached(args, variant, seed, params):
    """Reuse a saved log for the same source, variant, seed, task count, and assumptions."""
    if args.logs is None:
        return simulate(variant, seed, args.tasks, params)
    # The package comes from pebbletrail. Hash the installed sources.
    package = Path(project_memory.__file__).parent
    sources = [Path(__file__)] + [package / f for f in ("store.py", "catalog.py")]
    key = hashlib.sha256(
        json.dumps([variant, seed, args.tasks, params]).encode()
        + b"".join(p.read_bytes() for p in sources)
    ).hexdigest()[:16]
    path = args.logs / f"{variant}-{seed}-{key}.json"
    if path.exists():
        return json.loads(path.read_text())
    log = simulate(variant, seed, args.tasks, params)
    args.logs.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log))
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--tasks", type=int, default=400)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--window", type=int, default=50)
    parser.add_argument("--baseline", default="fixed", choices=sorted(VARIANTS))
    parser.add_argument(
        "--variants", nargs="+", default=list(VARIANTS), choices=sorted(VARIANTS)
    )
    parser.add_argument(
        "--logs", type=Path, help="Save and reuse per-seed logs in this directory."
    )
    for key, value in DEFAULTS.items():
        parser.add_argument(
            "--" + key.replace("_", "-"), type=type(value), default=value
        )
    args = parser.parse_args()
    if args.tasks < 2 * args.window or args.seeds < 1:
        parser.error("Use at least two windows of tasks and one seed.")
    params = {k: getattr(args, k) for k in DEFAULTS}
    variants = list(dict.fromkeys([args.baseline, *args.variants]))
    logs = {
        v: [cached(args, v, s, params) for s in range(args.seeds)] for v in variants
    }
    report = {
        "assumptions": params,
        "tasks_per_seed": args.tasks,
        "seeds": args.seeds,
        "window": args.window,
        "mix": MIX,
        "rules": len(TOPICS) * 3,
        "contract_changes": "25% of rules change before the middle task.",
        "baseline": args.baseline,
        "variants": {v: summarize(logs[v], args.window) for v in variants},
        "versus_baseline": {
            v: paired(logs[v], logs[args.baseline])
            for v in variants
            if v != args.baseline
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    for v in variants:
        s = report["variants"][v]
        print(
            f"{v:24} pass {s['pass_rate']:.3f}  uncached {s['mean_uncached']:>6}  "
            f"start {s['required_at_start']:.3f}  follow {s['followups_per_task']:.2f}  "
            f"learn {s['pass_rate_last_minus_first']['mean']:+.3f}"
        )


if __name__ == "__main__":
    main()
