"""Screen the frozen configuration on the labeled memory world without invoking Codex.

The arm returns the records that the shipped store delivers for each query, so
abstention counts. The export contains labels for dev queries only. The headline scores
use the test split. The arm needs the running worker.
"""

import argparse
import os
from pathlib import Path
from typing import Any

from memory_harness.retrieval.application.retrieval_screen import (
    run_retrieval_screen,
    write_retrieval_screen,
)
from memory_harness.retrieval.domain.memory_world import SEED


def print_scores(scores: dict[str, dict[str, Any]]) -> None:
    width = max(map(len, scores))
    print(
        f"{'arm':{width}}  complete  exact  extra  para   shared  none   rel-none  bytes   ms"
    )
    for name, s in scores.items():
        print(
            f"{name:{width}}  {s['test_complete']:.3f}     {s['test_exact']:.3f}  "
            f"{s['test_extra_per_query']:.2f}   {s['test_paraphrase_complete'] or 0:.3f}  "
            f"{s['test_shared_topic_exact'] or 0:.3f}   {s['test_none_abstained'] or 0:.2f}   "
            f"{s['test_related_none_abstained'] or 0:.2f}     "
            f"{s['test_context_bytes_per_query']:6.1f}  {s['median_lookup_ms'] or 0:.3f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--export", type=Path, help="Write the predictor input with dev labels only."
    )
    parser.add_argument(
        "--track",
        type=Path,
        help="Also write a compact copy without per-query rows, for results/.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=SEED,
        help="Fixture seed. Use another seed to confirm a selection on a fresh fixture.",
    )
    args = parser.parse_args()
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    try:
        result = run_retrieval_screen(args.export, args.seed)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    write_retrieval_screen(result, args.output, args.track)
    print_scores(result["scores"])
