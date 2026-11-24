"""Test helpers for the benchmark tests.

The product tests moved to pebbletrail. These helpers are copies of
ProjectFixture from its tests/test_store.py and of git and commit from its
tests/test_notes.py.
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_memory.store import Store


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        },
    )


def commit(root: Path, path: str, message: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(file.read_text() + "x\n" if file.exists() else "x\n")
    git(root, "add", path)
    git(root, "commit", "-q", "-m", message)


class ProjectFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.repo("main")
        cp = self.root / ".memory/domains.json"
        cp.parent.mkdir()
        cp.write_text(
            json.dumps(
                {
                    "version": 1,
                    "domains": [
                        {"id": "b", "name": "Billing"},
                        {
                            "id": "r",
                            "parent": "b",
                            "name": "Refunds",
                            "aliases": ["refund"],
                        },
                        {"id": "s", "name": "Shipping"},
                    ],
                }
            )
        )
        env = patch.dict(
            os.environ,
            {
                "MEMORY_STATE": str(self.base / "state"),
                "MEMORY_SOCKET": str(self.base / "missing.sock"),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.s = Store(self.root)
        self.s.start("old", "refund", mode="fixed")
        self.s.start("new", "refund", mode="domain", scopes=["r"])

    def repo(self, name):
        root = self.base / name
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        return root

    def record(self, text, scope):
        mid = self.s.submit("old", text, "Evidence for this record.", [scope])["id"]
        self.s.edit(mid, "verify", "Confirmed by maintainer.")
        return mid
