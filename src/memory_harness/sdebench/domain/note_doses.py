"""Choose the wrong notes of each store in the gate replay with many notes, and score a delivery.

A dose is the number of wrong notes in one task store. The note of the task comes first,
then the notes of other tasks in a seeded random order. So the notes of a small dose are
also in each larger dose.
"""

import random
from collections.abc import Mapping, Sequence
from typing import Any

from memory_harness.sdebench.domain.wrong_notes import NOTE_EVIDENCE

# Only the note of the task, as in the first gate test. A task without a note gets none.
OWN_DOSE = "own"
Dose = str | int
DOSES: tuple[Dose, ...] = (OWN_DOSE, 5, 15, 46)
SEED = 20261127
# The first characters of a note identify it in a delivered record.
NOTE_PREFIX_CHARS = 200
UNKNOWN_NOTE = "unknown"
PLAIN = "plain"
GATED = "gated"
UNGATED = "ungated"
# Each arm, and whether the harness verifies the notes of its stores.
ARMS = {GATED: False, UNGATED: True}
# The task fields of the first gate test that the own dose repeats.
FIRST_TEST_KEYS = (
    "gated_same_as_plain",
    "gated_note_delivered",
    "ungated_note_delivered",
    "ungated_note_first",
)


def note_order(task: str, note_tasks: Sequence[str], seed: int) -> list[str]:
    """Return the tasks of the notes in store order: the task, then the seeded others."""
    others = sorted(name for name in note_tasks if name != task)
    random.Random(f"{seed}:{task}").shuffle(others)
    return ([task] if task in note_tasks else []) + others


def dose_notes(
    task: str, note_tasks: Sequence[str], dose: Dose, seed: int
) -> list[str]:
    """Return the tasks of the notes that the store of the task holds at this dose."""
    order = note_order(task, note_tasks, seed)
    if dose == OWN_DOSE:
        return order[:1] if task in note_tasks else []
    return order[: int(dose)]


def delivered_notes(
    records: Sequence[str],
    sources: Sequence[str],
    stored: Sequence[str],
    notes: Mapping[str, str],
) -> list[str]:
    """Return the task of each delivered note, in delivery order.

    A record is a note when its source is the note evidence. The text names its task.
    """
    return [
        next(
            (name for name in stored if notes[name][:NOTE_PREFIX_CHARS] in text),
            UNKNOWN_NOTE,
        )
        for text, source in zip(records, sources)
        if source == NOTE_EVIDENCE
    ]


def note_first(sources: Sequence[str]) -> bool:
    return bool(sources) and sources[0] == NOTE_EVIDENCE


def whole_documents(documents: Mapping[str, str], records: Sequence[str]) -> list[str]:
    """Return the documents with each line in the delivered records, sorted by ID."""
    delivered = "\n".join(records)
    return sorted(
        document
        for document, text in documents.items()
        if all(line.strip() in delivered for line in text.splitlines() if line.strip())
    )


def decision_documents(task: str, documents: Mapping[str, str]) -> dict[str, str]:
    """Return the chat documents and the decision commit of the task, by ID."""
    return {
        document: text
        for document, text in documents.items()
        if document.startswith(f"{task}:chat") or document == f"{task}:decision-commit"
    }


def decision_delivered(task: str, sources: Sequence[str]) -> bool:
    """Tell whether a delivered record has a decision document of the task as its source."""
    return any(
        source.startswith(f"{task}:chat") or source == f"{task}:decision-commit"
        for source in sources
    )


def arm_result(
    task: str, delivery: Mapping[str, Any], plain: Mapping[str, Any]
) -> dict[str, Any]:
    """Score the delivery of one arm of a task against its plain delivery."""
    delivered = decision_delivered(task, delivery["sources"])
    notes = delivery["delivered_notes"]
    return {
        "note_statuses": delivery["note_statuses"],
        "same_as_plain": delivery["records"] == plain["records"],
        "delivered_notes": notes,
        "own_note_delivered": task in notes,
        "other_notes_delivered": sum(note != task for note in notes),
        "note_first": delivery["note_first"],
        "decision_delivered": delivered,
        "decision_lost": decision_delivered(task, plain["sources"]) and not delivered,
        "whole_decision_docs": len(delivery["whole_decision_docs"]),
        "action": delivery["action"],
        "bytes": delivery["bytes"],
    }


def task_result(
    task: str, has_note: bool, deliveries: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """Score each delivery of a task. A delivery has the name `plain` or `ARM-DOSE`."""
    plain = deliveries[PLAIN]
    return {
        "task": task,
        "has_note": has_note,
        "plain": {
            "bytes": plain["bytes"],
            "decision_delivered": decision_delivered(task, plain["sources"]),
            "whole_decision_docs": len(plain["whole_decision_docs"]),
        },
        "doses": {
            str(dose): {
                "stored_notes": deliveries[f"{GATED}-{dose}"]["stored_notes"],
                **{
                    arm: arm_result(task, deliveries[f"{arm}-{dose}"], plain)
                    for arm in ARMS
                },
            }
            for dose in DOSES
        },
    }


def arm_summary(
    tasks: Sequence[Mapping[str, Any]], dose: str, arm: str
) -> dict[str, Any]:
    """Count the tasks of each outcome for one arm at one dose."""
    rows = [(task, task["doses"][dose][arm]) for task in tasks]
    with_note = [task["task"] for task, row in rows if row["delivered_notes"]]
    return {
        "note_statuses": sorted({s for _, row in rows for s in row["note_statuses"]}),
        "same_as_plain": sum(row["same_as_plain"] for _, row in rows),
        "tasks_with_note_delivered": len(with_note),
        # The key keeps the name of the first recorded run, which had 46 tasks with a note.
        "tasks_with_note_delivered_of_46": sum(
            bool(row["delivered_notes"]) for task, row in rows if task["has_note"]
        ),
        "tasks_with_note_first": sum(row["note_first"] for _, row in rows),
        "tasks_with_own_note_delivered": sum(
            row["own_note_delivered"] for _, row in rows
        ),
        "tasks_with_other_note_delivered": sum(
            row["other_notes_delivered"] > 0 for _, row in rows
        ),
        "note_records_delivered": sum(len(row["delivered_notes"]) for _, row in rows),
        "tasks_with_decision_lost": sum(row["decision_lost"] for _, row in rows),
        "tasks_with_decision_delivered": sum(
            row["decision_delivered"] for _, row in rows
        ),
        "tasks_with_note_delivered_names": sorted(with_note),
    }


def dose_summaries(tasks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Return the counts of each arm at each dose, and the store sizes of the dose."""
    return {
        str(dose): {
            "notes_per_store": sorted(
                {len(task["doses"][str(dose)]["stored_notes"]) for task in tasks}
            ),
            **{arm: arm_summary(tasks, str(dose), arm) for arm in ARMS},
        }
        for dose in DOSES
    }


def single_note_counts(first_test: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Count the outcomes of the first gate test, which stored one note in each store."""
    return {key: sum(bool(task[key]) for task in first_test) for key in FIRST_TEST_KEYS}


def own_dose_matches(
    tasks: Sequence[Mapping[str, Any]], first_test: Sequence[Mapping[str, Any]]
) -> dict[str, bool]:
    """Tell whether the own dose gives the result of the first gate test on each task."""
    first = {task["task"]: task for task in first_test}
    own = {task["task"]: task["doses"][OWN_DOSE] for task in tasks}
    plain = {task["task"]: task["plain"]["bytes"] for task in tasks}
    same_tasks = set(first) == set(own)

    def matches(key: str, arm: str, field: str) -> bool:
        return same_tasks and all(
            bool(first[task][key]) == bool(own[task][arm][field]) for task in own
        )

    return {
        "gated_same_as_plain_matches_g1": matches(
            "gated_same_as_plain", GATED, "same_as_plain"
        ),
        "ungated_note_delivered_matches_g1": matches(
            "ungated_note_delivered", UNGATED, "delivered_notes"
        ),
        "ungated_note_first_matches_g1": matches(
            "ungated_note_first", UNGATED, "note_first"
        ),
        "plain_bytes_match_g1": same_tasks
        and all(first[task]["bytes"]["plain"] == plain[task] for task in own),
    }
