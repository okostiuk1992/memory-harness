"""Compare two memory systems with local Codex on the pinned public cases."""

import argparse
from pathlib import Path

from memory_harness.live.application.vibemembench_cases import (
    prepare_vibemembench_cases,
)
from memory_harness.live.application.vibemembench_comparison import (
    ComparisonSettings,
    run_vibemembench_comparison,
)
from memory_harness.live.domain.vibemembench import (
    ARMS,
    DEFAULT_ARMS,
    parse_attempt_range,
)
from memory_harness.live.interface.console import print_progress
from memory_harness.shared.paths import REPOSITORY_ROOT

MANIFEST = REPOSITORY_ROOT / "benchmarks" / "vibemembench-smoke.json"
DEFAULT_HINDSIGHT_URL = "http://127.0.0.1:8888"


def attempt_range(value: str) -> tuple[str, int, int]:
    """Parse ARM=FIRST-LAST, the attempt numbers that one arm runs."""
    try:
        return parse_attempt_range(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def comparison_settings(args: argparse.Namespace) -> ComparisonSettings:
    return ComparisonSettings(
        output=args.output,
        prepared=args.prepared,
        bases=args.bases,
        upstream=args.upstream,
        hindsight_url=args.hindsight_url,
        hindsight_version=args.hindsight_version,
        manifest=args.manifest,
        arms=tuple(args.arms),
        jobs=args.jobs,
        attempts={arm: (low, high) for arm, low, high in args.attempts},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    unpack = commands.add_parser("prepare")
    unpack.add_argument("parquet", type=Path)
    unpack.add_argument("destination", type=Path)
    unpack.add_argument("--cached-pulls", type=Path)
    unpack.add_argument("--manifest", type=Path, default=MANIFEST)

    compare = commands.add_parser("run")
    compare.add_argument("output", type=lambda value: Path(value).resolve())
    compare.add_argument("--prepared", type=Path, required=True)
    compare.add_argument("--bases", type=Path, required=True)
    compare.add_argument("--upstream", type=Path, required=True)
    compare.add_argument("--hindsight-url", default=DEFAULT_HINDSIGHT_URL)
    compare.add_argument("--hindsight-version")
    compare.add_argument("--manifest", type=Path, default=MANIFEST)
    compare.add_argument("--arms", nargs="+", choices=ARMS, default=list(DEFAULT_ARMS))
    compare.add_argument("--jobs", type=int, default=1)
    compare.add_argument(
        "--attempts",
        nargs="+",
        type=attempt_range,
        default=[],
        metavar="ARM=FIRST-LAST",
        help="The attempt numbers of an arm. Each arm runs attempt 1 by default.",
    )

    args = parser.parse_args()
    if args.command == "prepare":
        prepare_vibemembench_cases(
            args.parquet, args.destination, args.cached_pulls, args.manifest
        )
    else:
        run_vibemembench_comparison(comparison_settings(args), print_progress)
