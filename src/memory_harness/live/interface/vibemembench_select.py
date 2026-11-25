"""Select VibeMemBench targets, check out their bases, and pin their history pull requests.

The selection keeps Python cases and takes one case from each repository. It keeps the
smoke cases and fills the rest with a seeded sample. For each target, the history is the
four latest pull requests merged before the base commit that changed a file of the gold
patch. When fewer than four exist, the latest merged pull requests fill the rest. GitHub
supplies the metadata through the gh CLI. The cache uses the format that
``vibemembench.py prepare --cached-pulls`` reads.
"""

import argparse
from pathlib import Path

from memory_harness.live.application.vibemembench_targets import (
    select_vibemembench_targets,
)
from memory_harness.live.interface.console import print_progress
from memory_harness.live.infrastructure.dataset import SMOKE_MANIFEST
from memory_harness.shared.paths import REPOSITORY_ROOT

DEFAULT_COUNT = 30
DEFAULT_SEED = 2026


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("parquet", type=Path)
    parser.add_argument("manifest", type=Path, help="The manifest to write.")
    parser.add_argument("--work", type=Path, default=REPOSITORY_ROOT / "runs/vmb")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)

    args = parser.parse_args()
    written = select_vibemembench_targets(
        args.parquet,
        args.manifest,
        SMOKE_MANIFEST,
        args.work,
        args.count,
        args.seed,
        print_progress,
    )
    print(f"{written} cases written to {args.manifest}")
