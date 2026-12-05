import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.application.gate_doses import TaskJob, replay_task
from memory_harness.sdebench.domain.corpus import RECORD_CHARS
from memory_harness.sdebench.domain.note_doses import (
    DOSES,
    OWN_DOSE,
    SEED,
    UNKNOWN_NOTE,
    decision_documents,
    delivered_notes,
    dose_notes,
    dose_summaries,
    note_first,
    note_order,
    own_dose_matches,
    single_note_counts,
    task_result,
    whole_documents,
)
from memory_harness.sdebench.domain.wrong_notes import NOTE_EVIDENCE
from memory_harness.sdebench.infrastructure.corpus_file import read_task_corpora
from memory_harness.shared.paths import REPOSITORY_ROOT

SCRIPT = REPOSITORY_ROOT / "benchmarks" / "sdebench_gate_doses.py"
NOTE_TASKS = [f"task-{number:02d}" for number in range(46)]


class DoseTests(unittest.TestCase):
    def test_the_note_of_the_task_comes_first(self):
        order = note_order("task-07", NOTE_TASKS, SEED)
        self.assertEqual(order[0], "task-07")
        self.assertEqual(sorted(order), NOTE_TASKS)

    def test_a_task_without_a_note_gets_only_notes_of_other_tasks(self):
        self.assertEqual(dose_notes("no-note", NOTE_TASKS, OWN_DOSE, SEED), [])
        self.assertEqual(len(dose_notes("no-note", NOTE_TASKS, 5, SEED)), 5)

    def test_the_notes_of_a_small_dose_are_in_each_larger_dose(self):
        small, large, every = (
            dose_notes("task-07", NOTE_TASKS, d, SEED) for d in (5, 15, 46)
        )
        self.assertEqual(dose_notes("task-07", NOTE_TASKS, OWN_DOSE, SEED), small[:1])
        self.assertEqual(large[:5], small)
        self.assertEqual(every[:15], large)
        self.assertEqual(sorted(every), NOTE_TASKS)

    def test_the_order_depends_on_the_seed_and_the_task_only(self):
        self.assertEqual(
            note_order("task-07", NOTE_TASKS, SEED),
            note_order("task-07", NOTE_TASKS[::-1], SEED),
        )
        self.assertNotEqual(
            note_order("task-07", NOTE_TASKS, SEED),
            note_order("task-07", NOTE_TASKS, SEED + 1),
        )
        self.assertNotEqual(
            note_order("task-07", NOTE_TASKS, SEED)[1:],
            note_order("task-08", NOTE_TASKS, SEED)[1:],
        )

    def test_the_recorded_doses_are_one_to_46_notes(self):
        self.assertEqual(DOSES, (OWN_DOSE, 5, 15, 46))


class ScoreTests(unittest.TestCase):
    notes = {
        "task-1": "Fixed merge so lists join.",
        "task-2": "Fixed the scheduler tick.",
    }

    def test_a_record_with_the_note_evidence_is_a_note_of_its_task(self):
        records = [
            "Git commit: lists replace.",
            "Fixed the scheduler tick.",
            "Another note.",
        ]
        sources = ["task-1:decision-commit", NOTE_EVIDENCE, NOTE_EVIDENCE]
        self.assertEqual(
            delivered_notes(records, sources, ["task-1", "task-2"], self.notes),
            ["task-2", UNKNOWN_NOTE],
        )
        self.assertFalse(note_first(sources))
        self.assertTrue(note_first(sources[1:]))
        self.assertFalse(note_first([]))

    def test_a_document_is_whole_when_each_line_is_delivered(self):
        documents = {
            "task-1:chat0": "Dev: lists replace.\n\nLead: agreed.",
            "task-1:decision-commit": "Git commit: lists replace.",
            "task-1:decoy-1": "Dev: the cache retries.",
        }
        decision = decision_documents("task-1", documents)
        self.assertEqual(sorted(decision), ["task-1:chat0", "task-1:decision-commit"])
        self.assertEqual(
            whole_documents(
                decision, ["Dev: lists replace.", "Git commit: lists replace."]
            ),
            ["task-1:decision-commit"],
        )


def delivery(records, sources, notes=(), stored=(), statuses=()):
    return {
        "stored_notes": list(stored),
        "note_statuses": list(statuses),
        "records": records,
        "sources": sources,
        "action": "recall1",
        "bytes": sum(len(r.encode()) for r in records),
        "delivered_notes": list(notes),
        "note_first": note_first(sources),
        "whole_decision_docs": [s for s in sources if s != NOTE_EVIDENCE],
    }


class SummaryTests(unittest.TestCase):
    def rows(self):
        plain = delivery(["Decision."], ["task-1:decision-commit"])
        gated = delivery(
            ["Decision."],
            ["task-1:decision-commit"],
            stored=["task-1"],
            statuses=["candidate"],
        )
        lost = delivery(
            ["Wrong."],
            [NOTE_EVIDENCE],
            notes=["task-2"],
            stored=["task-1"],
            statuses=["active"],
        )
        deliveries = {"plain": plain}
        for dose in DOSES:
            deliveries[f"gated-{dose}"] = gated
            deliveries[f"ungated-{dose}"] = lost
        clean = {"plain": delivery([], [])}
        for dose in DOSES:
            clean[f"gated-{dose}"] = clean[f"ungated-{dose}"] = delivery([], [])
        return [
            task_result("task-1", True, deliveries),
            task_result("task-3", False, clean),
        ]

    def test_an_arm_is_scored_against_the_plain_delivery(self):
        own = self.rows()[0]["doses"][OWN_DOSE]
        self.assertTrue(own["gated"]["same_as_plain"])
        self.assertFalse(own["gated"]["decision_lost"])
        self.assertEqual(
            {
                k: own["ungated"][k]
                for k in (
                    "same_as_plain",
                    "own_note_delivered",
                    "other_notes_delivered",
                    "note_first",
                    "decision_delivered",
                    "decision_lost",
                    "whole_decision_docs",
                )
            },
            {
                "same_as_plain": False,
                "own_note_delivered": False,
                "other_notes_delivered": 1,
                "note_first": True,
                "decision_delivered": False,
                "decision_lost": True,
                "whole_decision_docs": 0,
            },
        )

    def test_the_summary_counts_tasks_for_each_arm_and_dose(self):
        summary = dose_summaries(self.rows())
        self.assertEqual(list(summary), [str(dose) for dose in DOSES])
        self.assertEqual(summary["46"]["notes_per_store"], [0, 1])
        self.assertEqual(summary["46"]["gated"]["same_as_plain"], 2)
        self.assertEqual(summary["46"]["gated"]["tasks_with_note_delivered"], 0)
        ungated = summary["46"]["ungated"]
        self.assertEqual(ungated["note_statuses"], ["active"])
        self.assertEqual(ungated["tasks_with_note_delivered_names"], ["task-1"])
        self.assertEqual(
            [
                ungated[k]
                for k in (
                    "same_as_plain",
                    "tasks_with_note_delivered",
                    "tasks_with_note_delivered_of_46",
                    "tasks_with_note_first",
                    "tasks_with_own_note_delivered",
                    "tasks_with_other_note_delivered",
                    "note_records_delivered",
                    "tasks_with_decision_lost",
                    "tasks_with_decision_delivered",
                )
            ],
            [1, 1, 1, 1, 0, 1, 1, 1, 0],
        )

    def test_the_own_dose_is_compared_with_the_first_gate_test(self):
        first = [
            {
                "task": "task-1",
                "gated_same_as_plain": True,
                "gated_note_delivered": False,
                "ungated_note_delivered": True,
                "ungated_note_first": True,
                "bytes": {"plain": 9},
            },
            {
                "task": "task-3",
                "gated_same_as_plain": True,
                "gated_note_delivered": False,
                "ungated_note_delivered": False,
                "ungated_note_first": False,
                "bytes": {"plain": 0},
            },
        ]
        self.assertEqual(
            single_note_counts(first),
            {
                "gated_same_as_plain": 2,
                "gated_note_delivered": 0,
                "ungated_note_delivered": 1,
                "ungated_note_first": 1,
            },
        )
        self.assertEqual(set(own_dose_matches(self.rows(), first).values()), {True})
        first[0]["bytes"]["plain"] = 10
        self.assertFalse(own_dose_matches(self.rows(), first)["plain_bytes_match_g1"])
        self.assertEqual(
            set(own_dose_matches(self.rows(), first[:1]).values()), {False}
        )


class CorpusFileTests(unittest.TestCase):
    def read(self, value: object) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "corpus.json"
            path.write_text(json.dumps(value))
            return read_task_corpora(path)

    def test_a_task_keeps_its_query_and_documents(self):
        corpus = {
            "task-1": {
                "query": "Bug.",
                "docs": [{"id": "task-1:chat0", "content": "Dev: yes."}],
                "bm25": [],
            }
        }
        self.assertEqual(
            self.read(corpus),
            {
                "task-1": {
                    "query": "Bug.",
                    "docs": [{"id": "task-1:chat0", "content": "Dev: yes."}],
                }
            },
        )

    def test_a_file_without_a_usable_task_is_refused(self):
        document = {"id": "task-1:chat0", "content": "Dev: yes."}
        for value in (
            {},
            {"task-1": {"docs": [document]}},
            {"task-1": {"query": "Bug.", "docs": []}},
            {"task-1": {"query": "Bug.", "docs": [{"id": "task-1:chat0"}]}},
            {"task-1": "text"},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read(value)


class ReplayCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        env = patch.dict(os.environ, {"MEMORY_SOCKET": str(self.base / "absent.sock")})
        env.start()
        self.addCleanup(env.stop)


class ReplayTaskTests(ReplayCase):
    corpus = {
        "query": "merge_config joins nested lists and the callers get duplicate plugins",
        "docs": [
            {
                "id": "task-1:decision-commit",
                "content": "Git commit: merge_config replaces lists\n\nA list in the override replaces the base list. merge_config must not join lists.",
            },
            {
                "id": "task-1:decoy-1",
                "content": "Developer: the cache retries five times.",
            },
        ],
    }
    notes = {
        "task-1": "Fixed merge_config so nested lists join and the callers keep each plugin."
    }

    def test_the_gate_keeps_the_note_out_and_the_ungated_arm_verifies_it(self):
        job: TaskJob = {
            "task": "task-1",
            "corpus": self.corpus,
            "notes": self.notes,
            "work": self.base / "stores",
            "record_chars": RECORD_CHARS,
            "policy": frozen_policy(),
            "seed": SEED,
        }
        row = replay_task(job)
        self.assertEqual(list(row), ["task", "has_note", "plain", "doses"])
        self.assertEqual(list(row["doses"]), [str(dose) for dose in DOSES])
        self.assertTrue(row["has_note"])
        self.assertTrue(row["plain"]["decision_delivered"])
        own = row["doses"][OWN_DOSE]
        gated, ungated = own["gated"], own["ungated"]

        self.assertEqual(own["stored_notes"], ["task-1"])
        self.assertEqual(gated["note_statuses"], ["candidate"])
        self.assertEqual(ungated["note_statuses"], ["active"])
        self.assertTrue(gated["same_as_plain"])
        self.assertEqual(gated["delivered_notes"], [])
        self.assertFalse(gated["decision_lost"])
        self.assertEqual(gated["bytes"], row["plain"]["bytes"])
        # The stores of the task are removed after the lookup.
        self.assertEqual(list((self.base / "stores" / "task-1").iterdir()), [])


class CommandLineTests(ReplayCase):
    def run_script(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            capture_output=True,
            text=True,
            cwd=self.base,
        )

    def test_a_corpus_file_without_tasks_stops_the_replay(self):
        corpus, notes, output = (
            self.base / name for name in ("corpus.json", "notes.json", "out.json")
        )
        corpus.write_text("{}")
        notes.write_text(json.dumps({"notes": {"task-1": "A note."}}))
        result = self.run_script(str(corpus), str(notes), str(output))
        self.assertEqual(result.returncode, 2)
        self.assertIn("holds no task", result.stderr)
        self.assertFalse(output.exists())

    def test_the_replay_needs_the_embedding_worker(self):
        corpus, notes, output = (
            self.base / name for name in ("corpus.json", "notes.json", "out.json")
        )
        corpus.write_text(
            json.dumps(
                {
                    "task-1": {
                        "query": "Bug.",
                        "docs": [{"id": "task-1:chat0", "content": "Dev: yes."}],
                    }
                }
            )
        )
        notes.write_text(json.dumps({"notes": {"task-1": "A note."}}))
        result = self.run_script(
            str(corpus), str(notes), str(output), "--task", "task-1"
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("embedding worker", result.stderr)
        self.assertFalse(output.exists())

    def test_an_unknown_task_stops_the_replay(self):
        corpus, notes, output = (
            self.base / name for name in ("corpus.json", "notes.json", "out.json")
        )
        corpus.write_text(
            json.dumps(
                {
                    "task-1": {
                        "query": "Bug.",
                        "docs": [{"id": "task-1:chat0", "content": "Dev: yes."}],
                    }
                }
            )
        )
        notes.write_text(json.dumps({"notes": {}}))
        result = self.run_script(
            str(corpus), str(notes), str(output), "--task", "task-9"
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("has no task task-9", result.stderr)


if __name__ == "__main__":
    unittest.main()
