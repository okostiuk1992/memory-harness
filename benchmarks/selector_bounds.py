"""Bound what a judge of applicability can add to an arm, from stored screen results.

The script reads the per-query cases of the model screen and the top-3 deliveries of each
embedder. It runs no model. For each split it reports:

- the failures of the arm by query type;
- a perfect verifier: it keeps only the delivered records that are expected;
- a perfect selector: it returns the expected records when all of them are in its pool,
  which is the records of the arm plus the top 3 of one embedder;
- how often each embedder's top 3 holds the expected records of a paraphrase query;
- how often the embedder's top 1 agrees with the record that a related no-memory query gets.

Exact means that the delivered set equals the expected set.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARM = "harness-filenames+minilm-l6-guarded"
EMBEDDERS = ("minilm-l6", "gte-small", "bge-small")


def bounds(cases: list[dict], top3: dict[str, dict[str, list[int]]]) -> dict:
    """Return the failures and the bounds for the cases of one split."""
    exact = sum(c["exact"] for c in cases)
    verifier = sum(set(c["expected"]) <= set(c["delivered"]) for c in cases)
    paraphrases = [c for c in cases if c["type"] == "paraphrase"]
    related = [c for c in cases if c["type"] == "none_related" and c["delivered"]]

    result: dict = {
        "queries": len(cases),
        "exact": exact,
        "failures": dict(Counter(c["type"] for c in cases if not c["exact"])),
        "type_totals": dict(Counter(c["type"] for c in cases)),
        "perfect_verifier_exact": verifier,
        "related_no_memory_with_a_record": len(related),
        "selector": {},
    }

    for name, delivered in top3.items():
        pool = sum(
            set(c["expected"]) <= set(c["delivered"]) | set(delivered[c["query"]])
            for c in cases
        )
        result["selector"][name] = {
            "perfect_selector_exact": pool,
            "paraphrase_top3_hits": sum(
                set(c["expected"]) <= set(delivered[c["query"]]) for c in paraphrases
            ),
            "paraphrases": len(paraphrases),
            "related_top1_agrees": sum(
                delivered[c["query"]][0] in c["delivered"] for c in related
            ),
        }

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path, default=ROOT / "runs/screen/models")
    parser.add_argument("--arm", default=ARM)
    parser.add_argument("--embedders", nargs="+", default=list(EMBEDDERS))
    args = parser.parse_args()

    screen = json.loads((args.models / "retrieval-screen.json").read_text())
    if args.arm not in screen["cases"]:
        parser.error(
            f"The screen in {args.models} has no per-query cases for {args.arm}."
        )

    top3 = {}
    for name in args.embedders:
        path = args.models / f"retrieval-{name}-top3.json"
        if not path.is_file():
            parser.error(f"No top-3 deliveries for {name}: {path}")
        top3[name] = json.loads(path.read_text())["delivered"]

    cases = screen["cases"][args.arm]
    report = {
        "arm": args.arm,
        "fixture_sha256": screen["protocol"]["fixture_sha256"],
        "source": str(args.models.resolve().relative_to(ROOT))
        if args.models.resolve().is_relative_to(ROOT)
        else str(args.models),
        "splits": {
            split: bounds([c for c in cases if c["split"] == split], top3)
            for split in sorted({c["split"] for c in cases})
        },
    }

    args.output.write_text(json.dumps(report, indent=2) + "\n")
    for split, r in report["splits"].items():
        n = r["queries"]
        line = [
            f"{split}: exact {r['exact']}/{n}",
            f"verifier {r['perfect_verifier_exact']}/{n}",
            *(
                f"selector+{k} {v['perfect_selector_exact']}/{n}"
                for k, v in r["selector"].items()
            ),
        ]
        print(", ".join(line))


if __name__ == "__main__":
    main()
