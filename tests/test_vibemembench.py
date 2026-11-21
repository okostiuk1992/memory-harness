import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import vibemembench as bench  # noqa: E402


class VibeMemBenchTests(unittest.TestCase):
    def test_notes_group_the_history_by_area_newest_first(self):
        records = [
            {
                "id": "3",
                "title": "Old parser fix",
                "files": ["src/a.py"],
                "merged_at": "2024-01-01",
            },
            {
                "id": "7",
                "title": "New parser fix",
                "files": ["src/b.py", "docs/x.md"],
                "merged_at": "2024-02-01",
            },
        ]
        self.assertEqual(
            bench.notes(records),
            [
                "docs: New parser fix (PR 7)",
                "src: New parser fix (PR 7); Old parser fix (PR 3)",
            ],
        )

    def test_the_frozen_arm_reads_the_frozen_settings(self):
        policy = bench.frozen_policy()
        self.assertEqual(policy["MEMORY_RETRIEVAL"], "hybrid")
        self.assertEqual(policy["MEMORY_VECTOR_GUARD"], "on")
        self.assertEqual(policy["MEMORY_RECALL_TOKEN_BUDGET"], "2048")
        self.assertNotIn("MEMORY_MODE", policy)
        self.assertEqual(bench.POLICY["MEMORY_RETRIEVAL"], "lexical")

    def test_the_hindsight_arm_needs_a_version_and_other_arms_do_not(self):
        import subprocess
        import tempfile

        script = str(Path(bench.__file__))
        with tempfile.TemporaryDirectory() as folder:
            common = [
                "run",
                str(Path(folder) / "out"),
                "--prepared",
                folder,
                "--bases",
                folder,
                "--upstream",
                folder,
            ]
            run = subprocess.run(
                [sys.executable, script, *common, "--arms", "hindsight"],
                capture_output=True,
                text=True,
            )
            self.assertIn("Name the Hindsight version", run.stderr)
            run = subprocess.run(
                [sys.executable, script, *common, "--arms", "nonsense"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("invalid choice", run.stderr)

    def test_context_uses_whole_records_and_counts_utf8_and_separators(self):
        self.assertEqual(bench.collect_context(["ä", "two", "x"], 8), "- ä\n- x")
        self.assertEqual(bench.collect_context(["ä"], 3), "")

    def test_history_requires_a_pinned_pull_request_merged_before_the_target(self):
        pin = {"instance_id": "example__sample-5", "history_prs": [3]}
        spec = {"repo": "example/sample", "created_at": "2024-01-05 12:00:00"}
        prior = {
            "html_url": "https://github.com/example/sample/pull/3",
            "merged_at": "2024-01-05T11:59:59Z",
            "merge_commit_sha": "earlier-commit",
            "title": "Fix the parser",
            "files": ["src/parser.py"],
        }
        history = {"3": prior}
        records = bench.history_records(pin, spec, history)
        self.assertIn("earlier-commit", records[0]["proof"])
        self.assertIn("src/parser.py", records[0]["text"])
        self.assertEqual(records[0]["merged_at"], prior["merged_at"])
        for date in ("2024-01-05T12:00:00Z", None):
            with self.subTest(date=date), self.assertRaises(ValueError):
                bench.history_records(pin, spec, {"3": {**prior, "merged_at": date}})

    def test_hindsight_retains_the_shared_text_before_one_target_recall(self):
        with patch.object(
            bench,
            "json_request",
            side_effect=[
                {"success": True, "items_count": 1},
                {"results": [{"text": "Fact."}]},
            ],
        ) as request:
            result = bench.hindsight_recall(
                "http://localhost:8888",
                "probe",
                [{"id": "3", "text": "Fact.", "merged_at": "2024-01-01T00:00:00Z"}],
                "Task",
                "2024-02-01T00:00:00+00:00",
            )
        self.assertEqual(result["records"], ["Fact."])
        retain, recall = [call.args for call in request.call_args_list]
        self.assertEqual(
            retain[1],
            {
                "items": [
                    {
                        "content": "Fact.",
                        "document_id": "3",
                        "timestamp": "2024-01-01T00:00:00Z",
                    }
                ],
                "async": False,
            },
        )
        self.assertEqual(recall[0], retain[0] + "/recall")
        self.assertEqual(recall[1]["query"], "Task")
        self.assertEqual(recall[1]["query_timestamp"], "2024-02-01T00:00:00+00:00")

    def test_token_cost_includes_failed_attempts(self):
        results = [
            {
                "arm": "hindsight",
                "status": "verified",
                "usage": {},
                "uncached_input_tokens": 30,
            },
            {
                "arm": "hindsight",
                "status": "failed-tests",
                "usage": {},
                "uncached_input_tokens": 10,
            },
            {"arm": "learned-keywords", "status": "memory-error"},
        ]
        summary = bench.outcomes(results)
        self.assertEqual(summary["hindsight"]["uncached_input_per_verified"], 40)
        self.assertEqual(summary["hindsight"]["completed_solvers"], 2)
        self.assertIsNone(summary["learned-keywords"]["uncached_input_per_verified"])
        results.append({"arm": "hindsight", "status": "solver-timeout"})
        partial = bench.outcomes(results)["hindsight"]
        self.assertEqual(partial["attempts"], 3)
        self.assertEqual(partial["uncached_input_tokens"], 40)
        self.assertIsNone(partial["uncached_input_per_verified"])
