import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import vibemembench as bench  # noqa: E402


class VibeMemBenchTests(unittest.TestCase):
    def test_the_reused_arm_keeps_the_old_initial_skip_rule(self):
        # Phase 10 pools this arm with Phase 9 attempts, which let the first lookup skip.
        self.assertEqual(bench.POLICY["MEMORY_INITIAL_SKIP"], "learned")

    def test_the_frozen_arm_reads_its_initial_skip_rule(self):
        # The 2026-11-24 freeze records the rule.
        self.assertEqual(bench.frozen_policy()["MEMORY_INITIAL_SKIP"], "empty")

    def test_a_freeze_without_the_initial_skip_rule_used_the_old_rule(self):
        # The 2026-11-21 freeze predates the setting.
        frozen = json.loads(bench.FROZEN.read_text())
        del frozen["settings"]["MEMORY_INITIAL_SKIP"]
        with tempfile.TemporaryDirectory() as folder:
            older = Path(folder) / "frozen-config.json"
            older.write_text(json.dumps(frozen))
            with patch.object(bench, "FROZEN", older):
                self.assertEqual(
                    bench.frozen_policy()["MEMORY_INITIAL_SKIP"], "learned"
                )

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
                [sys.executable, script, *common, "--arms", "frozen-catalog"],
                capture_output=True,
                text=True,
            )
            self.assertIn("Name the catalog folder", run.stderr)
            run = subprocess.run(
                [
                    sys.executable,
                    script,
                    *common,
                    "--arms",
                    "frozen-catalog",
                    "--catalogs",
                    folder,
                ],
                capture_output=True,
                text=True,
            )
            self.assertIn("No generated catalog for", run.stderr)
            run = subprocess.run(
                [
                    sys.executable,
                    script,
                    *common,
                    "--arms",
                    "off",
                    "--attempts",
                    "notes=1-2",
                ],
                capture_output=True,
                text=True,
            )
            self.assertIn("Name these arms in --arms too: notes", run.stderr)
            run = subprocess.run(
                [
                    sys.executable,
                    script,
                    *common,
                    "--arms",
                    "off",
                    "--attempts",
                    "off=2-1",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("Use attempts from 1 upward", run.stderr)
            self.assertFalse((Path(folder) / "out").exists())
            run = subprocess.run(
                [sys.executable, script, *common, "--arms", "nonsense"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("invalid choice", run.stderr)

    def test_learned_recall_records_how_the_target_query_was_routed(self):
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "repo"
            base.mkdir()
            subprocess.run(["git", "init", "-q", str(base)], check=True)
            record = {
                "id": "3",
                "title": "Fix the parser",
                "files": ["src/parser.py"],
                "text": "PR 3 fixed the parser in src/parser.py.",
                "proof": "commit earlier-commit",
            }
            memory = bench.learned_recall(
                base, Path(folder) / "state", [record], "Fix the parser again"
            )
            self.assertEqual(memory["routing"]["catalog_domains"], 0)
            self.assertEqual(memory["routing"]["vector_records"], 0)
            self.assertEqual(memory["routing"]["scopes"], ["unknown"])

            # An absolute catalog path outside the base reaches the store.
            catalog = Path(folder) / "catalogs" / "domains.json"
            catalog.parent.mkdir()
            catalog.write_text(
                '{"version": 1, "domains": [{"id": "parsing", "name": "parser"}]}'
            )
            policy = {**bench.POLICY, "MEMORY_CATALOG": str(catalog)}
            memory = bench.learned_recall(
                base, Path(folder) / "state2", [record], "Fix the parser again", policy
            )
            self.assertEqual(memory["routing"]["catalog_domains"], 1)
            self.assertEqual(memory["routing"]["scopes"], ["parsing"])
            status = subprocess.run(
                ["git", "-C", str(base), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(status.stdout, "")

    def test_score_follows_the_upstream_resolve_rule(self):
        import json
        import tempfile

        cases = [
            ({"passed_match": True, "exit_code": 1, "error": ""}, "verified"),
            ({"passed_match": True, "exit_code": 0, "error": ""}, "verified"),
            ({"passed_match": False, "exit_code": 0, "error": ""}, "failed-tests"),
            ({"passed_match": True, "exit_code": 125, "error": ""}, "verifier-error"),
            ({"passed_match": True, "exit_code": 0, "error": "boom"}, "verifier-error"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for index, (item, expected) in enumerate(cases):
                with self.subTest(item=item):
                    verifier = Path(folder) / f"eval{index}.py"
                    report = json.dumps({"items": [item]})
                    verifier.write_text(
                        "import pathlib\n"
                        f"pathlib.Path('verdict.json').write_text({report!r})\n"
                    )
                    verdict = bench.score(
                        verifier, {}, "patch", Path(folder) / f"grade{index}", False
                    )
                    self.assertEqual(verdict["status"], expected)
                    self.assertEqual(verdict["exit_code"], item["exit_code"])

    def test_attempt_ranges_order_the_schedule_by_attempt(self):
        import argparse

        self.assertEqual(bench.attempt_range("notes=2-3"), ("notes", 2, 3))
        self.assertEqual(bench.attempt_range("frozen=1"), ("frozen", 1, 1))
        for bad in ("notes", "nonsense=1-2", "notes=3-2", "notes=0-1", "notes=a-b"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                bench.attempt_range(bad)
        plan = bench.schedule(
            ("frozen-notes", "notes", "frozen"),
            {"notes": (2, 3), "frozen": (2, 3), "frozen-notes": (1, 3)},
        )
        self.assertEqual(
            plan,
            [
                (1, "frozen-notes"),
                (2, "frozen-notes"),
                (2, "notes"),
                (2, "frozen"),
                (3, "frozen-notes"),
                (3, "notes"),
                (3, "frozen"),
            ],
        )
        self.assertEqual(bench.schedule(("off",), {}), [(1, "off")])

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
        self.assertEqual(summary["hindsight"]["passed_tests_ignoring_budget"], 0)
        over = {
            "arm": "off",
            "status": "budget-exceeded",
            "usage": {},
            "uncached_input_tokens": 90,
            "verdict": {"status": "verified"},
        }
        failed = {**over, "verdict": {"status": "failed-tests"}}
        blocked = {"arm": "off", "status": "gold-blocked"}
        off = bench.outcomes([over, failed, blocked])["off"]
        self.assertEqual((off["attempts"], off["gold_blocked"]), (2, 1))
        self.assertEqual(off["verified"], 0)
        self.assertEqual(off["passed_tests_ignoring_budget"], 1)
        self.assertIsNone(off["uncached_input_per_verified"])
        self.assertEqual(off["uncached_input_per_passed_tests_ignoring_budget"], 180)
        results.append({"arm": "hindsight", "status": "solver-timeout"})
        partial = bench.outcomes(results)["hindsight"]
        self.assertEqual(partial["attempts"], 3)
        self.assertEqual(partial["uncached_input_tokens"], 40)
        self.assertIsNone(partial["uncached_input_per_verified"])
