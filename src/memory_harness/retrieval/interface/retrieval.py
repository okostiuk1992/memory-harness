"""Check retrieval on museum contracts without invoking Codex or training the policy.

The check runs the frozen configuration without the worker, so the vector fallback never
runs and the result does not depend on the embedder.
"""

import argparse
from pathlib import Path

from memory_harness.retrieval.application.museum_retrieval import (
    run_museum_retrieval_check,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(run_museum_retrieval_check(args.output))
