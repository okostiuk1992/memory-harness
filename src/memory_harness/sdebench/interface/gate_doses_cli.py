"""Replay the verification gate on sde-bench task stores that hold many wrong notes.

No agent runs. Start the embedding worker first.

    python benchmarks/sdebench_gate_doses.py CORPUS.json NOTES.json OUTPUT.json

CORPUS.json comes from `benchmarks/sdebench_corpus.py`. NOTES.json comes from
`benchmarks/sdebench_gate_notes.py`. The stores use the frozen configuration of the
MemConstruct that this interpreter imports.
"""

import argparse
import tempfile
from pathlib import Path

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.application.gate_doses import replay_gate_doses
from memory_harness.sdebench.domain.corpus import RECORD_CHARS
from memory_harness.sdebench.domain.note_doses import ARMS, DOSES, SEED
from memory_harness.sdebench.infrastructure.gate_results import mem_construct_commit

DEFAULT_WORKERS = 6


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("corpus", type=Path, help="The task corpora file.")
    parser.add_argument("notes", type=Path, help="The wrong notes file.")
    parser.add_argument("output", type=Path, help="The deliveries file to write.")
    parser.add_argument(
        "--seed", type=int, default=SEED, help="The seed of the note order."
    )
    parser.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS, help="Tasks in parallel."
    )
    parser.add_argument(
        "--record-chars",
        type=int,
        default=RECORD_CHARS,
        help="The largest record, in characters.",
    )
    parser.add_argument(
        "--task", action="append", default=[], help="Replay only this task."
    )
    parser.add_argument(
        "--first-test",
        type=Path,
        help="The result of the first gate test, to compare the own dose.",
    )
    parser.add_argument(
        "--mem-construct-commit",
        help="The MemConstruct commit to record. Default: read it from Git.",
    )
    parser.add_argument(
        "--work",
        type=Path,
        help="The folder for the stores. Default: a temporary folder.",
    )
    args = parser.parse_args()
    if args.workers < 1 or not 1 <= args.record_chars <= RECORD_CHARS:
        parser.error(
            f"Give at least 1 worker and from 1 to {RECORD_CHARS} record characters."
        )

    try:
        with tempfile.TemporaryDirectory() as temporary:
            replay = replay_gate_doses(
                args.corpus,
                args.notes,
                args.work or Path(temporary),
                args.output,
                args.record_chars,
                frozen_policy(),
                args.mem_construct_commit or mem_construct_commit(),
                args.seed,
                args.workers,
                args.first_test,
                args.task,
            )
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))

    stores = replay["tasks_total"] * (1 + len(DOSES) * len(ARMS))
    print(f"{replay['tasks_total']} tasks, {stores} stores. Wrote {args.output}.")
    for dose, summary in replay["summary"].items():
        gated, ungated = summary["gated"], summary["ungated"]
        print(
            f"Dose {dose}: a wrong note delivered on {gated['tasks_with_note_delivered']} tasks "
            f"with the gate, {ungated['tasks_with_note_delivered']} without it."
        )
