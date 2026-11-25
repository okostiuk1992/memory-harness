"""Create the Git repository and the worktree of the readiness check."""

import json
import subprocess
from pathlib import Path
from typing import Any

FIXTURE_AUTHOR = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid")


def run_git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def create_readiness_repository(
    path: Path, domains: dict[str, Any], files: dict[str, str], message: str
) -> None:
    path.mkdir(parents=True)
    run_git(path, "init", "-q")
    (path / ".memory").mkdir()
    (path / ".memory/domains.json").write_text(json.dumps(domains))
    for name, text in files.items():
        (path / name).write_text(text)
    run_git(path, "add", ".")
    run_git(path, *FIXTURE_AUTHOR, "commit", "-qm", message)


def add_readiness_worktree(repo: Path, path: Path) -> None:
    run_git(repo, "worktree", "add", "--detach", str(path), "HEAD")


def write_readiness_report(path: Path, report: dict[str, Any]) -> None:
    path.write_text(json.dumps(report, indent=2))
