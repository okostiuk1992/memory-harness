import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory_harness.live.infrastructure.frozen_config import frozen_policy
from memory_harness.sdebench.domain.corpus import (
    RECORD_CHARS,
    append_source,
    expand_by_source,
    parts,
)
from memory_harness.sdebench.domain.linking import linked_document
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


class ExpandTests(unittest.TestCase):
    def test_the_other_parts_follow_in_document_order_within_the_budget(self):
        parts_by_source = {
            "chat0": ["first turns", "middle " + "x" * 40, "last rule"],
            "decoy": ["unrelated"],
        }
        delivered = [("first turns", "chat0")]
        self.assertEqual(
            expand_by_source(delivered, parts_by_source, 100),
            [
                ("first turns", "chat0"),
                ("middle " + "x" * 40, "chat0"),
                ("last rule", "chat0"),
            ],
        )
        # The long middle part does not fit, but the short last part still does.
        self.assertEqual(
            expand_by_source(delivered, parts_by_source, 25),
            [("first turns", "chat0"), ("last rule", "chat0")],
        )

    def test_a_delivered_middle_part_keeps_its_place_and_others_follow(self):
        parts_by_source = {"chat0": ["a", "b", "c"], "chat1": ["d", "e"]}
        delivered = [("b", "chat0"), ("e", "chat1")]
        self.assertEqual(
            expand_by_source(delivered, parts_by_source, 100),
            [
                ("b", "chat0"),
                ("e", "chat1"),
                ("a", "chat0"),
                ("c", "chat0"),
                ("d", "chat1"),
            ],
        )
        # The lookup can already exceed a small budget. Expansion then adds nothing.
        self.assertEqual(expand_by_source(delivered, parts_by_source, 1), delivered)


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


class LinkTests(unittest.TestCase):
    def test_a_later_conversation_on_the_same_decision_is_linked(self):
        texts = {"task-1:chat0": DECISION, "task-1:chat1": AMENDMENT, **DECOYS}
        self.assertEqual(linked_document("task-1:chat0", texts), "task-1:chat1")
        self.assertEqual(linked_document("task-1:chat1", texts), "task-1:chat0")

    def test_no_document_is_linked_without_a_clear_lead(self):
        texts = {"task-1:chat0": DECISION, **DECOYS}
        self.assertIsNone(linked_document("task-1:chat0", texts))
        self.assertIsNone(linked_document("task-1:absent", texts))
        self.assertIsNone(linked_document("task-1:chat0", {"task-1:chat0": DECISION}))

    def test_the_linked_parts_follow_within_the_budget(self):
        delivered = [("first", "a")]
        added = append_source(delivered, "b", ["second", "x" * 50, "third"], 20)
        self.assertEqual(added, [("first", "a"), ("second", "b"), ("third", "b")])
        self.assertEqual(append_source(added, "b", ["second"], 20), added)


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
            self.assertEqual(store_policy()["MEMORY_RECALL_TOKEN_BUDGET"], "4096")
        self.assertEqual(store_policy(), frozen_policy())
        self.assertEqual(record_chars(), RECORD_CHARS)

    def test_the_expanded_arm_sends_the_rest_of_the_matched_conversation(self):
        folder = self.base / "task-1"
        turns = ["Developer: the penalty schedule for overdue invoices " + "x" * 300]
        turns += [f"Developer: note {i} " + "y" * 300 for i in range(3)]
        turns.append("Developer: final answer, round down to the cent.")
        chat = {"id": "task-1:chat0", "content": "\n".join(turns)}
        decoy = {"id": "task-1:decoy-1", "content": "Developer: the cache retries."}
        with patch.dict(os.environ, {"SDEBENCH_RECORD_CHARS": "400"}):
            self.run_helper("ingest", folder, {"documents": [chat, decoy]})
        query = {"query": "penalty schedule for overdue invoices"}

        frozen = self.run_helper("recall", folder, query)
        self.assertEqual(frozen["sources"], ["task-1:chat0"])
        self.assertNotIn("round down", " ".join(frozen["records"]))

        with patch.dict(os.environ, {"SDEBENCH_EXPAND_SOURCE_BYTES": "8192"}):
            expanded = self.run_helper("recall", folder, query)
        # The lookup found the first part. The others follow in document order.
        self.assertEqual(expanded["records"], parts(chat["content"], 400))
        self.assertEqual(set(expanded["sources"]), {"task-1:chat0"})
        self.assertIn("round down", " ".join(expanded["records"]))
        self.assertEqual(
            expanded["bytes"], sum(len(t.encode()) for t in expanded["records"])
        )

    def test_the_linked_arm_adds_the_amendment_of_the_matched_conversation(self):
        folder = self.base / "task-1"
        documents = [
            {"id": "task-1:chat0", "content": DECISION},
            {"id": "task-1:chat1", "content": AMENDMENT},
        ] + [{"id": name, "content": text} for name, text in DECOYS.items()]
        self.run_helper("ingest", folder, {"documents": documents})
        query = {"query": "merge_records keeps duplicate contacts after a sync"}

        settings = {"SDEBENCH_EXPAND_SOURCE_BYTES": "8192"}
        with patch.dict(os.environ, settings):
            expanded = self.run_helper("recall", folder, query)
        with patch.dict(os.environ, {**settings, "SDEBENCH_LINK_SOURCE": "1"}):
            linked = self.run_helper("recall", folder, query)

        first = expanded["sources"][0]
        self.assertIn(first, {"task-1:chat0", "task-1:chat1"})
        self.assertEqual(set(expanded["sources"]), {first})
        self.assertEqual(
            linked["records"][: len(expanded["records"])], expanded["records"]
        )
        self.assertEqual(set(linked["sources"]), {"task-1:chat0", "task-1:chat1"})
        self.assertEqual(
            linked["bytes"], sum(len(t.encode()) for t in linked["records"])
        )

    def test_invalid_screen_settings_fail_before_any_store(self):
        folder = self.base / "task-1"
        for name, value in (
            ("SDEBENCH_RECORD_CHARS", "2001"),
            ("SDEBENCH_RECORD_CHARS", "0"),
            ("SDEBENCH_RECALL_BYTES", "many"),
            ("SDEBENCH_EXPAND_SOURCE_BYTES", "0"),
            ("SDEBENCH_LINK_SOURCE", "yes"),
            ("SDEBENCH_LINK_SOURCE", "1"),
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
