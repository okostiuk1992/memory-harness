import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory_harness.live.domain.vibemembench import (
    BUDGET,
    MARGIN_ARMS,
    parse_attempt_range,
    collect_context,
    history_records,
    limited_row,
    outcomes,
    schedule,
    solver_budget,
)
from memory_harness.live.application.vibemembench_comparison import official_outcomes
from memory_harness.live.infrastructure import hindsight
from memory_harness.live.infrastructure.frozen_config import (
    frozen_policy,
    margin_policy,
)
from memory_harness.live.infrastructure.learned_recall import learned_recall
from memory_harness.live.infrastructure.verifier import score
from memory_harness.live.interface.vibemembench import (
    attempt_range,
    comparison_settings,
)
from memory_harness.shared.paths import REPOSITORY_ROOT

SCRIPT = REPOSITORY_ROOT / "benchmarks" / "vibemembench.py"


class VibeMemBenchTests(unittest.TestCase):
    def test_the_frozen_arm_reads_its_initial_skip_rule(self):
        # The 2026-11-24 freeze records the rule.
        self.assertEqual(frozen_policy()["MEMORY_INITIAL_SKIP"], "empty")

    def test_the_frozen_arm_reads_the_frozen_settings(self):
        policy = frozen_policy()
        self.assertEqual(policy["MEMORY_RETRIEVAL"], "hybrid")
        self.assertEqual(policy["MEMORY_VECTOR_GUARD"], "on")
        self.assertEqual(policy["MEMORY_RECALL_TOKEN_BUDGET"], "2048")
        self.assertNotIn("MEMORY_MODE", policy)

    def test_a_margin_arm_adds_only_its_margin_to_the_frozen_settings(self):
        for arm, margin in MARGIN_ARMS.items():
            policy = margin_policy(margin)
            self.assertEqual(policy.pop("MEMORY_FIRST_LOOKUP_MARGIN"), margin)
            self.assertEqual(policy, frozen_policy())
            self.assertEqual(parse_attempt_range(f"{arm}=1-10"), (arm, 1, 10))

    def test_a_margin_arm_keeps_a_close_second_record(self):
        import subprocess

        records = [
            {
                "id": str(n),
                "title": f"Fix the parser {n}",
                "files": ["src/parser.py"],
                "text": f"PR {n} fixed the parser in src/parser.py.",
                "proof": f"commit c{n}",
            }
            for n in (1, 2)
        ]
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "repo"
            base.mkdir()
            subprocess.run(["git", "init", "-q", str(base)], check=True)
            absent = {"MEMORY_SOCKET": str(Path(folder) / "absent.sock")}
            deliveries = {}
            for name, policy in (
                ("frozen", frozen_policy()),
                ("margin", margin_policy("1000")),
            ):
                memory = learned_recall(
                    base,
                    Path(folder) / name,
                    records,
                    "Fix the parser in src/parser.py",
                    {**policy, **absent},
                )
                deliveries[name] = (memory["action"], len(memory["records"]))
        self.assertEqual(
            deliveries, {"frozen": ("recall1", 1), "margin": ("recall3", 2)}
        )

    def test_the_hindsight_arm_needs_a_version_and_other_arms_do_not(self):
        import subprocess

        script = str(SCRIPT)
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
                [
                    sys.executable,
                    script,
                    *common,
                    "--arms",
                    "off",
                    "--attempts",
                    "frozen=1-2",
                ],
                capture_output=True,
                text=True,
            )
            self.assertIn("Name these arms in --arms too: frozen", run.stderr)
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

    def test_the_solver_limits_reject_a_value_below_one_at_the_command_line(self):
        import subprocess

        with tempfile.TemporaryDirectory() as folder:
            common = ["run", str(Path(folder) / "out"), "--arms", "off"]
            common += ["--prepared", folder, "--bases", folder, "--upstream", folder]
            for option, value in (
                ("--solver-seconds", "0"),
                ("--uncached-limit", "-5"),
                ("--uncached-limit", "80k"),
            ):
                run = subprocess.run(
                    [sys.executable, str(SCRIPT), *common, option, value],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run.returncode, 2, (option, value))
                self.assertIn("Use a whole number of 1 or more", run.stderr)
            self.assertFalse((Path(folder) / "out").exists())

    def test_the_solver_limits_change_only_the_two_budget_fields(self):
        wide = solver_budget(600, 200_000)
        self.assertEqual(wide["solver_seconds"], 600)
        self.assertEqual(wide["solver_uncached_input_tokens"], 200_000)
        self.assertEqual(
            {
                k: v
                for k, v in wide.items()
                if k not in ("solver_seconds", "solver_uncached_input_tokens")
            },
            {
                k: v
                for k, v in BUDGET.items()
                if k not in ("solver_seconds", "solver_uncached_input_tokens")
            },
        )
        self.assertEqual(list(wide), list(BUDGET))
        self.assertEqual(solver_budget(240, 80_000), BUDGET)
        self.assertEqual(BUDGET["solver_seconds"], 240)
        with self.assertRaises(ValueError):
            solver_budget(0, 80_000)

    def test_the_default_command_line_keeps_the_official_budget(self):
        import argparse

        args = argparse.Namespace(
            output=Path("out"),
            prepared=Path("p"),
            bases=Path("b"),
            upstream=Path("u"),
            hindsight_url="http://127.0.0.1:8888",
            hindsight_version=None,
            manifest=Path("m"),
            arms=["off"],
            jobs=1,
            attempts=[],
            solver_seconds=BUDGET["solver_seconds"],
            uncached_limit=BUDGET["solver_uncached_input_tokens"],
        )
        self.assertEqual(comparison_settings(args).budget, BUDGET)
        args.solver_seconds, args.uncached_limit = 600, 200_000
        budget = comparison_settings(args).budget
        self.assertEqual(budget["solver_seconds"], 600)
        self.assertEqual(budget["solver_uncached_input_tokens"], 200_000)

    def test_a_wide_run_summary_also_scores_the_official_limits(self):
        finished = {
            "arm": "off",
            "status": "verified",
            "seconds": 100.0,
            "usage": {"input_tokens": 1},
            "uncached_input_tokens": 50_000,
            "budget_exceeded": False,
            "patch_sha256": "x",
            "verdict": {"status": "verified"},
            "memory_utf8_bytes": 0,
        }
        slow = {**finished, "seconds": 300.0}
        costly = {**finished, "uncached_input_tokens": 90_000}
        timeout = limited_row(slow, 240, 80_000)
        self.assertEqual(timeout["status"], "solver-timeout")
        for field in ("seconds", "usage", "uncached_input_tokens", "verdict"):
            self.assertNotIn(field, timeout)
        self.assertEqual(timeout["memory_utf8_bytes"], 0)
        over = limited_row(costly, 240, 80_000)
        self.assertEqual(
            (over["status"], over["budget_exceeded"]), ("budget-exceeded", True)
        )
        self.assertEqual(over["verdict"], {"status": "verified"})
        self.assertEqual(limited_row(finished, 240, 80_000), finished)

        rows = [finished, slow, costly]
        official = official_outcomes(rows, solver_budget(600, 200_000))
        assert official is not None
        self.assertEqual(official["off"]["verified"], 1)
        self.assertEqual(official["off"]["passed_tests_ignoring_budget"], 2)
        self.assertEqual(outcomes(rows)["off"]["verified"], 3)
        # A run at the official limits gets the same summary twice.
        self.assertEqual(official_outcomes([finished], BUDGET), outcomes([finished]))
        self.assertIsNone(official_outcomes(rows, solver_budget(120, 80_000)))

    def test_learned_recall_records_how_the_target_query_was_routed(self):
        import subprocess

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
            # No worker, so the result does not depend on this machine.
            frozen = {
                **frozen_policy(),
                "MEMORY_SOCKET": str(Path(folder) / "absent.sock"),
            }
            memory = learned_recall(
                base, Path(folder) / "state", [record], "Fix the parser again", frozen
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
            policy = {**frozen, "MEMORY_CATALOG": str(catalog)}
            memory = learned_recall(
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
                    verdict = score(
                        verifier, {}, "patch", Path(folder) / f"grade{index}", False
                    )
                    self.assertEqual(verdict["status"], expected)
                    self.assertEqual(verdict["exit_code"], item["exit_code"])

    def test_attempt_ranges_order_the_schedule_by_attempt(self):
        import argparse

        self.assertEqual(attempt_range("off=2-3"), ("off", 2, 3))
        self.assertEqual(attempt_range("frozen=1"), ("frozen", 1, 1))
        for bad in ("off", "nonsense=1-2", "off=3-2", "off=0-1", "off=a-b"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                attempt_range(bad)
        plan = schedule(
            ("hindsight", "off", "frozen"),
            {"off": (2, 3), "frozen": (2, 3), "hindsight": (1, 3)},
        )
        self.assertEqual(
            plan,
            [
                (1, "hindsight"),
                (2, "hindsight"),
                (2, "off"),
                (2, "frozen"),
                (3, "hindsight"),
                (3, "off"),
                (3, "frozen"),
            ],
        )
        self.assertEqual(schedule(("off",), {}), [(1, "off")])

    def test_context_uses_whole_records_and_counts_utf8_and_separators(self):
        self.assertEqual(collect_context(["ä", "two", "x"], 8), "- ä\n- x")
        self.assertEqual(collect_context(["ä"], 3), "")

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
        records = history_records(pin, spec, history)
        self.assertIn("earlier-commit", records[0]["proof"])
        self.assertIn("src/parser.py", records[0]["text"])
        self.assertEqual(records[0]["merged_at"], prior["merged_at"])
        for date in ("2024-01-05T12:00:00Z", None):
            with self.subTest(date=date), self.assertRaises(ValueError):
                history_records(pin, spec, {"3": {**prior, "merged_at": date}})

    def test_hindsight_retains_the_shared_text_before_one_target_recall(self):
        with patch.object(
            hindsight,
            "json_request",
            side_effect=[
                {"success": True, "items_count": 1},
                {"results": [{"text": "Fact."}]},
            ],
        ) as request:
            result = hindsight.hindsight_recall(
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

    def test_hindsight_usage_adds_every_bucket_and_operation(self):
        stats = {
            "bank_id": "vmb-x-0",
            "retention_days": 1,
            "buckets": [
                {
                    "time": "2026-11-25T00:00:00Z",
                    "statuses": {"success": 3},
                    "total": 3,
                    "tokens": {
                        "input": 300,
                        "output": 30,
                        "cached": 100,
                        "thoughts": 7,
                        "total": 330,
                    },
                    "series": {
                        "retain": {"calls": 1, "tokens": 120},
                        "consolidation": {"calls": 2, "tokens": 210},
                    },
                },
                {
                    "time": "2026-11-26T00:00:00Z",
                    "statuses": {"success": 1},
                    "total": 1,
                    # A server before reasoning usage omits thoughts.
                    "tokens": {"input": 50, "output": 5, "cached": 0, "total": 55},
                    "series": {"consolidation": {"calls": 1, "tokens": 55}},
                },
            ],
        }
        usage = hindsight.usage_from_stats(stats)
        self.assertEqual(
            (usage["calls"], usage["input_tokens"], usage["cached_tokens"]),
            (4, 350, 100),
        )
        self.assertEqual((usage["output_tokens"], usage["thoughts_tokens"]), (35, 7))
        self.assertEqual(usage["total_tokens"], 385)
        self.assertEqual(
            usage["operations"],
            {
                "retain": {"calls": 1, "total_tokens": 120},
                "consolidation": {"calls": 3, "total_tokens": 265},
            },
        )
        self.assertEqual(usage["retention_days"], 1)

        stats["buckets"][1]["tokens"]["input"] = "50"
        with self.assertRaisesRegex(ValueError, "invalid input token count"):
            hindsight.usage_from_stats(stats)
        with self.assertRaisesRegex(ValueError, "without buckets"):
            hindsight.usage_from_stats({"bank_id": "vmb-x-0"})

    def test_hindsight_usage_waits_for_background_operations(self):
        open_counts = iter([1, 0, 0, 0])
        stats = {
            "buckets": [
                {
                    "total": 1,
                    "tokens": {"input": 9, "output": 1, "cached": 0, "total": 10},
                }
            ]
        }

        def answer(url):
            if "/operations?" in url:
                return {"total": next(open_counts)}
            return stats

        slept = []
        with patch.object(hindsight, "json_request", side_effect=answer) as request:
            usage = hindsight.hindsight_bank_usage(
                "http://localhost:8888", "vmb-x 0", clock=lambda: 0, sleep=slept.append
            )

        self.assertEqual(usage["total_tokens"], 10)
        self.assertEqual(
            slept, [hindsight.OPERATIONS_POLL_SECONDS, hindsight.TRACE_FLUSH_SECONDS]
        )
        urls = [call.args[0] for call in request.call_args_list]
        self.assertEqual(
            urls[0],
            "http://localhost:8888/v1/default/banks/vmb-x%200/operations?status=pending&limit=1",
        )
        self.assertEqual(
            urls[-1],
            "http://localhost:8888/v1/default/banks/vmb-x%200/llm-requests/stats"
            "?period=30d&call_type=llm&split_by=operation",
        )

    def test_hindsight_usage_reports_operations_that_do_not_finish(self):
        times = iter([0, hindsight.OPERATIONS_WAIT_SECONDS])
        with (
            patch.object(hindsight, "json_request", return_value={"total": 1}),
            self.assertRaisesRegex(RuntimeError, "still had open operations"),
        ):
            hindsight.hindsight_bank_usage(
                "http://localhost:8888",
                "vmb-x-0",
                clock=lambda: next(times),
                sleep=lambda _: None,
            )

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
        summary = outcomes(results)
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
        off = outcomes([over, failed, blocked])["off"]
        self.assertEqual((off["attempts"], off["gold_blocked"]), (2, 1))
        self.assertEqual(off["verified"], 0)
        self.assertEqual(off["passed_tests_ignoring_budget"], 1)
        self.assertIsNone(off["uncached_input_per_verified"])
        self.assertEqual(off["uncached_input_per_passed_tests_ignoring_budget"], 180)
        results.append({"arm": "hindsight", "status": "solver-timeout"})
        partial = outcomes(results)["hindsight"]
        self.assertEqual(partial["attempts"], 3)
        self.assertEqual(partial["uncached_input_tokens"], 40)
        self.assertIsNone(partial["uncached_input_per_verified"])
