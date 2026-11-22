"""Measure the learned wording rule on the screen fixture, in task order. Runs no model.

MEMORY_LEARNED_WORDING=on teaches a record the first query of a verified task that found
it. The static screen asks each paraphrase only once, so it cannot show this rule. This
check runs three phases in each project store:

1. Learn. Ask each paraphrase query once. When the first lookup misses the expected record,
   a simulated agent searches again with the topic and the domain name of the record. The
   task then passes if a search delivered the expected record.
2. Gain. Ask each paraphrase again, and ask the other paraphrase of its topic.
3. Harm. Ask every fixture query in a new task, and compare with the rule off.

The check fixes the first lookup at one record. The policy learns from the simulated
verdicts too, and a deeper first lookup would hide the effect of the ranking.

The agent is a simulation. Its second search assumes that the agent finds the right term
in the code. The gain phase assumes that the same wording returns. Report both phases.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import memory_world
from screen_retrieval import TYPES, score, seeded_stores

from project_memory.catalog import embed, worker_socket

ONE_RECORD = {"MEMORY_ADAPTIVE_INITIAL": "fixed"}
ARMS = {
    "lexical": {},
    "guarded": {
        "MEMORY_CLASSIFIER": "rules-modules",
        "MEMORY_RETRIEVAL": "hybrid",
        "MEMORY_VECTOR_GUARD": "on",
    },
}
PARAPHRASES = {t["phrase"]: t["paraphrases"] for t in memory_world.TOPICS}


def other_form(query: dict, record: dict) -> str | None:
    """Swap the topic paraphrase of a query for the other paraphrase of the same topic."""
    forms = PARAPHRASES.get(record["topic"], [])
    used = [f for f in forms if f in query["text"]]
    if len(used) != 1 or len(forms) != 2:
        return None
    other = next(f for f in forms if f != used[0])
    return query["text"].replace(used[0], other)


def follow_up(record: dict, catalog: dict) -> str:
    domain = next(d for d in catalog["domains"] if d["id"] == record["scopes"][0])
    return f"Look up the {record['topic']} for {domain['name']}."


def run_arm(fixture: dict, settings: dict[str, str]) -> dict:
    records = {r["id"]: r for r in fixture["records"]}
    paraphrases = [q for q in fixture["queries"] if q["type"] == "paraphrase"]
    with seeded_stores(fixture, settings) as (stores, mapping):

        def ask(task: str, query: dict, text: str, event: str = "initial") -> list:
            store = stores[query["project"]]
            if event == "initial":
                store.start(task, text, "domain")
            result = store.recall(task, text, event)
            return [mapping[(query["project"], r["id"])] for r in result["records"]]

        learn = []
        for q in paraphrases:
            task = "learn-" + q["id"]
            expected = records[q["expected"][0]]
            first = ask(task, q, q["text"])
            found = expected["id"] in first
            if not found:
                text = follow_up(expected, fixture["catalogs"][q["project"]])
                found = expected["id"] in ask(task, q, text, "follow-up")
            stores[q["project"]].outcome(
                task,
                found,
                "Simulated verifier: the expected record was delivered."
                if found
                else "Simulated verifier: no search delivered the expected record.",
            )
            learn.append({"query": q["id"], "first": first, "passed": found})

        gain: dict[str, dict[str, list[int]]] = {"repeat": {}, "other": {}}
        for q in paraphrases:
            gain["repeat"][q["id"]] = ask("repeat-" + q["id"], q, q["text"])
            text = other_form(q, records[q["expected"][0]])
            if text:
                gain["other"][q["id"]] = ask("other-" + q["id"], q, text)

        harm = {
            q["id"]: ask("again-" + q["id"], q, q["text"]) for q in fixture["queries"]
        }

    def exact(delivered: dict[str, list[int]]) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for q in paraphrases:
            if q["id"] in delivered:
                counts[q["split"] + "_asked"] += 1
                counts[q["split"] + "_exact"] += delivered[q["id"]] == q["expected"]
        return dict(counts)

    return {
        "learn": {
            "first_exact": sum(
                r["first"] == records_ids(fixture, r["query"]) for r in learn
            ),
            "passed": sum(r["passed"] for r in learn),
            "tasks": len(learn),
        },
        "repeat": exact(gain["repeat"]),
        "other_form": exact(gain["other"]),
        "harm": by_type(fixture, harm),
    }


def records_ids(fixture: dict, query_id: str) -> list[int]:
    return next(q["expected"] for q in fixture["queries"] if q["id"] == query_id)


def by_type(fixture: dict, delivered: dict[str, list[int]]) -> dict:
    rows = score(fixture, delivered)
    table: dict[str, dict[str, int]] = {}
    for split in ("dev", "test"):
        for kind in TYPES:
            chosen = [r for r in rows if r["split"] == split and r["type"] == kind]
            if chosen:
                table[f"{split}_{kind}"] = {
                    "queries": len(chosen),
                    "exact": sum(r["exact"] for r in chosen),
                    "extra": sum(r["extra"] for r in chosen),
                    "missing": sum(r["missing"] for r in chosen),
                    "first_correct": sum(r["reciprocal_rank"] == 1 for r in chosen),
                }
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--arm", choices=ARMS, action="append")
    args = parser.parse_args()
    arms = args.arm or list(ARMS)
    if "guarded" in arms and embed(["Check the worker."]) is None:
        raise ValueError(
            "Start the worker with `poetry run project-memory worker .model`."
        )
    socket = {"MEMORY_SOCKET": str(worker_socket())}
    report: dict = {"simulation": True, "settings": ONE_RECORD, "results": {}}
    for seed in args.seed or [memory_world.SEED, 2027]:
        fixture = memory_world.build(seed)
        for arm in arms:
            for rule in ("off", "on"):
                settings = {**ONE_RECORD, **ARMS[arm], "MEMORY_LEARNED_WORDING": rule}
                if arm == "guarded":
                    settings.update(socket)
                report["results"][f"{seed}/{arm}/{rule}"] = run_arm(fixture, settings)
                print(
                    seed,
                    arm,
                    rule,
                    json.dumps(report["results"][f"{seed}/{arm}/{rule}"]["repeat"]),
                )
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
