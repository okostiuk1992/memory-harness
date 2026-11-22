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
"""

import argparse
import json
import math
import statistics
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import memory_world
import screen_retrieval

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
    parser.add_argument("--seed", type=int, default=memory_world.SEED)
    args = parser.parse_args()
    if not args.llm_url and not args.laya_model:
        parser.error("Name a judge: --llm-url or --laya-model.")
    fixture = memory_world.build(args.seed)
    base_path = args.models / f"retrieval-{args.arm}.json"
    base = json.loads(base_path.read_text())
    if base["fixture_sha256"] != fixture["fixture_sha256"]:
        parser.error(f"The fixture of {base_path} differs from seed {args.seed}.")
    delivered = base["delivered"]
    dev = [q for q in fixture["queries"] if q["split"] == "dev"]
    args.output.mkdir(parents=True, exist_ok=True)

    judges: list[tuple[str, Callable[[str], Judge]]] = []
    if args.llm_url:
        judges.append(("llm", lambda q: llm_judge(args.llm_url, args.llm_model, q)))
    if args.laya_model:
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
    specs = [f"{args.arm}={base_path}"]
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
    report = screen_retrieval.run(specs, None, [], args.seed)
    (args.output / "retrieval-screen.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    for name in specs:
        arm = name.split("=", 1)[0]
        print(arm, json.dumps(report["scores"][arm]), file=sys.stdout)


if __name__ == "__main__":
    main()
