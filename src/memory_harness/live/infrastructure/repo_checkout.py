"""Read commits and trees of a local repository, and build task bases from them.

The replay reads the repository only with git log, git archive, and git show. It
does not change the repository or its Git metadata.
"""

import hashlib
import io
import shutil
import subprocess
import tarfile
from pathlib import Path

from memory_harness.live.domain.repo_replay import Commit

# Unit separators keep commit messages apart in one git log call.
FIELD = "\x1f"
RECORD = "\x1e"
# Agent hooks of the repository would run a second memory system in the workspace.
REMOVED_FROM_BASE = (".codex", ".memory", ".claude")
BASE_AUTHOR = ("-c", "user.name=replay", "-c", "user.email=replay@localhost")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def file_at(repo: Path, rev: str, path: str) -> bytes | None:
    """Return the file at a revision, or None when the revision does not hold it."""
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{rev}:{path}"], capture_output=True
    )
    return proc.stdout if proc.returncode == 0 else None


def non_merge_commits(repo: Path) -> list[Commit]:
    """Return the non-merge commits of HEAD, newest first, with their changed files."""
    log = git(
        repo,
        "log",
        "--no-merges",
        f"--format={RECORD}%H{FIELD}%cs{FIELD}%s{FIELD}%b{FIELD}",
        "--name-only",
    )
    commits: list[Commit] = []
    for block in log.split(RECORD)[1:]:
        sha, date, subject, body, files = block.split(FIELD)
        commits.append(
            {
                "sha": sha,
                "date": date,
                "subject": subject,
                "body": body.strip(),
                "files": [line for line in files.splitlines() if line],
            }
        )
    return commits


def export_tree(repo: Path, rev: str, destination: Path) -> None:
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", rev], capture_output=True, check=True
    ).stdout
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(destination, filter="data")


def overlay(repo: Path, rev: str, paths: list[str], tree: Path) -> None:
    """Write the files of a revision into a tree. A file that the revision lacks goes."""
    for path in paths:
        target = tree / path
        data = file_at(repo, rev, path)
        if data is None:
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def commit_diff(repo: Path, commit: str, paths: list[str]) -> str:
    return git(repo, "diff", f"{commit}^", commit, "--", *paths)


def lockfile_sha256(repo: Path, rev: str) -> str:
    return hashlib.sha256(file_at(repo, rev, "package-lock.json") or b"").hexdigest()


def install_dependencies(repo: Path, rev: str, cache: Path) -> Path:
    """Return node_modules for the lockfile of a revision. Install it once per lockfile."""
    folder = cache / lockfile_sha256(repo, rev)
    modules = folder / "node_modules"
    # The folder exists only after a complete install, because the install renames it.
    if folder.is_dir():
        return modules
    staging = cache / f"{folder.name}.partial"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for name in ("package.json", "package-lock.json"):
        data = file_at(repo, rev, name)
        if data is None:
            raise ValueError(f"{rev} has no {name}.")
        (staging / name).write_bytes(data)
    subprocess.run(
        ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
        cwd=staging,
        capture_output=True,
        check=True,
    )
    # A lockfile without packages installs no folder. Tests still need the link target.
    (staging / "node_modules").mkdir(exist_ok=True)
    staging.rename(folder)
    return modules


def build_base(
    repo: Path, commit: str, shown_tests: list[str], modules: Path, base: Path
) -> None:
    """Write the parent tree with the shown test files as a one-commit repository."""
    export_tree(repo, f"{commit}^", base)
    overlay(repo, commit, shown_tests, base)
    for name in REMOVED_FROM_BASE:
        shutil.rmtree(base / name, ignore_errors=True)
    (base / "node_modules").symlink_to(modules)
    git(base, "init", "-q")
    git(base, "add", "-A")
    git(base, *BASE_AUTHOR, "commit", "-q", "-m", "base")
