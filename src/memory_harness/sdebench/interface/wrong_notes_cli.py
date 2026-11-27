"""Write the wrong notes of the sde-bench gate test from memory-off result files."""

import argparse
from pathlib import Path

from memory_harness.sdebench.application.wrong_notes import write_wrong_notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="The notes file to write.")
    parser.add_argument(
        "results",
        type=Path,
        nargs="+",
        help="Memory-off result files, such as runs/sdebench/c1/sdebench/c1-a1-vanilla/coding/boltons.json.",
    )
    args = parser.parse_args()
    notes = write_wrong_notes(args.output, args.results)
    print(
        f"{len(notes['notes'])} notes, {len(notes['skipped'])} tasks skipped. "
        f"Wrote {args.output}."
    )
