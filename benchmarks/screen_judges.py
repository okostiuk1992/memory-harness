"""Screen judges of applicability on the records that an arm delivers.

The Phase 8 verifier asks a judge one question for each record that the guarded arm
delivers: does this rule govern the requested work? The arm keeps the records that the
judge accepts. The script reads the stored deliveries of the arm, so it runs no embedder.

Each judge returns the probability that the rule applies, or None when it abstains. The
script caches every judgment, tunes the keep cutoff on dev only, writes one prediction file
per judge, and scores the predictions with screen_retrieval.py. An abstention keeps the
record, so a judge that knows nothing changes nothing.

Judges:

- llm: a local OpenAI-compatible model. It answers A for yes or B for no, and the score
  is P(A) / (P(A) + P(B)) from the token log-probabilities.
- laya: Laya in this process, with its yes-or-no question type that can abstain.

With --mode select, the script runs the Phase 8 selector instead. Its candidates are the
records of the arm and the top k of one embedder. The model reads the task and all
candidates in one prompt, and returns the rules that the task needs: at most two, or none.
With --selector codex, Codex with the live model selects in a read-only turn. That turn
uses the Codex quota. --splits limits the calls to some splits. The other queries keep the
deliveries of the arm, so only the named splits measure the selector.
"""

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import leaderboard
import memory_world
import screen_retrieval

from project_memory import codex
from project_memory.catalog import terms
from project_memory.store import informative_words

ROOT = Path(__file__).resolve().parents[1]
ARM = "harness-filenames+minilm-l6-guarded"
# Each question is one prompt variant. Tune the choice on dev only.
QUESTIONS = {
    "governs": "Does this rule govern the requested work?",
    "needs": "Does doing this task correctly require the value or constraint that this "
    "rule states? A task that only touches the same code without depending on that "
    "value does not require it.",
}
Judge = Callable[[str, str], float | None]
Selector = Callable[[str, list[str]], list[int]]
MAX_SELECTED = 2
SELECT_QUESTION = (
    "Which of these rules does doing the task correctly require? A task requires a rule "
    "only when it needs the value or constraint that the rule states. A task that only "
    "touches the same code without depending on that value does not require it. A task "
    "can require two rules. "
    'Return JSON {"rules": [...]} with the letters of the required rules, at most two, '
    "or an empty list when the task requires none."
)


def llm_judge(url: str, model: str, question: str = QUESTIONS["governs"]) -> Judge:
    def ask(task: str, rule: str) -> float | None:
        prompt = (
            f"Task: {task}\nRule: {rule}\n{question} "
            "Answer A for yes or B for no. Answer with one letter."
        )
        body = json.dumps(
            {
                "model": model,
                "temperature": 0,
                "max_tokens": 1,
                "logprobs": True,
                "top_logprobs": 10,
                "messages": [{"role": "user", "content": prompt}],
            }
        ).encode()
        request = urllib.request.Request(
            url.rstrip("/") + "/chat/completions",
            body,
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            choice = json.load(response)["choices"][0]
        mass = {"A": 0.0, "B": 0.0}
        for item in choice["logprobs"]["content"][0]["top_logprobs"]:
            token = item["token"].strip().upper()
            if token in mass:
                mass[token] += math.exp(item["logprob"])
        total = mass["A"] + mass["B"]
        return mass["A"] / total if total else None

    return ask


def laya_judge(
    model_dir: Path, device: str, question: str = QUESTIONS["governs"]
) -> Judge:
    import laya  # Optional dependency for screens only.

    agent = laya.load(str(model_dir.resolve(strict=True)), device=device, vegaml=False)

    def ask(task: str, rule: str) -> float | None:
        ask = {"type": "noul", "instructions": f"{question} Rule: {rule}"}
        answer = agent.predict(task, {"applies": ask})["answers"]["applies"]
        return None if answer.get("abstain") else float(answer.get("noul", 0.0))

    return ask


def select_prompt(task: str, rules: list[str]) -> str:
    """Label the candidates with neutral letters, as the Laya label test advises."""
    listed = "\n".join(f"{chr(ord('A') + i)}. {rule}" for i, rule in enumerate(rules))
    return f"Task: {task}\n\nProject rules:\n{listed}\n\n{SELECT_QUESTION}"


def parse_selection(text: str, count: int) -> list[int]:
    """Return the positions of the chosen letters. Ignore unknown letters and extra picks."""
    match = re.search(r"\{.*\}", text, re.S)
    try:
        value = json.loads(match.group(0)) if match else {}
    except ValueError:
        value = {}
    letters = value.get("rules") if isinstance(value, dict) else None
    picked: list[int] = []
    for letter in letters if isinstance(letters, list) else []:
        if isinstance(letter, str) and len(letter.strip()) == 1:
            index = ord(letter.strip().upper()) - ord("A")
            if 0 <= index < count and index not in picked:
                picked.append(index)
    return picked[:MAX_SELECTED]


def llm_select(url: str, model: str) -> Selector:
    def ask(task: str, rules: list[str]) -> list[int]:
        body = json.dumps(
            {
                "model": model,
                "temperature": 0,
                "messages": [{"role": "user", "content": select_prompt(task, rules)}],
                "response_format": {"type": "json_object"},
            }
        ).encode()
        request = urllib.request.Request(
            url.rstrip("/") + "/chat/completions",
            body,
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            text = json.load(response)["choices"][0]["message"]["content"]
        return parse_selection(text, len(rules))

    return ask


CODEX_EFFORT = "medium"
CODEX_ANSWER = "Answer with the JSON object only. Do not run commands or read files."


def codex_select(traces: Path, usage: list[int]) -> Selector:
    """Select with the live Codex model in a read-only turn. Record the uncached input."""
    traces.mkdir(parents=True, exist_ok=True)

    def ask(task: str, rules: list[str]) -> list[int]:
        prompt = select_prompt(task, rules) + "\n\n" + CODEX_ANSWER
        with (
            codex.isolated_home() as home,
            tempfile.TemporaryDirectory() as empty,
        ):
            # Codex runs only in a git repository. The empty one gives it nothing to read.
            subprocess.run(["git", "init", "-q", empty], check=True)
            result = codex.run(
                empty,
                prompt,
                trace=traces / f"call-{len(usage) + 1:04d}.jsonl",
                sandbox="read-only",
                config=("-c", f'model_reasoning_effort="{CODEX_EFFORT}"'),
                timeout=180,
                home=home,
            )
        usage.append(codex.uncached_tokens(result["usage"]) or 0)
        return parse_selection(result["answer"], len(rules))

    return ask


def pools(
    delivered: dict[str, list[int]], top: dict[str, list[int]], size: int
) -> dict[str, list[int]]:
    """Return the records of the arm first, then the embedder top records not yet in the pool."""
    return {
        qid: list(dict.fromkeys([*rids, *top[qid][:size]]))
        for qid, rids in delivered.items()
    }


def selections(
    fixture: dict,
    pool: dict[str, list[int]],
    select: Selector,
    cache: Path,
    splits: tuple[str, ...] = ("dev", "test"),
) -> tuple[dict[str, list[int]], list[float]]:
    """Ask the selector once per query of the splits. Reuse the answers in the cache file."""
    saved = json.loads(cache.read_text()) if cache.is_file() else {}
    if saved and saved.get("fixture_sha256") != fixture["fixture_sha256"]:
        raise ValueError(f"The cache {cache} belongs to another fixture.")
    chosen: dict[str, list[int]] = saved.get("chosen", {})
    times: list[float] = saved.get("milliseconds", [])
    records = {r["id"]: r for r in fixture["records"]}
    for q in fixture["queries"]:
        if q["id"] in chosen or q["split"] not in splits:
            continue
        candidates = pool[q["id"]]
        start = time.perf_counter()
        picked = select(
            q["text"], [screen_retrieval.record_text(records[i]) for i in candidates]
        )
        times.append((time.perf_counter() - start) * 1000)
        chosen[q["id"]] = [candidates[i] for i in picked]
        cache.write_text(
            json.dumps(
                {
                    "fixture_sha256": fixture["fixture_sha256"],
                    "chosen": chosen,
                    "milliseconds": times,
                }
            )
            + "\n"
        )
    return chosen, times


def judgments(
    fixture: dict, delivered: dict[str, list[int]], judge: Judge, cache: Path
) -> tuple[dict[str, dict[str, float | None]], list[float]]:
    """Ask the judge about each delivered record. Reuse the answers in the cache file."""
    saved = json.loads(cache.read_text()) if cache.is_file() else {}
    if saved and saved.get("fixture_sha256") != fixture["fixture_sha256"]:
        raise ValueError(f"The cache {cache} belongs to another fixture.")
    answers: dict[str, dict[str, float | None]] = saved.get("answers", {})
    times: list[float] = saved.get("milliseconds", [])
    records = {r["id"]: r for r in fixture["records"]}
    for q in fixture["queries"]:
        row = answers.setdefault(q["id"], {})
        for rid in delivered[q["id"]]:
            if str(rid) in row:
                continue
            start = time.perf_counter()
            row[str(rid)] = judge(q["text"], screen_retrieval.record_text(records[rid]))
            times.append((time.perf_counter() - start) * 1000)
        cache.write_text(
            json.dumps(
                {
                    "fixture_sha256": fixture["fixture_sha256"],
                    "answers": answers,
                    "milliseconds": times,
                }
            )
            + "\n"
        )
    return answers, times


def keep(
    delivered: dict[str, list[int]],
    answers: dict[str, dict[str, float | None]],
    cutoff: float,
) -> dict[str, list[int]]:
    """Keep a record when the judge abstains or scores it at the cutoff or above."""
    return {
        qid: [
            rid
            for rid in rids
            if answers[qid][str(rid)] is None or answers[qid][str(rid)] >= cutoff
        ]
        for qid, rids in delivered.items()
    }


def overlaps(
    fixture: dict, delivered: dict[str, list[int]]
) -> dict[str, dict[str, float]]:
    """Return the share of each query's informative words that each delivered record holds."""
    records = {r["id"]: r for r in fixture["records"]}
    shares: dict[str, dict[str, float]] = {}
    for q in fixture["queries"]:
        asked = informative_words(q["text"])
        shares[q["id"]] = {
            str(rid): (
                len(asked & set(terms(screen_retrieval.record_text(records[rid]))))
                / len(asked)
                if asked
                else 0.0
            )
            for rid in delivered[q["id"]]
        }
    return shares


def gated(
    answers: dict[str, dict[str, float | None]],
    shares: dict[str, dict[str, float]],
    gate: float,
) -> dict[str, dict[str, float | None]]:
    """Ask the judge only about a weak match: a record that holds less than `gate` of the words.

    A record that the gate passes keeps its place, as an abstention does.
    """
    return {
        qid: {
            rid: (score if shares[qid][rid] < gate else None)
            for rid, score in row.items()
        }
        for qid, row in answers.items()
    }


def judged(answers: dict[str, dict[str, float | None]], queries: list[dict]) -> int:
    """Count the judge calls on these queries. A record that the gate passes needs none."""
    return sum(
        score is not None for q in queries for score in answers[q["id"]].values()
    )


def tune_gate(
    dev: list[dict],
    delivered: dict[str, list[int]],
    answers: dict[str, dict[str, float | None]],
    shares: dict[str, dict[str, float]],
) -> tuple[float, float]:
    """Return the dev-best gate and cutoff. Ties go to fewer judge calls, then fewer drops."""
    best: tuple[tuple[float, int, float], float, float] | None = None
    for gate in [step / 20 for step in range(21)]:
        asked = gated(answers, shares, gate)
        for cutoff in [step / 40 for step in range(41)]:
            key = (
                dev_value(dev, keep(delivered, asked, cutoff)),
                -judged(asked, dev),
                -cutoff,
            )
            if best is None or key > best[0]:
                best = (key, gate, cutoff)
    assert best is not None
    return best[1], best[2]


def dev_value(dev: list[dict], delivered: dict[str, list[int]]) -> float:
    """Score dev queries as the tuned screen arms do: complete or abstained, minus extras."""
    value = 0.0
    for q in dev:
        got, expected = set(delivered[q["id"]]), set(q["expected"])
        value += (expected <= got if expected else not got) - 0.25 * len(got - expected)
    return value


def tune(
    dev: list[dict],
    delivered: dict[str, list[int]],
    answers: dict[str, dict[str, float | None]],
) -> float:
    """Return the dev-best cutoff. Ties go to the lowest cutoff, which drops fewest records."""
    cutoffs = [step / 40 for step in range(41)]
    return max(cutoffs, key=lambda c: (dev_value(dev, keep(delivered, answers, c)), -c))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "output", type=Path, help="Directory for judgments and reports."
    )
    parser.add_argument("--models", type=Path, default=ROOT / "runs/screen/models")
    parser.add_argument("--arm", default=ARM)
    parser.add_argument("--llm-url", help="OpenAI-compatible base URL.")
    parser.add_argument("--llm-model", default="qwen2.5-7b-instruct")
    parser.add_argument("--laya-model", type=Path, help="Laya model directory.")
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--questions", nargs="+", choices=list(QUESTIONS), default=list(QUESTIONS)
    )
    parser.add_argument(
        "--cutoff",
        type=float,
        help="Use this keep cutoff, tuned on the main fixture, instead of tuning on dev.",
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Also write a gated verifier that asks the judge only about weak matches.",
    )
    parser.add_argument(
        "--gate-share",
        type=float,
        help="Use this gate, tuned on the main fixture, instead of tuning on dev.",
    )
    parser.add_argument(
        "--gate-cutoff",
        type=float,
        help="Use this keep cutoff for the gated verifier with --gate-share.",
    )
    parser.add_argument("--seed", type=int, default=memory_world.SEED)
    parser.add_argument("--mode", choices=("verify", "select"), default="verify")
    parser.add_argument(
        "--embedder", default="minilm-l6", help="The candidate source of the selector."
    )
    parser.add_argument(
        "--selector",
        choices=("llm", "codex"),
        default="llm",
        help="The selector: the local model at --llm-url, or Codex with the live model.",
    )
    parser.add_argument(
        "--splits",
        nargs="+",
        choices=("dev", "test"),
        default=["dev", "test"],
        help="Ask the selector only on these splits.",
    )
    parser.add_argument(
        "--pool-sizes",
        type=int,
        nargs="+",
        default=[1, 2, 3],
        help="Embedder records in the selector pool. Pick the size on dev.",
    )
    args = parser.parse_args()
    if not args.llm_url and not args.laya_model and args.selector != "codex":
        parser.error("Name a judge: --llm-url or --laya-model.")
    if args.mode == "select" and args.selector == "llm" and not args.llm_url:
        parser.error("The llm selector needs --llm-url.")
    fixture = memory_world.build(args.seed)
    base_path = args.models / f"retrieval-{args.arm}.json"
    base = json.loads(base_path.read_text())
    if base["fixture_sha256"] != fixture["fixture_sha256"]:
        parser.error(f"The fixture of {base_path} differs from seed {args.seed}.")
    delivered = base["delivered"]
    dev = [q for q in fixture["queries"] if q["split"] == "dev"]
    args.output.mkdir(parents=True, exist_ok=True)

    specs = [f"{args.arm}={base_path}"]
    if args.mode == "select":
        top_path = args.models / f"retrieval-{args.embedder}-top3.json"
        top = json.loads(top_path.read_text())
        if top["fixture_sha256"] != fixture["fixture_sha256"]:
            parser.error(f"The fixture of {top_path} differs from seed {args.seed}.")
        splits = tuple(args.splits)
        for size in args.pool_sizes:
            usage: list[int] = []
            name = f"select-{args.selector}-{args.embedder}-top{size}"
            if args.selector == "codex":
                select = codex_select(args.output / f"traces-{name}", usage)
                model = codex.MODEL
            else:
                select = llm_select(args.llm_url, args.llm_model)
                model = args.llm_model
            print(f"Selecting with {name}.", flush=True)
            pool = pools(delivered, top["delivered"], size)
            chosen, times = selections(
                fixture, pool, select, args.output / f"judgments-{name}.json", splits
            )
            # A query outside the splits keeps the deliveries of the arm.
            chosen = {**delivered, **chosen}
            calls = statistics.median(times) if times else 0.0
            arm = f"{args.arm}-{name}"
            path = args.output / f"retrieval-{arm}.json"
            path.write_text(
                json.dumps(
                    {
                        "fixture_sha256": fixture["fixture_sha256"],
                        "configuration": f"{args.arm} plus the {args.embedder} top {size}; "
                        f"the {model} selector keeps at most {MAX_SELECTED} records",
                        "delivered": chosen,
                        # One selector call per query, after the arm and the embedder.
                        "median_lookup_ms": (base["median_lookup_ms"] or 0) + calls,
                        "metrics": {
                            "pool_size": size,
                            "selector_splits": list(splits),
                            "selector_calls": len(times),
                            "selector_uncached_input": usage,
                            "median_selector_ms": round(calls, 1),
                            "dev_value": dev_value(dev, chosen),
                        },
                    }
                )
                + "\n"
            )
            specs.append(f"{arm}={path}")
            print(
                f"  dev value {dev_value(dev, chosen):.2f}, {len(times)} calls, "
                f"median {calls:.0f} ms",
                flush=True,
            )
        args.questions = []

    judges: list[tuple[str, Callable[[str], Judge]]] = []
    if args.llm_url and args.mode == "verify":
        judges.append(("llm", lambda q: llm_judge(args.llm_url, args.llm_model, q)))
    if args.laya_model and args.mode == "verify":
        # Load Laya once and reuse it for each question.
        laya_agents: dict[str, Judge] = {}
        judges.append(
            (
                "laya",
                lambda q: laya_agents.setdefault(
                    q, laya_judge(args.laya_model, args.device, q)
                ),
            )
        )
    for (judge_name, make), (prompt, question) in (
        (j, q) for j in judges for q in QUESTIONS.items() if q[0] in args.questions
    ):
        name = f"{judge_name}-{prompt}"
        print(f"Judging with {name}.", flush=True)
        answers, times = judgments(
            fixture, delivered, make(question), args.output / f"judgments-{name}.json"
        )
        # A confirmation run keeps the cutoff from the main fixture instead of tuning again.
        cutoff = (
            args.cutoff if args.cutoff is not None else tune(dev, delivered, answers)
        )
        verified = keep(delivered, answers, cutoff)
        calls = statistics.median(times) if times else 0.0
        arm = f"{args.arm}-verify-{name}"
        path = args.output / f"retrieval-{arm}.json"
        path.write_text(
            json.dumps(
                {
                    "fixture_sha256": fixture["fixture_sha256"],
                    "configuration": f"{args.arm}, then keep each record that the {name} judge "
                    f"scores at least {cutoff:.3f} for: {question}",
                    "delivered": verified,
                    # The verifier adds one judge call for each delivered record.
                    "median_lookup_ms": (base["median_lookup_ms"] or 0) + calls,
                    "metrics": {
                        "cutoff": cutoff,
                        "judge_calls": len(times),
                        "median_judge_ms": round(calls, 1),
                        "abstained": sum(
                            v is None for row in answers.values() for v in row.values()
                        ),
                    },
                }
            )
            + "\n"
        )
        specs.append(f"{arm}={path}")
        print(
            f"  cutoff {cutoff:.3f}, {len(times)} calls, median {calls:.0f} ms",
            flush=True,
        )
        if not args.gate:
            continue

        # The gated verifier reuses the cached judgments, so it makes no new judge calls.
        shares = overlaps(fixture, delivered)
        if args.gate_share is not None and args.gate_cutoff is not None:
            gate, gate_cutoff = args.gate_share, args.gate_cutoff
        elif args.gate_share is None and args.gate_cutoff is None:
            gate, gate_cutoff = tune_gate(dev, delivered, answers, shares)
        else:
            parser.error("Give both --gate-share and --gate-cutoff, or neither.")
        asked = gated(answers, shares, gate)
        test = [q for q in fixture["queries"] if q["split"] == "test"]
        gated_arm = f"{arm}-gate"
        path = args.output / f"retrieval-{gated_arm}.json"
        path.write_text(
            json.dumps(
                {
                    "fixture_sha256": fixture["fixture_sha256"],
                    "configuration": f"{args.arm}, then ask the {name} judge only about a "
                    f"record that holds less than {gate:.2f} of the informative query "
                    f"words, and keep it when the judge scores at least {gate_cutoff:.3f}",
                    "delivered": keep(delivered, asked, gate_cutoff),
                    # Each judge call of a query adds the median call time to its lookup.
                    "median_lookup_ms": (base["median_lookup_ms"] or 0)
                    + statistics.median(
                        judged(asked, [q]) * calls for q in fixture["queries"]
                    ),
                    "metrics": {
                        "gate": gate,
                        "cutoff": gate_cutoff,
                        "judge_calls_dev": judged(asked, dev),
                        "judge_calls_test": judged(asked, test),
                        "records_dev": judged(answers, dev),
                        "records_test": judged(answers, test),
                        "median_judge_ms": round(calls, 1),
                    },
                }
            )
            + "\n"
        )
        specs.append(f"{gated_arm}={path}")
        print(
            f"  gate {gate:.2f}, cutoff {gate_cutoff:.3f}, "
            f"{judged(asked, test)} of {judged(answers, test)} test records judged",
            flush=True,
        )
    report = screen_retrieval.run(specs, None, [], args.seed)
    (args.output / "retrieval-screen.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    for name in specs:
        arm = name.split("=", 1)[0]
        print(arm, json.dumps(report["scores"][arm]), file=sys.stdout)
    base_bits = report["outcomes"][args.arm]["exact"]
    for name in specs[1:]:
        arm = name.split("=", 1)[0]
        for split in args.splits if args.mode == "select" else ("dev", "test"):
            result = leaderboard.paired(
                base_bits[split], report["outcomes"][arm]["exact"][split]
            )
            print(f"{arm} {split} exact against {args.arm}: {json.dumps(result)}")


if __name__ == "__main__":
    main()
