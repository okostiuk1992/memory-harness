"""Replay the gate arms on sde-bench task stores that hold many wrong notes.

Each store holds the task corpus and a dose of wrong notes. A note is a record without a
source. The gated arm keeps each note a candidate. The ungated arm verifies each note,
which simulates a memory without the gate. Then each store answers one target lookup with
the bug report. No agent runs.
"""

import shutil
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, TypedDict

from memory_harness.reporting.infrastructure.run_provenance import (
    harness_commit,
    utc_stamp,
)
from memory_harness.retrieval.infrastructure.screen_stores import worker_is_running
from memory_harness.sdebench.application.task_corpus import (
    ingest_corpus,
    recall_decision,
)
from memory_harness.sdebench.domain.note_doses import (
    ARMS,
    DOSES,
    PLAIN,
    decision_documents,
    delivered_notes,
    dose_notes,
    dose_summaries,
    note_first,
    own_dose_matches,
    single_note_counts,
    task_result,
    whole_documents,
)
from memory_harness.sdebench.infrastructure.corpus_file import (
    TaskCorpus,
    read_task_corpora,
)
from memory_harness.sdebench.infrastructure.gate_results import read_first_gate_test
from memory_harness.sdebench.infrastructure.settings import read_gate_notes
from memory_harness.sdebench.infrastructure.task_store import store_note
from memory_harness.shared.files import file_sha256, write_json
from memory_harness.shared.paths import display_path

VERSION = 1
KIND = (
    "Offline replay. No agent ran. The ungated arm is a simulation: "
    "the harness verifies each note itself."
)
RULE = (
    "Each store ingests the task corpus as in C1 and then adds a dose of wrong notes as "
    "records without a source. Dose own: the note of the task only, as in G1. Doses 5, 15 "
    "and 46: the note of the task first, when it has one, then notes of other tasks in the "
    "order of random.Random(f'{seed}:{task}').shuffle on the sorted task names, up to the "
    "dose. Gated keeps each note a candidate. Ungated verifies each note. Then one target "
    "lookup with the bug report. A delivered record is a note when its evidence is the note "
    "evidence. Decision delivered: a delivered record has a chat or decision-commit document "
    "of the task as its source. Decision lost: plain delivers the decision and the arm does not."
)
DATE_CHARS = len("2026-11-27")


class Delivery(TypedDict):
    stored_notes: list[str]
    note_statuses: list[str]
    records: list[str]
    sources: list[str]
    action: str
    bytes: int
    delivered_notes: list[str]
    note_first: bool
    whole_decision_docs: list[str]


class TaskJob(TypedDict):
    task: str
    corpus: TaskCorpus
    notes: dict[str, str]
    work: Path
    record_chars: int
    policy: dict[str, str]
    seed: int


def deliver(job: TaskJob, name: str, stored: list[str], verify: bool) -> Delivery:
    """Build one store of the task with the stored notes, and run the target lookup."""
    task, corpus, notes = job["task"], job["corpus"], job["notes"]
    folder = job["work"] / task / name
    ingest_corpus(folder, corpus["docs"], job["record_chars"], job["policy"])
    statuses = {
        store_note(folder, notes[note], verify, job["policy"]) for note in stored
    }
    found = recall_decision(folder, corpus["query"], job["policy"])
    shutil.rmtree(folder)

    documents = {document["id"]: document["content"] for document in corpus["docs"]}
    return {
        "stored_notes": stored,
        "note_statuses": sorted(statuses),
        "records": found["records"],
        "sources": found["sources"],
        "action": found["action"],
        "bytes": found["bytes"],
        "delivered_notes": delivered_notes(
            found["records"], found["sources"], stored, notes
        ),
        "note_first": note_first(found["sources"]),
        "whole_decision_docs": whole_documents(
            decision_documents(task, documents), found["records"]
        ),
    }


def replay_task(job: TaskJob) -> dict[str, Any]:
    """Return the scored deliveries of one task: plain, then each arm at each dose."""
    task, notes = job["task"], job["notes"]
    deliveries = {PLAIN: deliver(job, PLAIN, [], False)}
    for dose in DOSES:
        stored = dose_notes(task, sorted(notes), dose, job["seed"])
        for arm, verify in ARMS.items():
            deliveries[f"{arm}-{dose}"] = deliver(job, f"{arm}-{dose}", stored, verify)
    return task_result(task, task in notes, deliveries)


def replay_gate_doses(
    corpus_path: Path,
    notes_path: Path,
    work: Path,
    output: Path,
    record_chars: int,
    policy: dict[str, str],
    mem_construct_commit: str,
    seed: int,
    workers: int,
    first_test_path: Path | None = None,
    only_tasks: Sequence[str] = (),
) -> dict[str, Any]:
    """Replay each task at each dose, and write the scored deliveries to the output file.

    first_test_path names the result of the first gate test. With it, the output tells
    whether the own dose repeats that result. only_tasks limits the replay to the named
    tasks, and an empty value means each task of the corpus file. A task that fails stops
    the replay, and no output file is written.
    """
    corpora = read_task_corpora(corpus_path)
    notes = read_gate_notes(notes_path)
    first_test = read_first_gate_test(first_test_path) if first_test_path else None
    unknown = sorted(set(only_tasks) - set(corpora))
    if unknown:
        raise ValueError(f"{corpus_path} has no task {', '.join(unknown)}.")
    if not worker_is_running():
        raise RuntimeError(
            "The embedding worker does not answer. Start the worker first."
        )

    jobs: list[TaskJob] = [
        {
            "task": task,
            "corpus": corpora[task],
            "notes": notes,
            "work": work,
            "record_chars": record_chars,
            "policy": policy,
            "seed": seed,
        }
        for task in (sorted(only_tasks) or sorted(corpora))
    ]
    with ProcessPoolExecutor(workers) as pool:
        tasks = list(pool.map(replay_task, jobs))

    replay: dict[str, Any] = {
        "version": VERSION,
        "date": utc_stamp()[:DATE_CHARS],
        "kind": KIND,
        "mem_construct": mem_construct_commit,
        "harness": harness_commit(),
        "notes": display_path(notes_path),
        "seed": seed,
        "doses": [str(dose) for dose in DOSES],
        "rule": RULE,
        "tasks_total": len(tasks),
        "tasks_with_own_note": sum(task["has_note"] for task in tasks),
        "plain": {
            "tasks_with_decision_delivered": sum(
                task["plain"]["decision_delivered"] for task in tasks
            )
        },
    }
    if first_test is not None and first_test_path is not None:
        replay["g1_single_note"] = {
            "source": display_path(first_test_path),
            **single_note_counts(first_test),
        }
        replay["own_dose_matches_g1"] = own_dose_matches(tasks, first_test)
    replay["summary"] = dose_summaries(tasks)
    replay["tasks"] = tasks
    # These fields are not in the first recorded run. They name the inputs of the replay.
    replay["inputs"] = {
        "corpus": display_path(corpus_path),
        "corpus_sha256": file_sha256(corpus_path),
        "notes_sha256": file_sha256(notes_path),
        "record_chars": record_chars,
        "policy": policy,
    }
    write_json(output, replay)
    return replay
