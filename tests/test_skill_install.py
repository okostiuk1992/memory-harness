import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib import resources
from pathlib import Path

PACKAGED = (
    resources.files("project_memory") / "skills" / "project-notes" / "SKILL.md"
).read_text()


class SkillInstallTests(unittest.TestCase):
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
        }

    def cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "project_memory.cli",
                "--project",
                str(self.repo),
                "skill",
                *args,
            ],
            capture_output=True,
            text=True,
            env=self.env,
            check=check,
        )

    def test_project_install_writes_both_agents_and_repeats_cleanly(self):
        result = json.loads(self.cli("install").stdout)
        codex = self.repo / ".agents/skills/project-notes/SKILL.md"
        claude = self.repo / ".claude/skills/project-notes/SKILL.md"
        self.assertEqual(codex.read_text(), PACKAGED)
        self.assertEqual(claude.read_text(), PACKAGED)
        self.assertEqual({v["status"] for v in result.values()}, {"installed"})
        again = json.loads(self.cli("install").stdout)
        self.assertEqual({v["status"] for v in again.values()}, {"already installed"})

    def test_a_changed_skill_needs_force(self):
        self.cli("install", "--agent", "claude")
        target = self.repo / ".claude/skills/project-notes/SKILL.md"
        target.write_text("My own notes skill.\n")
        refused = self.cli("install", "--agent", "claude", check=False)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("differs from the packaged skill", refused.stderr)
        self.assertEqual(target.read_text(), "My own notes skill.\n")
        removal = self.cli("uninstall", "--agent", "claude", check=False)
        self.assertEqual(removal.returncode, 1)
        self.assertTrue(target.exists())
        self.cli("install", "--agent", "claude", "--force")
        self.assertEqual(target.read_text(), PACKAGED)

    def test_global_install_uses_the_user_folders_and_uninstall_cleans_up(self):
        self.cli("install", "--global", "--agent", "codex")
        target = self.base / "home/.codex/skills/project-notes/SKILL.md"
        self.assertEqual(target.read_text(), PACKAGED)
        self.assertFalse((self.base / "home/.claude").exists())
        result = json.loads(
            self.cli("uninstall", "--global", "--agent", "codex").stdout
        )
        self.assertEqual(result["codex"]["status"], "removed")
        self.assertFalse(target.parent.exists())
        self.assertTrue((self.base / "home/.codex/skills").exists())
        again = json.loads(self.cli("uninstall", "--global", "--agent", "codex").stdout)
        self.assertEqual(again["codex"]["status"], "not installed")

    def test_a_project_install_outside_a_repository_is_an_error(self):
        outside = subprocess.run(
            [
                sys.executable,
                "-m",
                "project_memory.cli",
                "--project",
                str(self.base),
                "skill",
                "install",
            ],
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(outside.returncode, 1)
        self.assertIn("project-memory skill:", outside.stderr)
        bad = self.cli("install", "--global", "--project", check=False)
        self.assertEqual(bad.returncode, 2)

    def test_the_benchmark_skill_matches_the_packaged_skill(self):
        # Until Phase 9 ends, the benchmark reads skills/project-notes. Keep the copies equal.
        root = Path(__file__).resolve().parents[1]
        old = root / "skills/project-notes/SKILL.md"
        if old.exists():
            self.assertEqual(old.read_text(), PACKAGED)


if __name__ == "__main__":
    unittest.main()
