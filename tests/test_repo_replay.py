import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from memory_harness.live.application.repo_replay import grade, screen_commit
from memory_harness.live.domain.repo_replay import (
    history_records,
    is_candidate,
    pilot_tasks,
    screen_row,
    task_problem,
    verdict,
)
from memory_harness.live.infrastructure.repo_checkout import (
    build_base,
    install_dependencies,
    non_merge_commits,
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
        self.assertEqual(grade(base, row)["status"], "failed-tests")

        (base / "src/add.ts").write_text(
            "export const add = (a: number, b: number) => a + b;\n"
        )
        self.assertEqual(
            grade(base, row),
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
        result = grade(base, row)
        self.assertEqual(
            (result["status"], result["tests_edited"]), ("failed-tests", True)
        )


if __name__ == "__main__":
    unittest.main()
