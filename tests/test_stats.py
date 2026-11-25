import json
import unittest
from pathlib import Path

from memory_harness.reporting.application.trial_comparison import (
    compare_trial_groups,
)
from memory_harness.reporting.infrastructure.trial_rows import load_rows
from memory_harness.shared.paths import REPOSITORY_ROOT


class BootstrapTests(unittest.TestCase):
    def write(self, folder, name, rows, suite="print"):
        path = Path(folder) / name
        path.write_text(json.dumps({"suite": suite, "cases": rows}))
        return path

    def test_suites_that_reuse_task_names_stay_distinct(self):
        import tempfile

        names = {
            "library": ["handoff", "example", "identity", "revision"],
            "dispatch": ["handoff", "example", "identity", "revision"],
            "print": ["stock", "approval", "job", "audit"],
        }
        with tempfile.TemporaryDirectory() as folder:
            paths = [
                self.write(
                    folder, s + ".json", [self.row(t, True, 10) for t in tasks], s
                )
                for s, tasks in names.items()
            ]
            report = compare_trial_groups({"a": paths, "b": paths}, "a", samples=200)
            self.assertEqual(report["groups"]["a"]["tasks"], 12)
            self.assertTrue(report["differences"]["b"]["paired_by_task"])
            unnamed = Path(folder) / "unnamed.json"
            unnamed.write_text(json.dumps({"cases": [self.row("handoff", True, 1)]}))
            with self.assertRaises(ValueError):
                load_rows(unnamed)

    def test_coding_tasks_take_the_stream_from_the_manifest(self):
        root = REPOSITORY_ROOT / "results/coding"
        rows = [
            t
            for stream in ("payments", "returns")
            for t in load_rows(root / stream / "fixed/tasks.json")
        ]
        self.assertEqual(len({t["task"] for t in rows}), 14)

    def row(self, task, passed, uncached):
        usage = {
            "input_tokens": 1000 + uncached,
            "cached_input_tokens": 1000,
            "output_tokens": 10,
        }
        return {"task": task, "passed": passed, "usage": usage}

    def test_paired_difference_and_noise(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            base = [self.row(t, True, 100 + i) for i in range(5) for t in "abcd"]
            cheaper = [self.row(t, True, 50 + i) for i in range(5) for t in "abcd"]
            noisy = [
                self.row(t, True, 100 + (i % 2) * 40 - 20)
                for i in range(5)
                for t in "abcd"
            ]
            groups = {
                "base": [self.write(folder, "a.json", base)],
                "cheaper": [self.write(folder, "b.json", cheaper)],
                "noisy": [self.write(folder, "c.json", noisy)],
            }
            report = compare_trial_groups(groups, "base", samples=2000)
        cheaper = report["differences"]["cheaper"]
        self.assertTrue(cheaper["paired_by_task"])
        self.assertEqual(cheaper["uncached_input_tokens"]["difference"], -50.0)
        self.assertTrue(cheaper["uncached_input_tokens"]["ci_excludes_zero"])
        self.assertFalse(
            report["differences"]["noisy"]["pass_rate"]["ci_excludes_zero"]
        )
        self.assertEqual(
            report["groups"]["base"]["repeat_spread"]["print/a"]["repeats"], 5
        )

    def test_per_success_change_keeps_the_cost_of_failed_attempts(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            base = [self.row(t, True, 100) for _ in range(5) for t in "abcd"]
            cheaper = [self.row(t, True, 50) for _ in range(5) for t in "abcd"]
            # The same cost per attempt, but task a always fails: 2000 tokens buy 15 passes.
            failing = [self.row(t, t != "a", 100) for _ in range(5) for t in "abcd"]
            groups = {
                "base": [self.write(folder, "a.json", base)],
                "cheaper": [self.write(folder, "b.json", cheaper)],
                "failing": [self.write(folder, "c.json", failing)],
            }
            report = compare_trial_groups(groups, "base", samples=2000)
        cheaper = report["differences"]["cheaper"]["uncached_input_per_success"]
        self.assertEqual(cheaper["relative_change"], -0.5)
        self.assertTrue(cheaper["ci_excludes_zero"])
        failing = report["differences"]["failing"]["uncached_input_per_success"]
        self.assertAlmostEqual(failing["relative_change"], 1 / 3, places=3)

    def test_rejects_rows_without_usage(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "bad.json", [{"task": "a", "passed": True}])
            with self.assertRaises(ValueError):
                load_rows(path)


if __name__ == "__main__":
    unittest.main()
