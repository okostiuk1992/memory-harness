import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from memory_harness.live.application.repo_replay import (
    check_gold,
    grade,
    runnable_tasks,
    screen_commit,
    write_repo_issues,
)
from memory_harness.live.domain.repo_replay import (
    HIDDEN_TESTS_NOTE,
    hidden_problem,
    history_records,
    is_candidate,
    issue_leaks,
    outside_reads,
    pilot_tasks,
    screen_row,
    task_problem,
    verdict,
)
from memory_harness.live.infrastructure.repo_checkout import (
    build_base,
    install_dependencies,
    non_merge_commits,
    overlay,
)

ALIAS = "import { registerHooks } from 'node:module';\nregisterHooks({});\n"
PACKAGE = {"name": "demo", "version": "1.0.0", "private": True}
LOCK = {
    "name": "demo",
    "version": "1.0.0",
    "lockfileVersion": 3,
    "requires": True,
    "packages": {"": {"name": "demo", "version": "1.0.0"}},
}
TEST = """import assert from 'node:assert/strict';
import test from 'node:test';
import { add } from '../../src/add.ts';
test('adds', () => assert.equal(add(1, 2), 3));
test('adds zero', () => assert.equal(add(0, 2), 2));
"""


def commit(sha: str, files: list[str], subject: str = "Fix it", body: str = "") -> dict:
    return {
        "sha": sha,
        "date": "2026-11-01",
        "subject": subject,
        "body": body,
        "files": files,
    }


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


class RepoReplayRuleTests(unittest.TestCase):
    def test_a_candidate_changes_source_and_unit_tests(self):
        self.assertTrue(
            is_candidate(commit("a", ["src/x.ts", "tests/unit/x.test.mts"]))
        )
        self.assertFalse(is_candidate(commit("a", ["src/x.ts", "tests/e2e/x.spec.ts"])))
        self.assertFalse(is_candidate(commit("a", ["tests/unit/x.test.mts"])))

    def test_the_screen_finds_the_tests_that_start_to_pass(self):
        before = {"results": {"t::a": "fail", "t::b": "pass"}, "error": None}
        after = {
            "results": {"t::a": "pass", "t::b": "pass", "t::c": "pass"},
            "error": None,
        }
        row = screen_row(
            commit("a", ["src/x.ts", "tests/unit/t.test.mts"]), before, after
        )
        self.assertEqual(
            (row["fail_to_pass"], row["pass_to_pass"], row["usable"]),
            (["t::a", "t::c"], ["t::b"], True),
        )
        broken = {"results": {"t::a": "pass", "t::b": "fail"}, "error": None}
        self.assertFalse(
            screen_row(commit("a", ["src/x.ts"]), before, broken)["usable"]
        )

    def test_the_pilot_keeps_small_usable_tasks_and_is_seeded(self):
        rows = [
            {
                "usable": n % 3 != 0,
                "fail_to_pass": ["t"] * (n % 13),
                "changed_files": 5,
                "date": f"2026-11-{n:02}",
            }
            for n in range(1, 29)
        ]
        first = pilot_tasks(rows, 5, 7)
        self.assertEqual(first, pilot_tasks(rows, 5, 7))
        self.assertTrue(
            all(r["usable"] and 1 <= len(r["fail_to_pass"]) <= 10 for r in first)
        )
        self.assertEqual([r["date"] for r in first], sorted(r["date"] for r in first))

    def test_history_records_name_the_commit_and_its_files(self):
        records = history_records(
            [commit("abcdef1234567890", ["src/x.ts"], "Add x", "Why x.")]
        )
        self.assertEqual(
            records[0]["text"], "Commit abcdef1: Add x. Why x. Changed files: src/x.ts."
        )
        self.assertEqual(records[0]["id"], "abcdef123456")

    def test_the_problem_names_the_test_files(self):
        problem = task_problem(
            commit("a", ["src/x.ts", "tests/unit/x.test.mts"], "Fix x")
        )
        self.assertTrue(problem.startswith("Fix x\n\n"))
        self.assertIn("- tests/unit/x.test.mts", problem)

    def test_a_verdict_needs_every_expected_test(self):
        task = {"fail_to_pass": ["t::a"], "pass_to_pass": ["t::b"]}
        passed = {"results": {"t::a": "pass", "t::b": "pass"}, "error": None}
        self.assertEqual(verdict(task, passed)["status"], "verified")
        lost = {"results": {"t::a": "pass", "t::b": "fail"}, "error": None}
        self.assertEqual(verdict(task, lost)["not_passing"], ["t::b"])
        self.assertEqual(
            verdict(task, {"results": {}, "error": "timeout"})["status"],
            "verifier-error",
        )

    def test_an_issue_leaks_test_code_test_names_and_test_files(self):
        diff = "+test('adds', () => assert.equal(add(1, 2), 3));\n+});\n"
        files = ["tests/unit/add.test.mts"]
        names = ["add.test.mts::adds two numbers and keeps the order of them"]
        self.assertEqual(
            issue_leaks("Make add return the sum.", diff, files, names), []
        )
        self.assertEqual(
            issue_leaks("Fix it:\n```ts\nadd()\n```", diff, files, names),
            ["code block"],
        )
        self.assertEqual(
            issue_leaks("See add.test.mts.", diff, files, names),
            ["test file tests/unit/add.test.mts"],
        )
        reflowed = "Run `test('adds', () =>\n  assert.equal(add(1, 2), 3));`"
        leaks = issue_leaks(reflowed, diff, files, names)
        self.assertEqual(len(leaks), 1)
        self.assertTrue(leaks[0].startswith("copied test line"))
        named = "It adds two numbers and keeps the order of them."
        self.assertEqual(
            issue_leaks(named, diff, files, names),
            ["test name adds two numbers and keeps the order of them"],
        )

    def test_outside_reads_count_commands_and_changed_paths_only(self):
        markers = ["/r/app", "/r/prepared"]

        def command(text, output=""):
            item = {
                "type": "command_execution",
                "command": text,
                "aggregated_output": output,
            }
            return json.dumps({"type": "item.completed", "item": item})

        trace = "\n".join(
            [
                command("cd /r/prepared-run/a/source"),
                command("lsof -i :3000", output="node 1 cwd DIR /r/app"),
                "not json",
            ]
        )
        self.assertEqual(outside_reads(trace, markers), [])
        self.assertEqual(
            outside_reads(command("git -C /r/app show x"), markers), ["/r/app"]
        )
        change = {"type": "file_change", "changes": [{"path": "/r/prepared/hidden/a"}]}
        self.assertEqual(
            outside_reads(json.dumps({"item": change}), markers), ["/r/prepared"]
        )
        self.assertEqual(outside_reads(command("ls /r/apps"), markers), [])

    def test_the_hidden_problem_is_the_issue_with_the_note(self):
        self.assertEqual(
            hidden_problem("Sum the numbers.\n"),
            f"Sum the numbers.\n\n{HIDDEN_TESTS_NOTE}",
        )

    def test_a_hidden_run_needs_issues_and_drops_leaky_ones(self):
        with tempfile.TemporaryDirectory() as folder:
            prepared = Path(folder)
            (prepared / "hidden").mkdir()
            for case in ("a", "b"):
                (prepared / "hidden" / f"{case}.diff").write_text("+x\n")
            names = {"fail_to_pass": [], "test_files": ["tests/unit/x.test.mts"]}
            plan = {
                "tests": "hidden",
                "tasks": [{"case": "a", **names}, {"case": "b", **names}],
            }
            (prepared / "issues.json").write_text(
                json.dumps({"a": {"text": "Do a.", "leaks": []}})
            )
            with self.assertRaises(ValueError):
                runnable_tasks(prepared, plan)
            (prepared / "issues.json").write_text(
                json.dumps(
                    {
                        "a": {"text": "Do a.", "leaks": []},
                        "b": {"text": "```\nb\n```", "leaks": []},
                    }
                )
            )
            tasks, excluded = runnable_tasks(prepared, plan)
        self.assertEqual([t["case"] for t in tasks], ["a"])
        self.assertTrue(tasks[0]["problem"].startswith("Do a."))
        self.assertEqual(excluded, ["b"])
        visible = {"tasks": [{"case": "a", "problem": "p"}]}
        self.assertEqual(runnable_tasks(prepared, visible), (visible["tasks"], []))

    def test_the_issue_step_keeps_written_issues_and_skips_failures(self):
        with tempfile.TemporaryDirectory() as folder:
            prepared = Path(folder)
            (prepared / "hidden").mkdir()
            tasks = []
            for case in ("a", "b", "c"):
                (prepared / "hidden" / f"{case}.diff").write_text("+x\n")
                tasks.append(
                    {
                        "case": case,
                        "message": "m",
                        "fail_to_pass": [],
                        "test_files": ["tests/unit/x.test.mts"],
                    }
                )
            (prepared / "tasks.json").write_text(
                json.dumps({"tests": "hidden", "tasks": tasks})
            )

            def writer(checkout, prompt, trace):
                if checkout.name == "b":
                    raise RuntimeError("Codex turn failed.")
                text = "" if checkout.name == "c" else "Do it."
                return {"text": text, "usage": {}, "seconds": 1}

            target = "memory_harness.live.application.repo_replay.write_issue"
            with mock.patch(target, writer), self.assertRaises(RuntimeError):
                write_repo_issues(prepared, 2, lambda line: None)
            written = json.loads((prepared / "issues.json").read_text())
            self.assertEqual(list(written), ["a"])
            self.assertEqual(written["a"]["leaks"], [])

            calls = []
            with mock.patch(
                target,
                lambda *args: (
                    calls.append(args[0].name)
                    or {"text": "Do it.", "usage": {}, "seconds": 1}
                ),
            ):
                self.assertEqual(write_repo_issues(prepared, 1, lambda line: None), [])
            self.assertEqual(sorted(calls), ["b", "c"])


class RepoReplayCheckoutTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        repo = self.repo = self.root / "repo"
        (repo / "scripts").mkdir(parents=True)
        (repo / "src").mkdir()
        (repo / "tests/unit").mkdir(parents=True)
        (repo / ".codex").mkdir()
        (repo / ".codex/hooks.json").write_text("{}")
        (repo / ".gitignore").write_text("/node_modules\n")
        (repo / "scripts/register-test-alias.mjs").write_text(ALIAS)
        (repo / "package.json").write_text(json.dumps(PACKAGE))
        (repo / "package-lock.json").write_text(json.dumps(LOCK))
        (repo / "src/add.ts").write_text(
            "export const add = (a: number, b: number) => a * b + b;\n"
        )
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "start")
        (repo / "src/add.ts").write_text(
            "export const add = (a: number, b: number) => a + b;\n"
        )
        (repo / "tests/unit/add.test.mts").write_text(TEST)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "Fix add", "-m", "Sums two numbers.")

    def test_the_screen_and_the_base_reproduce_the_task(self):
        commits = non_merge_commits(self.repo)
        self.assertEqual([c["subject"] for c in commits], ["Fix add", "start"])
        self.assertEqual(commits[0]["body"], "Sums two numbers.")
        row = screen_commit(self.repo, commits[0], self.root / "cache")
        self.assertTrue(row["usable"])
        self.assertEqual(row["fail_to_pass"], ["add.test.mts::adds"])
        self.assertEqual(row["pass_to_pass"], ["add.test.mts::adds zero"])

        modules = install_dependencies(
            self.repo, f"{commits[0]['sha']}^", self.root / "cache"
        )
        base = self.root / "base"
        build_base(self.repo, commits[0]["sha"], row["test_files"], modules, base)
        self.assertFalse((base / ".codex").exists())
        self.assertTrue((base / "tests/unit/add.test.mts").exists())
        self.assertEqual(git(base, "status", "--porcelain"), "")
        self.assertEqual(grade(base, row, None)["status"], "failed-tests")
        check_gold(self.repo, commits[0], base, row, None)

        (base / "src/add.ts").write_text(
            "export const add = (a: number, b: number) => a + b;\n"
        )
        self.assertEqual(
            grade(base, row, None),
            {
                "status": "verified",
                "not_passing": [],
                "error": None,
                "tests_edited": False,
            },
        )

    def test_grading_restores_edited_tests(self):
        commits = non_merge_commits(self.repo)
        row = screen_commit(self.repo, commits[0], self.root / "cache")
        modules = install_dependencies(
            self.repo, f"{commits[0]['sha']}^", self.root / "cache"
        )
        base = self.root / "base"
        build_base(self.repo, commits[0]["sha"], row["test_files"], modules, base)
        (base / "tests/unit/add.test.mts").write_text(
            "import test from 'node:test';\ntest('adds', () => {});\n"
        )
        result = grade(base, row, None)
        self.assertEqual(
            (result["status"], result["tests_edited"]), ("failed-tests", True)
        )

    def test_hidden_tests_stay_out_of_the_base_until_grading(self):
        commits = non_merge_commits(self.repo)
        row = screen_commit(self.repo, commits[0], self.root / "cache")
        modules = install_dependencies(
            self.repo, f"{commits[0]['sha']}^", self.root / "cache"
        )
        base, hidden = self.root / "base", self.root / "hidden"
        build_base(self.repo, commits[0]["sha"], [], modules, base)
        overlay(self.repo, commits[0]["sha"], row["test_files"], hidden)
        self.assertFalse((base / "tests/unit/add.test.mts").exists())
        check_gold(self.repo, commits[0], base, row, hidden)

        (base / "tests/unit").mkdir(parents=True)
        (base / "tests/unit/add.test.mts").write_text(
            "import test from 'node:test';\ntest('adds', () => {});\n"
        )
        self.assertEqual(grade(base, row, hidden)["status"], "failed-tests")
        (base / "src/add.ts").write_text(
            "export const add = (a: number, b: number) => a + b;\n"
        )
        self.assertEqual(grade(base, row, hidden)["status"], "verified")


if __name__ == "__main__":
    unittest.main()
