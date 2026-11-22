import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from project_memory.catalog import classify
from project_memory.policy import choose_adaptive_action
from test_store import ProjectFixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import classification  # noqa: E402
import live_longrun  # noqa: E402
import longrun  # noqa: E402
import stats  # noqa: E402


def worker_reply(reply):
    """Patch the Unix socket so that classify receives one worker reply."""
    sock = MagicMock()
    client = sock.return_value.__enter__.return_value
    client.makefile.return_value.__enter__.return_value = io.BytesIO(
        json.dumps(reply).encode()
    )
    return patch("project_memory.catalog.socket.socket", sock)


# These tests check the Laya worker path, so they select it.
@patch.dict(os.environ, {"MEMORY_CLASSIFIER": "laya"})
class ClassifierProvenanceTests(ProjectFixture):
    def test_rules_override_skips_the_worker(self):
        with patch.dict(os.environ, {"MEMORY_CLASSIFIER": "rules"}):
            labels = classify("Fix the refund total", self.s.nodes, "domain")
        self.assertEqual(labels["classifier"], "rules")
        self.assertEqual(labels["classifier_override"], "rules")
        self.assertNotIn("fallback", labels)
        self.assertEqual((labels["scopes"], labels["scope_source"]), (["r"], "rules"))
        tagged = classify("Fix it @domain(s)", self.s.nodes, "fixed")
        self.assertEqual(
            (tagged["scopes"], tagged["scope_source"]), (["s"], "explicit_tag")
        )

    def test_scope_source_names_the_model_or_the_alias(self):
        reply = {
            "kind": "fix",
            "scopes": ["s"],
            "classifier": "laya",
            "confidence": 0.4,
        }
        with worker_reply(reply):
            labels = classify("Labels print in the wrong order", self.s.nodes, "domain")
        self.assertEqual((labels["scopes"], labels["scope_source"]), (["s"], "model"))
        self.assertEqual(labels["kind_source"], "model")
        reply = {"kind": "fix", "scopes": ["unknown"], "classifier": "laya"}
        with worker_reply(reply):
            labels = classify("Fix the refund", self.s.nodes, "domain")
        self.assertEqual(
            (labels["scopes"], labels["scope_source"]), (["r"], "catalog_alias")
        )

    def test_low_confidence_kind_uses_keywords_only_when_enabled(self):
        reply = {
            "kind": "other",
            "scopes": ["unknown"],
            "classifier": "laya",
            "confidence": 0.03,
        }
        with worker_reply(reply):
            labels = classify("Add a refund preview", self.s.nodes, "laya")
        self.assertEqual((labels["kind"], labels["kind_source"]), ("other", "model"))
        with patch.dict(os.environ, {"MEMORY_LAYA_MIN_KIND_CONFIDENCE": "0.2"}):
            with worker_reply(reply):
                labels = classify("Add a refund preview", self.s.nodes, "laya")
            self.assertEqual(
                (labels["kind"], labels["model_kind"], labels["kind_source"]),
                ("feature", "other", "rules_low_confidence"),
            )
            confident = {**reply, "confidence": 0.5}
            with worker_reply(confident):
                labels = classify("Add a refund preview", self.s.nodes, "laya")
            self.assertEqual(labels["kind"], "other")
        with patch.dict(os.environ, {"MEMORY_LAYA_MIN_KIND_CONFIDENCE": "2"}):
            with self.assertRaises(ValueError):
                classify("Add a refund preview", self.s.nodes, "laya")

    def test_invalid_worker_confidence_uses_keyword_fallback(self):
        for confidence in ("0.1", True, float("nan"), -0.1, 1.1):
            reply = {
                "kind": "other",
                "scopes": ["unknown"],
                "classifier": "laya",
                "confidence": confidence,
            }
            with (
                self.subTest(confidence=confidence),
                patch.dict(os.environ, {"MEMORY_LAYA_MIN_KIND_CONFIDENCE": "0.2"}),
                worker_reply(reply),
            ):
                labels = classify("Add a refund preview", self.s.nodes, "laya")
                self.assertEqual(labels["classifier"], "rules")
                self.assertEqual(labels["fallback"], "ValueError")

    def test_benchmark_reports_the_keyword_baseline(self):
        result = classification.evaluate(suite="heldout")
        self.assertEqual(len(result["cases"]), len(classification.HELDOUT))
        for key in ("keyword_kind_accuracy", "keyword_scope_accuracy", "scope_sources"):
            self.assertIn(key, result)
        # Without a worker both arms use keywords, so the model can fix or break nothing.
        self.assertEqual(
            (result["cases_model_fixed"], result["cases_model_broke"]), (0, 0)
        )


class StoreImprovementTests(ProjectFixture):
    def cli(self, *args):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "project_memory.cli",
                "--project",
                str(self.root),
                *args,
            ],
            capture_output=True,
            text=True,
        )

    def test_invalid_hook_request_does_not_write_state(self):
        payload = {
            "cwd": str(self.root),
            "session_id": "invalid-hook",
            "prompt": "Fix a refund",
        }
        command = [
            sys.executable,
            "-m",
            "project_memory.cli",
            "hook",
            "--mode",
            "fixed",
        ]
        result = subprocess.run(
            command,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout, "")
        self.assertIn("needs a turn ID", result.stderr)
        saved = self.s.db.execute(
            "SELECT count(*) FROM tasks WHERE id=?", ("invalid-hook",)
        ).fetchone()
        self.assertEqual(saved[0], 0)

    def test_pitfall_needs_verification_before_recall(self):
        claim = "The settlement helper stays unchanged in a fresh checkout."
        mid = self.s.submit("old", claim, "Two failed traces.", ["r"], "pitfall")["id"]
        self.s.start("p1", "Fix the settlement helper", "fixed")
        self.assertNotIn(
            mid, [r["id"] for r in self.s.recall("p1", "settlement helper")["records"]]
        )
        self.s.edit(mid, "verify", "Reviewed both traces.")
        self.s.start("p2", "Fix the settlement helper", "fixed")
        self.assertIn(
            mid, [r["id"] for r in self.s.recall("p2", "settlement helper")["records"]]
        )
        with self.assertRaises(ValueError):
            self.s.submit("old", "x", "y", ["r"], "anecdote")

    def test_utility_ignores_searches_after_the_verdict(self):
        used = self.record("Refund deadline is 30 days.", "r")
        late = self.record("Shipping cutoff is noon.", "s")
        for task, passed in (("t1", True), ("t2", False)):
            self.s.start(task, "Fix a refund", "fixed")
            self.s.recall(task, "refund deadline")
            self.s.outcome(task, passed, "Independent check.")
        self.s.recall("t1", "shipping cutoff")
        self.s.start("t3", "Fix a refund", "fixed")
        self.s.recall("t3", "refund deadline")
        stats = {r["id"]: r for r in self.s.utility()}
        self.assertEqual(
            {
                k: stats[used][k]
                for k in ("tasks", "passed", "failed", "unjudged", "pass_rate")
            },
            {"tasks": 3, "passed": 1, "failed": 1, "unjudged": 1, "pass_rate": 0.5},
        )
        self.assertEqual((stats[late]["tasks"], stats[late]["pass_rate"]), (0, None))
        out = self.cli("stats")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(json.loads(out.stdout)), 2)

    def test_recheck_reports_drift_without_changing_status(self):
        flag = self.root / "flag.txt"
        flag.write_text("ok")
        mid = self.s.submit("old", "The flag reads ok.", "Fixture.", ["s"])["id"]
        probe = (
            "import pathlib,sys; sys.exit(pathlib.Path('flag.txt').read_text() != 'ok')"
        )
        checked = self.cli("check", str(mid), "--", sys.executable, "-c", probe)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        passed = self.cli("recheck")
        self.assertEqual(passed.returncode, 0, passed.stderr)
        (row,) = json.loads(passed.stdout)
        self.assertEqual(
            (row["id"], row["passed"], row["verified_revision"]), (mid, True, "unborn")
        )
        flag.write_text("changed")
        failed = self.cli("recheck", str(mid))
        self.assertEqual(failed.returncode, 1)
        self.assertFalse(json.loads(failed.stdout)[0]["passed"])
        self.assertEqual(self.s.inspect(mid)["status"], "active")
        self.s.edit(mid, "forget")
        self.assertEqual(json.loads(self.cli("recheck").stdout), [])
        self.assertNotEqual(self.cli("recheck", str(mid)).returncode, 0)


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
            report = stats.compare({"a": paths, "b": paths}, "a", samples=200)
            self.assertEqual(report["groups"]["a"]["tasks"], 12)
            self.assertTrue(report["differences"]["b"]["paired_by_task"])
            unnamed = Path(folder) / "unnamed.json"
            unnamed.write_text(json.dumps({"cases": [self.row("handoff", True, 1)]}))
            with self.assertRaises(ValueError):
                stats.load_rows(unnamed)

    def test_coding_tasks_take_the_stream_from_the_manifest(self):
        root = Path(__file__).resolve().parents[1] / "results/coding"
        rows = [
            t
            for stream in ("payments", "returns")
            for t in stats.load_rows(root / stream / "fixed/tasks.json")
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
            report = stats.compare(groups, "base", samples=2000)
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
            report = stats.compare(groups, "base", samples=2000)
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
                stats.load_rows(path)


class LongRunFixtureTests(unittest.TestCase):
    def test_rules_with_the_same_text_keep_distinct_records(self):
        rules = longrun.build_rules(__import__("random").Random(1))
        texts = [longrun.rule_text(r) for r in rules]
        # Seed 1 generates the same text in two domains. The test needs that case.
        self.assertLess(len(set(texts)), len(texts))
        with patch.dict(os.environ, {}):
            log = longrun.simulate("fixed", 1, 240, dict(longrun.DEFAULTS))
        self.assertEqual(len(log), 240)


class PolicyDecisionTests(unittest.TestCase):
    def test_alternative_policies_reuse_the_same_outcome_evidence(self):
        known = {
            "recall1": {"n": 2, "rate": 1.0, "cost": 80},
            "recall2": {"n": 2, "rate": 1.0, "cost": 40},
        }
        available = ["recall1", "recall2", "recall3"]
        self.assertEqual(choose_adaptive_action("greedy", known, available), "recall2")
        self.assertEqual(choose_adaptive_action("ucb", known, available), "recall3")


class LiveResumeTests(unittest.TestCase):
    def fake(self, fail_at=None):
        calls = []

        def run_task(path, prompt, name, mode, trace):
            if fail_at is not None and len(calls) == fail_at:
                raise RuntimeError("Interrupted.")
            calls.append(name)
            # The real runner starts the task in the shared store before Codex runs.
            store = live_longrun.Store(path)
            store.start(name, prompt, mode)
            store.db.close()
            trace.write_text("")
            usage = {"input_tokens": 100, "cached_input_tokens": 40}
            return {"usage": usage, "recalled": [], "labels": {}, "seconds": 0}

        return run_task

    def state(self, root):
        manifest = json.loads((root / "report.json").read_text())
        store = live_longrun.Store(root / "repo", root / "state")
        active = sorted(
            tuple(r)
            for r in store.db.execute(
                """SELECT m.text,m.scopes,x.verified FROM memories m
                JOIN examples x ON x.memory=m.id WHERE m.status='active'"""
            )
        )
        store.db.close()
        rows = [
            (r["task"], r["expected_ids"], r["expected_values"])
            for r in manifest["cases"]
        ]
        return rows, active

    def run_live(self, root, max_input=10**9, fail_at=None):
        with patch.dict(
            os.environ, {"MEMORY_SOCKET": str(root.parent / "absent.sock")}
        ):
            live_longrun.evaluate(
                root, "fixed", 12, 0, max_input, run_task=self.fake(fail_at)
            )
            return self.state(root)

    def test_resume_drops_partial_lookups_and_rejects_model_changes(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "run"

            def interrupted(path, prompt, name, mode, trace):
                store = live_longrun.Store(path)
                store.start(name, prompt, mode)
                store.recall(name, prompt, "initial")
                store.recall(name, "Unfinished search.", "failed")
                store.db.close()
                raise RuntimeError("Interrupted after writing events.")

            with self.assertRaises(RuntimeError):
                live_longrun.evaluate(root, "fixed", 4, 0, 100, run_task=interrupted)
            with patch.object(live_longrun, "MODEL", "different-model"):
                with self.assertRaisesRegex(ValueError, "model"):
                    live_longrun.evaluate(
                        root, "fixed", 4, 0, 100, run_task=self.fake()
                    )
            report = live_longrun.evaluate(
                root, "fixed", 4, 0, 100, run_task=self.fake()
            )
            self.assertEqual(report["cases"][0]["recall_calls_after_start"], 0)
            store = live_longrun.Store(root / "repo", root / "state")
            self.assertEqual(
                store.db.execute("SELECT count(*) FROM events").fetchone()[0], 0
            )
            store.db.close()

    def test_resumed_runs_match_an_uninterrupted_run(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            expected = self.run_live(base / "whole")
            self.assertEqual(len(expected[0]), 12)
            # Stop at the input limit after six tasks, before the contract change at task seven.
            self.run_live(base / "limit", max_input=600)
            self.assertEqual(self.run_live(base / "limit"), expected)
            # Stop inside task seven, after the run applied the contract change.
            with self.assertRaises(RuntimeError):
                self.run_live(base / "crash", fail_at=6)
            self.assertEqual(self.run_live(base / "crash"), expected)


class LongRunSettingsTests(unittest.TestCase):
    def test_the_report_records_a_changed_default_when_it_is_unset(self):
        with patch.dict(os.environ, {"MEMORY_INITIAL_SKIP": ""}):
            del os.environ["MEMORY_INITIAL_SKIP"]
            unset = live_longrun.fingerprint("domain", 4, 0, False, lambda: None)
        with patch.dict(os.environ, {"MEMORY_INITIAL_SKIP": "learned"}):
            old = live_longrun.fingerprint("domain", 4, 0, False, lambda: None)
        self.assertEqual(unset["settings"]["MEMORY_INITIAL_SKIP"], "empty")
        self.assertEqual(old["settings"]["MEMORY_INITIAL_SKIP"], "learned")
        # A setting with an unchanged default stays unset in the report.
        self.assertIn("MEMORY_VECTOR_GUARD", unset["settings"])


if __name__ == "__main__":
    unittest.main()
