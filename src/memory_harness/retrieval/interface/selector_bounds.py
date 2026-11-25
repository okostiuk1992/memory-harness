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
from pathlib import Path
from typing import Any

from memory_harness.retrieval.application.selector_bounds import (
    DEFAULT_MODELS,
    MissingScreenInput,
    bound_selectors,
)
from memory_harness.retrieval.domain.selector_bounds import ARM, EMBEDDERS


def print_splits(report: dict[str, Any]) -> None:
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--arm", default=ARM)
    parser.add_argument("--embedders", nargs="+", default=list(EMBEDDERS))
    args = parser.parse_args()

    try:
        report = bound_selectors(args.output, args.models, args.arm, args.embedders)
    except MissingScreenInput as exc:
        parser.error(str(exc))
    print_splits(report)
