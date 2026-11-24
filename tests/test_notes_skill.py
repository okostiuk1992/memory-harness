import unittest
from importlib import resources
from pathlib import Path


class NotesSkillTests(unittest.TestCase):
    def test_the_benchmark_skill_matches_the_packaged_skill(self):
        # Until Phase 9 ends, the benchmark reads skills/project-notes. Keep it equal
        # to the skill that pebbletrail installs.
        old = Path(__file__).resolve().parents[1] / "skills/project-notes/SKILL.md"
        packaged = resources.files("project_memory") / "skills/project-notes/SKILL.md"
        self.assertEqual(old.read_text(), packaged.read_text())


if __name__ == "__main__":
    unittest.main()
