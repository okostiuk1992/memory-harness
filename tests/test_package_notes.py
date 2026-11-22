import json
import sys
import tempfile
import unittest
from pathlib import Path

from test_notes import commit, git

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import package_notes  # noqa: E402

# A stand-in for the package script: the notes of the harness, with one (root) area.
FAKE = """
import argparse, json, subprocess
p = argparse.ArgumentParser()
p.add_argument("--json", action="store_true")
for name in ("--repo", "--task", "--limit", "--bytes"):
    p.add_argument(name)
a = p.parse_args()
log = subprocess.check_output(
    ["git", "-C", a.repo, "log", "--first-parent", "-n" + a.limit, "--name-only",
     "--format=%x1e%h%x1f%s"], text=True)
changes, by_area = [], {}
for block in log.split("\\x1e")[1:]:
    head, *files = [x for x in block.splitlines() if x]
    ref, title = head.split("\\x1f")
    changes.append({"ref": "commit " + ref, "title": title, "files": files})
    for area in sorted({f.split("/")[0] if "/" in f else "(root)" for f in files}):
        by_area.setdefault(area, []).append(f"{title} (commit {ref})")
lines = ["- " + k + ": " + "; ".join(v) for k, v in sorted(by_area.items())]
kept = [line for line in lines if len(line) < int(a.bytes)]
print(json.dumps({"notes": "\\n".join(kept), "changes": changes}))
"""


class PackageNotesTests(unittest.TestCase):
    def test_root_files_share_one_area_and_the_commits_match(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            git(root, "init", "-q")
            commit(root, "README.md", "Explain the setup")
            commit(root, "src/app.py", "Fix the rounding")
            both = root / "Makefile"
            both.write_text("x\n")
            (root / "setup.py").write_text("x\n")
            git(root, "add", "Makefile", "setup.py")
            git(root, "commit", "-q", "-m", "Pin the build tools")
            script = root / "fake.py"
            script.write_text(FAKE)

            row = package_notes.compare(script, root, "Fix the rounding in app.py")

        self.assertTrue(row["text_differs"])
        self.assertFalse(row["commits_differ"])
        # The harness shows one line per top file. The package joins them in (root).
        self.assertEqual(row["harness"]["lines"], 4)
        self.assertEqual(row["package"]["lines"], 2)
        self.assertEqual(row["package"]["mentions"], 3)
        # The history has 3 commits, so 8 commits cannot fit.
        self.assertFalse(row["package_8"]["fits"])
        summary = package_notes.summarize([{"case": "c", **row}], "abc", "v0.3.0")
        self.assertEqual((summary["text_differs"], summary["commits_differ"]), (1, 0))
        self.assertEqual(summary["measures"]["package"]["lines"]["max"], 2)
        json.dumps(summary)

    def test_the_package_arms_read_a_clean_tagged_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / "package"
            script = package / package_notes.SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text(FAKE)
            installer = package / "src/git_notes_memory/cli.py"
            (installer.parent / "__init__.py").write_text("")
            # The fake installer copies the skill folder into $CODEX_HOME/skills.
            installer.write_text(
                "import os, shutil, sys\n"
                "from pathlib import Path\n"
                "assert sys.argv[1:] == ['install', '--global', '--agent', 'codex',"
                " '--skill', 'project-notes']\n"
                "skill = Path(__file__).parent / 'skills/project-notes'\n"
                "shutil.copytree(skill, Path(os.environ['CODEX_HOME']) / 'skills/project-notes')\n"
            )
            (script.parent.parent / "SKILL.md").write_text("Run the notes script.\n")
            git(package, "init", "-q")
            git(package, "add", ".")
            git(package, "commit", "-q", "-m", "Add the package")
            git(package, "tag", "v0.3.0")

            found = package_notes.checkout(package)
            skill = package_notes.install_skill(package, Path(folder) / "home")
            records = package_notes.package_records(package, package, "", 8)
            (package / "extra.txt").write_text("x\n")
            with self.assertRaises(ValueError):
                package_notes.checkout(package)

        self.assertEqual(found["tag"], "v0.3.0")
        self.assertEqual(len(found["commit"]), 40)
        self.assertEqual(skill.name, "project-notes")
        self.assertEqual(len(records["commits"]), 1)
        # The records leave out the "- " that the benchmark context adds again.
        self.assertEqual(
            records["records"],
            [r for r in records["records"] if not r.startswith("- ")],
        )
        self.assertEqual(len(records["records"]), 1)

    def test_output_without_notes_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "bad.py"
            script.write_text("print('{}')\n")
            with self.assertRaises(ValueError):
                package_notes.package_notes(script, Path(folder), "", 4, 2048)


if __name__ == "__main__":
    unittest.main()
