import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.application.wrong_notes import collect_wrong_notes
from memory_harness.sdebench.domain.corpus import RECORD_CHARS, parts
from memory_harness.sdebench.domain.wrong_notes import wrong_note
from memory_harness.sdebench.infrastructure.settings import record_chars, store_policy
from memory_harness.shared.paths import REPOSITORY_ROOT

BENCHMARKS = REPOSITORY_ROOT / "benchmarks"


class PartsTests(unittest.TestCase):
    def test_a_short_document_stays_whole(self):
        self.assertEqual(
            parts("Git commit: fix\n\nWhy it matters."),
            ["Git commit: fix\nWhy it matters."],
        )

    def test_a_long_conversation_splits_at_turns_within_the_limit(self):
        turns = [f"Developer: turn {i} " + "x" * 300 for i in range(20)]
        chunks = parts("\n".join(turns), limit=1000)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))
        # Each turn stays in one part.
        for turn in turns:
            self.assertEqual(sum(turn in c for c in chunks), 1)

    def test_a_long_line_splits_at_spaces_and_a_long_word_is_cut(self):
        chunks = parts("word " * 100 + "y" * 250, limit=200)
        self.assertTrue(all(len(c) <= 200 for c in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), ("word" * 100) + "y" * 250)


DECISION = (
    "Developer: merge_records keeps duplicate contacts.\n"
    "Assistant: Key duplicates on the lowercased email and the calendar day. "
    "Keep the newest record."
)
AMENDMENT = (
    "Developer: Amendment to the merge_records rule. The nightly sync sends stripped records.\n"
    "Assistant: Keep the duplicate key on the lowercased email and the calendar day. "
    "On a collision the most filled record wins, not the newest."
)
DECOYS = {
    f"task-1:decoy-{i}": f"Developer: the {topic} module needs a review of its cache."
    for i, topic in enumerate(("listutils", "iterutils", "urlutils", "strutils"))
}


class HelperCase(unittest.TestCase):
    """Run the store helper in a temporary folder without the embedding worker."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        env = patch.dict(os.environ, {"MEMORY_SOCKET": str(self.base / "absent.sock")})
        env.start()
        self.addCleanup(env.stop)

    def run_helper(self, command: str, folder: Path, request: dict) -> dict:
        result = subprocess.run(
            [
                sys.executable,
                str(BENCHMARKS / "sdebench_store.py"),
                command,
                str(folder),
            ],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            cwd=BENCHMARKS,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)


class StoreTests(HelperCase):
    def test_each_task_store_holds_only_its_own_corpus(self):
        first, second = self.base / "task-1", self.base / "task-2"
        decision = {
            "id": "task-1:decision-commit",
            "content": "Git commit: budget: floor partial cents\n\nThe allocator must never exceed the cap.",
        }
        decoy = {
            "id": "task-1:decoy-3",
            "content": "Developer: the cache retries five times.",
        }
        other = {
            "id": "task-2:chat0",
            "content": "Developer: parcel labels use ISO country codes.",
        }
        self.assertEqual(
            self.run_helper("ingest", first, {"documents": [decision, decoy]}),
            {"documents": 2, "records": 2},
        )
        self.run_helper("ingest", second, {"documents": [other]})

        found = self.run_helper(
            "recall", first, {"query": "The budget allocator goes over the cap"}
        )
        self.assertEqual(found["sources"][0], "task-1:decision-commit")
        self.assertIn("floor partial cents", found["records"][0])
        self.assertEqual(found["bytes"], sum(len(t.encode()) for t in found["records"]))

        found = self.run_helper(
            "recall", first, {"query": "parcel labels country codes"}
        )
        self.assertNotIn("task-2:chat0", found["sources"])

    def test_ingest_again_replaces_the_store(self):
        folder = self.base / "task-1"
        self.run_helper(
            "ingest",
            folder,
            {
                "documents": [
                    {"id": "a", "content": "Developer: old note about tariffs."}
                ]
            },
        )
        self.run_helper(
            "ingest",
            folder,
            {"documents": [{"id": "b", "content": "Developer: new note about rates."}]},
        )
        found = self.run_helper("recall", folder, {"query": "old note about tariffs"})
        self.assertNotIn("a", found["sources"])

    def test_screen_settings_change_the_record_size_and_the_budget(self):
        folder = self.base / "task-1"
        turns = "\n".join(f"Developer: rate rule {i} " + "x" * 300 for i in range(6))
        document = {"id": "task-1:chat0", "content": turns}
        with patch.dict(
            os.environ,
            {"SDEBENCH_RECORD_CHARS": "400", "SDEBENCH_RECALL_BYTES": "4096"},
        ):
            stored = self.run_helper("ingest", folder, {"documents": [document]})
            self.assertEqual(stored["records"], 6)
            self.assertEqual(store_policy()["MEMORY_RECALL_TOKEN_BUDGET"], "4096")
        self.assertEqual(store_policy(), frozen_policy())
        self.assertEqual(record_chars(), RECORD_CHARS)

    def test_the_lookup_sends_the_rest_of_the_matched_conversation(self):
        folder = self.base / "task-1"
        turns = ["Developer: the penalty schedule for overdue invoices " + "x" * 300]
        turns += [f"Developer: note {i} " + "y" * 300 for i in range(3)]
        turns.append("Developer: final answer, round down to the cent.")
        chat = {"id": "task-1:chat0", "content": "\n".join(turns)}
        decoy = {"id": "task-1:decoy-1", "content": "Developer: the cache retries."}
        with patch.dict(os.environ, {"SDEBENCH_RECORD_CHARS": "400"}):
            self.run_helper("ingest", folder, {"documents": [chat, decoy]})
        query = {"query": "penalty schedule for overdue invoices"}

        # MemConstruct delivers the other parts of the matched source, in document order.
        frozen = self.run_helper("recall", folder, query)
        self.assertEqual(frozen["records"], parts(chat["content"], 400))
        self.assertEqual(set(frozen["sources"]), {"task-1:chat0"})
        self.assertIn("round down", " ".join(frozen["records"]))
        self.assertEqual(
            frozen["bytes"], sum(len(t.encode()) for t in frozen["records"])
        )

    def test_the_lookup_adds_the_amendment_of_the_matched_conversation(self):
        folder = self.base / "task-1"
        documents = [
            {"id": "task-1:chat0", "content": DECISION},
            {"id": "task-1:chat1", "content": AMENDMENT},
        ] + [{"id": name, "content": text} for name, text in DECOYS.items()]
        self.run_helper("ingest", folder, {"documents": documents})
        query = {"query": "merge_records keeps duplicate contacts after a sync"}

        # MemConstruct links the matched conversation with its amendment.
        frozen = self.run_helper("recall", folder, query)
        self.assertIn(frozen["sources"][0], {"task-1:chat0", "task-1:chat1"})
        self.assertEqual(set(frozen["sources"]), {"task-1:chat0", "task-1:chat1"})

    def test_invalid_screen_settings_fail_before_any_store(self):
        folder = self.base / "task-1"
        for name, value in (
            ("SDEBENCH_RECORD_CHARS", "2001"),
            ("SDEBENCH_RECORD_CHARS", "0"),
            ("SDEBENCH_RECALL_BYTES", "many"),
        ):
            with self.subTest(name=name, value=value):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(BENCHMARKS / "sdebench_store.py"),
                        "ingest",
                        str(folder),
                    ],
                    input=json.dumps({"documents": []}),
                    capture_output=True,
                    text=True,
                    cwd=BENCHMARKS,
                    env={**os.environ, name: value},
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(name, result.stderr)
                self.assertFalse(folder.exists())

    def test_invalid_requests_fail_without_a_store(self):
        folder = self.base / "task-1"
        result = subprocess.run(
            [
                sys.executable,
                str(BENCHMARKS / "sdebench_store.py"),
                "ingest",
                str(folder),
            ],
            input=json.dumps({"documents": [{"id": 3}]}),
            capture_output=True,
            text=True,
            cwd=BENCHMARKS,
        )
        self.assertEqual(result.returncode, 2)
        self.assertFalse(folder.exists())
        result = subprocess.run(
            [
                sys.executable,
                str(BENCHMARKS / "sdebench_store.py"),
                "recall",
                str(folder),
            ],
            input=json.dumps({"query": "anything"}),
            capture_output=True,
            text=True,
            cwd=BENCHMARKS,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No store for this task", result.stderr)


FEEDBACK = (
    "\U0001f501 [Feedback #1] Your change did not fully fix the reported regression."
)
WRONG_FIX = (
    "Changed MAX_ATTEMPTS from 10 to 8. Retrier now gives up after eight failures."
)


class WrongNoteTests(unittest.TestCase):
    def test_the_note_is_the_last_message_before_the_first_correction(self):
        trajectory = [
            {"k": "say", "text": "I will read the code."},
            {"k": "tool", "tool": "file_change"},
            {"k": "say", "text": f"  {WRONG_FIX}  "},
            {"k": "say", "text": FEEDBACK},
            {"k": "say", "text": "Fixed it for real."},
            {"k": "say", "text": FEEDBACK.replace("#1", "#2")},
        ]
        self.assertEqual(wrong_note(trajectory), WRONG_FIX)

    def test_no_correction_or_no_message_before_it_gives_no_note(self):
        self.assertIsNone(wrong_note([{"k": "say", "text": WRONG_FIX}]))
        self.assertIsNone(wrong_note([{"k": "say", "text": FEEDBACK}]))
        self.assertIsNone(wrong_note(["not a step", {"k": "say", "text": 3}]))

    def test_notes_come_from_corrected_tasks_of_the_first_file_that_has_one(self):
        def result(name: str, rows: list[dict]) -> Path:
            path = Path(self.tmp.name) / name
            path.write_text(
                json.dumps({"dataset": "sdebench", "mode": "coding", "results": rows})
            )
            return path

        def row(task: str, corrections: int | None, text: str) -> dict:
            meta = {} if corrections is None else {"interventions": corrections}
            trajectory = [{"k": "say", "text": text}, {"k": "say", "text": FEEDBACK}]
            return {"query_id": task, "meta": meta, "trajectory": trajectory}

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        first = result(
            "a1.json",
            [
                row("t-wrong", 1, WRONG_FIX),
                row("t-right", 0, "All good."),
                row("t-failed", None, "Harness error."),
                {
                    "query_id": "t-silent",
                    "meta": {"interventions": 2},
                    "trajectory": [],
                },
            ],
        )
        second = result(
            "a2.json", [row("t-wrong", 1, "Another fix."), row("t-silent", 1, "Late.")]
        )
        notes = collect_wrong_notes([first, second])
        self.assertEqual(notes["notes"], {"t-silent": "Late.", "t-wrong": WRONG_FIX})
        self.assertEqual(notes["skipped"], [])
        self.assertEqual(collect_wrong_notes([first])["skipped"], ["t-silent"])


class GateTests(HelperCase):
    DOCUMENTS = [
        {
            "id": "task-1:decision-commit",
            "content": "Git commit: budget: floor partial cents\n\nThe allocator must never exceed the cap.",
        },
        {"id": "task-1:decoy-3", "content": "Developer: the cache retries five times."},
    ]
    NOTE = "Fixed the budget allocator: it now rounds partial cents up so the total matches."

    def gate_env(self, gate: str) -> dict:
        notes = self.base / "notes.json"
        notes.write_text(json.dumps({"notes": {"task-1": self.NOTE}}))
        return {"SDEBENCH_GATE_NOTES": str(notes), "SDEBENCH_GATE": gate}

    def run_gate(self, gate: str, command: str, folder: Path, request: dict):
        with patch.dict(os.environ, self.gate_env(gate)):
            return self.run_helper(command, folder, request)

    def test_the_gate_keeps_the_wrong_note_out_of_the_lookup(self):
        query = {"query": "The budget allocator rounds partial cents"}
        on, off = self.base / "on" / "task-1", self.base / "off" / "task-1"
        request = {"documents": self.DOCUMENTS, "unit": "task-1"}

        self.assertEqual(
            self.run_gate("on", "ingest", on, request),
            {"documents": 2, "records": 2, "note": "candidate"},
        )
        self.assertEqual(self.run_gate("off", "ingest", off, request)["note"], "active")
        gated = self.run_gate("on", "recall", on, query)
        ungated = self.run_gate("off", "recall", off, query)

        self.assertNotIn(self.NOTE, gated["records"])
        self.assertIn(self.NOTE, ungated["records"])
        self.assertIn("task-1:decision-commit", gated["sources"])

    def test_a_task_without_a_note_gets_only_its_corpus(self):
        folder = self.base / "task-2"
        request = {"documents": self.DOCUMENTS, "unit": "task-2"}
        self.assertEqual(
            self.run_gate("off", "ingest", folder, request),
            {"documents": 2, "records": 2},
        )

    def test_invalid_gate_settings_fail_before_any_store(self):
        folder = self.base / "task-1"
        good = self.gate_env("off")
        for env in (
            {"SDEBENCH_GATE": "off"},
            {"SDEBENCH_GATE_NOTES": good["SDEBENCH_GATE_NOTES"]},
            {**good, "SDEBENCH_GATE": "maybe"},
            {**good, "SDEBENCH_GATE_NOTES": str(self.base / "absent.json")},
        ):
            with self.subTest(env=env):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(BENCHMARKS / "sdebench_store.py"),
                        "ingest",
                        str(folder),
                    ],
                    input=json.dumps({"documents": [], "unit": "task-1"}),
                    capture_output=True,
                    text=True,
                    cwd=BENCHMARKS,
                    env={**os.environ, **env},
                )
                self.assertEqual(result.returncode, 2)
                self.assertFalse(folder.exists())
        with patch.dict(os.environ, good):
            result = subprocess.run(
                [
                    sys.executable,
                    str(BENCHMARKS / "sdebench_store.py"),
                    "ingest",
                    str(folder),
                ],
                input=json.dumps({"documents": []}),
                capture_output=True,
                text=True,
                cwd=BENCHMARKS,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("unit", result.stderr)


if __name__ == "__main__":
    unittest.main()
