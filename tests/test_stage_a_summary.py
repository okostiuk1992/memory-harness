import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory_harness.live.domain.vibemembench import BUDGET, solver_budget
from memory_harness.reporting.application.stage_a_summary import (
    summarize_stage_a_runs,
)
from memory_harness.reporting.domain.stage_a_pooling import outcome, resolved
from memory_harness.shared.paths import REPOSITORY_ROOT

SCRIPT = REPOSITORY_ROOT / "benchmarks" / "stage_a_summary.py"
WIDE = solver_budget(600, 200_000)


def verdict(passed_match: bool, exit_code: int = 0, error: str = "") -> dict:
    return {"passed_match": passed_match, "exit_code": exit_code, "error": error}


def row(case: str, arm: str, status: str, tokens: int | None = 50, **extra) -> dict:
    out = {"case": case, "arm": arm, "status": status, "memory_utf8_bytes": 10}
    if tokens is not None:
        out.update(
            usage={"input_tokens": tokens, "output_tokens": 1},
            uncached_input_tokens=tokens,
            seconds=10.0,
            budget_exceeded=False,
        )
    out.update(extra)
    return out


def write(
    folder: Path, name: str, gold: dict, results: list[dict], budget: dict = BUDGET
) -> Path:
    path = folder / name / "comparison.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"budget": budget, "gold": gold, "results": results}))
    return path


def wide_run(folder: Path) -> Path:
    """Write a run with the wider limits. Case a is slow, b is costly, and c is cheap."""
    return write(
        folder,
        "vibemembench-wide",
        {name: verdict(True) | {"status": "verified"} for name in "abc"},
        [
            row("a", "off", "verified", verdict=verdict(True), seconds=300.0),
            row("b", "off", "verified", tokens=90_000, verdict=verdict(True)),
            row("c", "off", "verified", verdict=verdict(True)),
            row("a", "notes", "solver-timeout", tokens=None),
            row("b", "notes", "verified", verdict=verdict(True)),
            row("c", "notes", "verified", verdict=verdict(True)),
        ],
        WIDE,
    )


class StageASummaryTests(unittest.TestCase):
    def test_the_upstream_rule_ignores_the_container_exit_code(self):
        self.assertTrue(resolved(verdict(True, exit_code=1)))
        self.assertFalse(resolved(verdict(False)))
        self.assertFalse(resolved(verdict(True, exit_code=125)))
        self.assertFalse(resolved(verdict(True, error="boom")))

    def test_rescoring_keeps_the_budget_rule_and_the_test_verdict(self):
        old = row(
            "a", "off", "failed-tests", verdict={**verdict(True, 1), "status": "x"}
        )
        self.assertEqual(outcome(old)["status"], "verified")
        over = row(
            "a", "off", "budget-exceeded", budget_exceeded=True, verdict=verdict(True)
        )
        result = outcome(over)
        self.assertEqual(result["status"], "budget-exceeded")
        self.assertFalse(result["passed"])
        self.assertTrue(result["passed_any_cost"])
        timeout = outcome(row("a", "off", "solver-timeout", tokens=None))
        self.assertFalse(timeout["completed"])
        self.assertEqual(timeout["seconds"], BUDGET["solver_seconds"])

    def test_a_wide_run_is_scored_again_at_the_official_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            summary = summarize_stage_a_runs([wide_run(Path(folder))])
            self.assertEqual(summary["budget"], BUDGET)
            off = summary["cases"]
            # A turn of 300 seconds would have stopped at 240 seconds, with no usage.
            self.assertEqual(off["a"]["off"]["status"], "solver-timeout")
            self.assertEqual(off["a"]["off"]["seconds"], BUDGET["solver_seconds"])
            self.assertIsNone(off["a"]["off"]["uncached_input_tokens"])
            # The token limit is checked after the turn, so the verdict stays.
            self.assertEqual(off["b"]["off"]["status"], "budget-exceeded")
            self.assertTrue(off["b"]["off"]["passed_any_cost"])
            self.assertEqual(off["c"]["off"]["status"], "verified")
            # A timeout at the wide limit stays a timeout.
            self.assertEqual(off["a"]["notes"]["status"], "solver-timeout")
            self.assertEqual(summary["summary"]["off"]["verified"], 1)

    def test_a_wide_run_keeps_its_results_at_its_own_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            summary = summarize_stage_a_runs(
                [wide_run(Path(folder))], solver_seconds=600, uncached_limit=200_000
            )
            self.assertEqual(summary["budget"], WIDE)
            self.assertEqual(summary["summary"]["off"]["verified"], 3)
            timeout = summary["cases"]["a"]["notes"]
            self.assertEqual(timeout["seconds"], 600)

    def test_a_run_cannot_be_scored_above_its_own_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            official = write(
                Path(folder),
                "vibemembench-official",
                {"a": verdict(True) | {"status": "verified"}},
                [row("a", "off", "verified", verdict=verdict(True))],
            )
            with self.assertRaisesRegex(ValueError, "lower solver limits"):
                summarize_stage_a_runs([official], solver_seconds=600)

    def test_a_comparison_without_a_solver_limit_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write(Path(folder), "vibemembench-old", {}, [], budget={})
            with self.assertRaisesRegex(ValueError, "no solver time limit"):
                summarize_stage_a_runs([path])

    def test_the_command_line_pools_at_the_requested_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            wide_run(Path(folder))
            output = Path(folder) / "summary.json"
            common = [sys.executable, str(SCRIPT), str(output), "--runs", folder]
            common += ["--glob", "vibemembench-wide", "--arms", "off", "notes"]
            run = subprocess.run(
                [*common, "--solver-seconds", "600", "--uncached-limit", "200000"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            summary = json.loads(output.read_text())
            self.assertEqual(summary["budget"]["solver_seconds"], 600)
            self.assertEqual(summary["summary"]["off"]["verified"], 3)
            run = subprocess.run(
                [*common, "--solver-seconds", "0"], capture_output=True, text=True
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("Use a whole number of 1 or more", run.stderr)

    def test_a_later_run_supplies_the_arms_of_a_gold_blocked_case(self):
        with tempfile.TemporaryDirectory() as folder:
            first = write(
                Path(folder),
                "vibemembench-stage-a-b1",
                {
                    "a": verdict(True, exit_code=1) | {"status": "failed-tests"},
                    "b": verdict(True) | {"status": "verified"},
                },
                [
                    row("a", "off", "gold-blocked", tokens=None),
                    row("a", "notes", "gold-blocked", tokens=None),
                    row("b", "off", "verified", verdict=verdict(True)),
                    row("b", "notes", "solver-timeout", tokens=None),
                ],
            )
            later = write(
                Path(folder),
                "vibemembench-stage-a-r1",
                {"a": verdict(True, exit_code=1) | {"status": "verified"}},
                [
                    row("a", "off", "failed-tests", verdict=verdict(False)),
                    row("a", "notes", "verified", verdict=verdict(True)),
                ],
            )
            summary = summarize_stage_a_runs([first, later])
            self.assertEqual(summary["common_cases"], ["a", "b"])
            self.assertEqual(summary["excluded"], {})
            notes = summary["summary"]["notes"]
            self.assertEqual((notes["verified"], notes["solver_timeouts"]), (1, 1))
            self.assertTrue(notes["cost_is_lower_bound"])
            self.assertEqual(notes["uncached_input_per_verified"], 50)
            # The timeout counts the full solver limit: (10 + 240) seconds for one fix.
            self.assertEqual(
                notes["end_to_end_seconds_per_verified"],
                10 + BUDGET["solver_seconds"],
            )
            (pair,) = summary["pairs"]
            self.assertEqual((pair["baseline"], pair["candidate"]), ("off", "notes"))
            self.assertEqual((pair["baseline_only"], pair["candidate_only"]), (1, 1))
            # The cost change leaves out case b, where the notes solver timed out.
            self.assertEqual(pair["cost_cases"], 1)

            duplicate = write(
                Path(folder),
                "vibemembench-stage-a-r2",
                {},
                [row("a", "off", "verified", verdict=verdict(True))],
            )
            with self.assertRaisesRegex(
                ValueError, "Two runs report off attempt 1 on a"
            ):
                summarize_stage_a_runs([first, later, duplicate])

    def test_repeats_pool_by_case_and_the_default_keeps_attempt_one(self):
        with tempfile.TemporaryDirectory() as folder:
            first = write(
                Path(folder),
                "vibemembench-stage-a-b1",
                {"a": verdict(True) | {"status": "verified"}},
                [
                    row("a", "notes", "verified", verdict=verdict(True)),
                    row("a", "frozen", "failed-tests", verdict=verdict(False)),
                ],
            )
            repeats = write(
                Path(folder),
                "vibemembench-stage-a-p7",
                {"a": verdict(True) | {"status": "verified"}},
                [
                    row(
                        "a", "notes", "failed-tests", attempt=2, verdict=verdict(False)
                    ),
                    row(
                        "a", "notes", "failed-tests", attempt=3, verdict=verdict(False)
                    ),
                    row("a", "frozen", "verified", attempt=2, verdict=verdict(True)),
                    row("a", "frozen", "verified", attempt=3, verdict=verdict(True)),
                ],
            )
            first_only = summarize_stage_a_runs([first, repeats])
            self.assertEqual(first_only["summary"]["notes"]["attempts"], 1)
            self.assertEqual(first_only["summary"]["frozen"]["verified"], 0)

            pooled = summarize_stage_a_runs(
                [first, repeats],
                arms=["notes", "frozen"],
                all_attempts=True,
                pairs=[("notes", "frozen")],
            )
            notes, frozen = pooled["summary"]["notes"], pooled["summary"]["frozen"]
            self.assertEqual((notes["attempts"], notes["verified"]), (3, 1))
            self.assertEqual((frozen["attempts"], frozen["verified"]), (3, 2))
            (pair,) = pooled["pairs"]
            self.assertEqual(pair["attempts"], [3, 3])
            # Frozen verified more attempts of case a than the notes did.
            self.assertEqual((pair["baseline_only"], pair["candidate_only"]), (0, 1))
            self.assertAlmostEqual(pair["pass_rate"]["difference"], 1 / 3, places=4)
            self.assertEqual(len(pooled["cases"]["a"]["notes"]), 3)


if __name__ == "__main__":
    unittest.main()
