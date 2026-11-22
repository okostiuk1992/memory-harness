import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_skills import cli

SRC = Path(cli.__file__).resolve().parents[1]


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.repo = self.base / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        # Fake user folders, so the test never writes to the real ones.
        self.env = {
            **os.environ,
            "HOME": str(self.base / "home"),
            "CODEX_HOME": str(self.base / "home/.codex"),
            "CLAUDE_CONFIG_DIR": str(self.base / "home/.claude"),
            "PYTHONPATH": str(SRC),
        }

    def run_cli(
        self, *args: str, path: str | None = None
    ) -> subprocess.CompletedProcess:
        env = dict(self.env)
        if path is not None:
            env["PATH"] = path
        return subprocess.run(
            [sys.executable, "-m", "agent_skills.cli", "--repo", str(self.repo), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_project_install_copies_whole_skill_folders_for_both_agents(self):
        run = self.run_cli("install")
        self.assertEqual(run.returncode, 0, run.stderr)
        results = json.loads(run.stdout)["results"]
        self.assertEqual(len(results), 6)
        for folder in (".agents", ".claude"):
            skills = self.repo / folder / "skills"
            self.assertEqual(
                sorted(p.name for p in skills.iterdir()),
                ["asd-ste100", "project-commits", "project-notes"],
            )
            lint = skills / "asd-ste100/scripts/ste-lint.py"
            self.assertTrue(lint.is_file())
            self.assertTrue((skills / "asd-ste100/LICENSE").is_file())
            self.assertTrue(
                cli.same_tree(cli.packaged("asd-ste100"), skills / "asd-ste100")
            )
        again = json.loads(self.run_cli("install").stdout)["results"]
        self.assertEqual({v["status"] for v in again.values()}, {"already installed"})

    def test_the_commit_skill_installs_the_skill_that_it_requires(self):
        run = self.run_cli("install", "--agent", "claude", "--skill", "project-commits")
        results = json.loads(run.stdout)["results"]
        self.assertEqual(
            sorted(results), ["claude:asd-ste100", "claude:project-commits"]
        )
        self.assertFalse((self.repo / ".claude/skills/project-notes").exists())

    def test_a_changed_skill_needs_force_and_a_refusal_changes_nothing(self):
        self.run_cli("install", "--agent", "codex")
        rules = self.repo / ".agents/skills/asd-ste100/references/writing-rules.md"
        rules.write_text("My own rules.\n")
        (self.repo / ".agents/skills/project-notes").rename(self.base / "moved")
        refused = self.run_cli("install", "--agent", "codex")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("differs from the packaged skill", refused.stderr)
        self.assertEqual(rules.read_text(), "My own rules.\n")
        # The check runs before the first change, so the missing skill stays missing.
        self.assertFalse((self.repo / ".agents/skills/project-notes").exists())
        self.assertEqual(self.run_cli("uninstall", "--agent", "codex").returncode, 1)
        self.assertTrue(rules.exists())
        self.assertEqual(
            self.run_cli("install", "--agent", "codex", "--force").returncode, 0
        )
        self.assertNotEqual(rules.read_text(), "My own rules.\n")

    def test_a_linked_skill_folder_is_never_changed(self):
        other = self.base / "upstream/asd-ste100"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("Upstream skill.\n")
        skills = self.base / "home/.claude/skills"
        skills.mkdir(parents=True)
        (skills / "asd-ste100").symlink_to(other)
        run = self.run_cli("install", "--global", "--agent", "claude", "--force")
        self.assertEqual(run.returncode, 1)
        self.assertIn("is a link to another folder", run.stderr)
        self.assertEqual((other / "SKILL.md").read_text(), "Upstream skill.\n")

    def test_global_install_and_uninstall_use_the_user_folders(self):
        self.run_cli("install", "--global", "--agent", "codex", "--skill", "asd-ste100")
        skills = self.base / "home/.codex/skills"
        self.assertEqual(sorted(p.name for p in skills.iterdir()), ["asd-ste100"])
        removed = json.loads(
            self.run_cli("uninstall", "--global", "--agent", "codex").stdout
        )
        self.assertEqual(removed["results"]["codex:asd-ste100"]["status"], "removed")
        self.assertEqual(
            removed["results"]["codex:project-notes"]["status"], "not installed"
        )
        self.assertEqual(list(skills.iterdir()), [])

    def test_install_warns_when_a_required_command_is_not_on_path(self):
        # Keep git, which the project install needs, and leave out agent-skills.
        git = Path(subprocess.check_output(["which", "git"], text=True).strip()).parent
        run = self.run_cli("install", "--skill", "project-notes", path=str(git))
        self.assertEqual(run.returncode, 0, run.stderr)
        warnings = json.loads(run.stdout)["warnings"]
        self.assertTrue(
            any(w.startswith("agent-skills is not on PATH") for w in warnings)
        )
        self.assertIn("warning: agent-skills is not on PATH", run.stderr)

    def test_invalid_input_is_an_error(self):
        outside = subprocess.run(
            [
                sys.executable,
                "-m",
                "agent_skills.cli",
                "--repo",
                str(self.base),
                "install",
            ],
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(outside.returncode, 1)
        self.assertIn("agent-skills:", outside.stderr)
        self.assertEqual(self.run_cli("install", "--global", "--project").returncode, 2)
        self.assertEqual(self.run_cli("install", "--skill", "other").returncode, 2)

    def test_the_commit_example_follows_the_conventional_rules(self):
        text = (cli.packaged("project-commits") / "SKILL.md").read_text()
        example = re.search(r"for example `([^`]+)`", text)[1]
        header = re.fullmatch(
            r"(?P<type>[a-z]+)(\((?P<scope>[a-z0-9-]+)\))?!?: (?P<subject>.+)", example
        )
        self.assertIsNotNone(header)
        self.assertIn(
            header["type"], re.findall(r"`([a-z]+)`", text.split("\n- Scope")[0])
        )
        self.assertTrue(header["subject"][0].islower())
        self.assertFalse(header["subject"].endswith("."))
        self.assertLessEqual(len(example), 72)

    def test_the_bundled_linter_passes_its_selftest(self):
        lint = cli.packaged("asd-ste100") / "scripts/ste-lint.py"
        run = subprocess.run(
            [sys.executable, str(lint), "--selftest"], capture_output=True, text=True
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("selftest OK", run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
