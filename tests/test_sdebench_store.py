import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
sys.path.insert(0, str(BENCHMARKS))
import sdebench_store as sde  # noqa: E402


class PartsTests(unittest.TestCase):
    def test_a_short_document_stays_whole(self):
        self.assertEqual(
            sde.parts("Git commit: fix\n\nWhy it matters."),
            ["Git commit: fix\nWhy it matters."],
        )

    def test_a_long_conversation_splits_at_turns_within_the_limit(self):
        turns = [f"Developer: turn {i} " + "x" * 300 for i in range(20)]
        chunks = sde.parts("\n".join(turns), limit=1000)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))
        # Each turn stays in one part.
        for turn in turns:
            self.assertEqual(sum(turn in c for c in chunks), 1)

    def test_a_long_line_splits_at_spaces_and_a_long_word_is_cut(self):
        chunks = sde.parts("word " * 100 + "y" * 250, limit=200)
        self.assertTrue(all(len(c) <= 200 for c in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), ("word" * 100) + "y" * 250)


class StoreTests(unittest.TestCase):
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
            self.assertEqual(sde.store_policy()["MEMORY_RECALL_TOKEN_BUDGET"], "4096")
        with patch.dict(os.environ, {"SDEBENCH_INITIAL": "three"}):
            self.assertEqual(sde.store_policy()["MEMORY_ADAPTIVE_INITIAL"], "three")
        self.assertEqual(sde.store_policy(), sde.frozen_policy())
        self.assertEqual(sde.record_chars(), sde.RECORD_CHARS)

    def test_invalid_screen_settings_fail_before_any_store(self):
        folder = self.base / "task-1"
        for name, value in (
            ("SDEBENCH_RECORD_CHARS", "2001"),
            ("SDEBENCH_RECORD_CHARS", "0"),
            ("SDEBENCH_RECALL_BYTES", "many"),
            ("SDEBENCH_INITIAL", "fixed"),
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


if __name__ == "__main__":
    unittest.main()
