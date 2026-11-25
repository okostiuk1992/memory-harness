"""Read the text files and the commit subjects of a repository. Never write to it."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "out",
    "target",
    "vendor",
    "coverage",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".turbo",
    ".cache",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".gradle",
    ".terraform",
    "site-packages",
    "storybook-static",
    ".vercel",
    ".output",
    ".nuxt",
    ".svelte-kit",
    "tmp",
    "logs",
    "third_party",
    "external",
    "vendored",
    "generated",
    "__generated__",
    "fixtures",
    "bower_components",
    "Pods",
    "obj",
    "bin",
}
# Files that hold no business names: lock files, minified bundles, media, and snapshots.
SKIP_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "go.sum",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "mix.lock",
    "packages.lock.json",
    "LICENSE",
}
SKIP_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".map",
    ".snap",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".jar",
    ".woff",
    ".woff2",
    ".ttf",
    ".lock",
    ".csv",
    ".tsv",
    ".ipynb",
)
README_NAMES = ("README.md", "README.rst", "README.adoc", "README.txt", "README")
MAX_FILE_BYTES = 1_000_000
# A file is binary when this many first bytes hold a zero byte.
BINARY_PROBE_BYTES = 8192


class RepositoryFile(NamedTuple):
    rel: str
    name: str
    suffix: str
    text: str


def tracked(repo: Path) -> list[str] | None:
    """List the files that git tracks or would track, so ignored and generated files stay out."""
    try:
        out = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None

    return sorted(p for p in out.decode(errors="ignore").split("\0") if p)


def every_file(repo: Path) -> list[str]:
    """List every file outside the skipped folders, for a folder without git."""
    files = []
    for folder, subdirs, names in os.walk(repo):
        subdirs[:] = sorted(
            d for d in subdirs if d not in SKIP_DIRS and not d.startswith(".")
        )
        files += [
            (Path(folder) / n).relative_to(repo).as_posix() for n in sorted(names)
        ]
    return files


def is_text(path: Path) -> bool:
    name = path.name
    if name in SKIP_NAMES or name.lower().endswith(SKIP_SUFFIXES):
        return False
    try:
        with path.open("rb") as handle:
            return b"\0" not in handle.read(BINARY_PROBE_BYTES)
    except OSError:
        return False


def walk(repo: Path, limit: int) -> Iterator[Path]:
    """Yield the text files of the repository: the files git tracks, or every file without git."""
    files = tracked(repo)
    if files is None:
        files = every_file(repo)

    count = 0
    for rel in files:
        parts = rel.split("/")
        if any(p in SKIP_DIRS or p.startswith(".") for p in parts[:-1]):
            continue
        path = repo / rel
        try:
            if (
                not path.is_file()
                or path.stat().st_size > MAX_FILE_BYTES
                or not is_text(path)
            ):
                continue
        except OSError:
            continue
        yield path
        count += 1
        if count >= limit:
            return


def text_files(repo: Path, limit: int) -> Iterator[RepositoryFile]:
    """Yield the text of each file that walk() finds.

    A file that cannot be read counts toward the limit, but this function skips it.
    """
    for path in walk(repo, limit):
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(repo).as_posix()
        yield RepositoryFile(rel, path.name, path.suffix, text)


def readme_text(repo: Path) -> str | None:
    """Return the text of the first top README that exists."""
    for readme in README_NAMES:
        if (repo / readme).is_file():
            return (repo / readme).read_text(errors="ignore")
    return None


def commit_subjects(repo: Path, commits: int) -> list[str]:
    """Return the latest commit subjects without merges. Zero commits skips git."""
    if not commits:
        return []
    try:
        return subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "log",
                "--no-merges",
                "--format=%s",
                "-n",
                str(commits),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return []
