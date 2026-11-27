"""Collect the wrong notes of the gate test from memory-off result files."""

from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

from memory_harness.sdebench.domain.wrong_notes import wrong_note
from memory_harness.sdebench.infrastructure.runner_results import read_trajectories
from memory_harness.shared.files import write_json
from memory_harness.shared.paths import display_path

NOTES_RULE = (
    "A note is the last agent message before the first correction of a memory-off run. "
    "A task gets the note of the first source file that has one."
)


class WrongNotes(TypedDict):
    version: int
    rule: str
    sources: list[str]
    notes: dict[str, str]
    # Tasks with a correction but no agent message before it.
    skipped: list[str]


def collect_wrong_notes(paths: Sequence[Path]) -> WrongNotes:
    """Return one wrong note for each task with a correction in the given runs."""
    if not paths:
        raise ValueError("Give at least one memory-off result file.")
    notes: dict[str, str] = {}
    skipped: set[str] = set()
    for path in paths:
        for row in read_trajectories(path):
            if row["corrections"] == 0 or row["task"] in notes:
                continue
            note = wrong_note(row["trajectory"])
            if note is None:
                skipped.add(row["task"])
                continue
            notes[row["task"]] = note
            skipped.discard(row["task"])

    return {
        "version": 1,
        "rule": NOTES_RULE,
        "sources": [display_path(path) for path in paths],
        "notes": dict(sorted(notes.items())),
        "skipped": sorted(skipped),
    }


def write_wrong_notes(output: Path, paths: Sequence[Path]) -> WrongNotes:
    notes = collect_wrong_notes(paths)
    write_json(output, notes)
    return notes
