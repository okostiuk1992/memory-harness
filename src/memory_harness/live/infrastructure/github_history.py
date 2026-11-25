"""Clone VibeMemBench repositories and read their pull request history through gh."""

import json
import subprocess
from pathlib import Path
from typing import Any

from memory_harness.live.domain.vibemembench_selection import pull_request_number
from memory_harness.live.infrastructure.dataset import cached_pull_path

PULL_FIELDS = ("number", "title", "html_url", "merged_at", "merge_commit_sha")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout


def gh(path: str) -> Any:
    return json.loads(
        subprocess.run(
            ["gh", "api", "--paginate", "--slurp", path],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )


def clone_without_checkout(repo: str, destination: Path) -> None:
    git(
        "clone",
        "-q",
        "--filter=blob:none",
        "--no-checkout",
        f"https://github.com/{repo}.git",
        str(destination),
    )


def check_out(clone: Path, commit: str) -> None:
    git("-C", str(clone), "checkout", "-q", "--detach", commit)


def candidates(clone: Path, base: str, files: list[str], target: int) -> list[int]:
    """Return pull request numbers from the history before base, newest first."""
    found: list[int] = []
    for paths in (files, []):
        log = git("-C", str(clone), "log", "--format=%s", base, "--", *paths)
        for subject in log.splitlines():
            number = pull_request_number(subject)
            if number is not None and number < target and number not in found:
                found.append(number)
    return found


def pull(repo: str, number: int, cache: Path) -> dict[str, Any] | None:
    """Fetch and cache one pull request. Return None if it was not merged."""
    path = cached_pull_path(cache, repo, number)
    if path.exists():
        cached: dict[str, Any] = json.loads(path.read_text())
        return cached

    try:
        (pr,) = gh(f"repos/{repo}/pulls/{number}")
    except subprocess.CalledProcessError as exc:
        # A commit subject can cite an issue number. GitHub then has no such pull request.
        if "HTTP 404" in exc.stderr:
            return None
        raise

    if not pr.get("merged_at") or not pr.get("merge_commit_sha"):
        return None

    pages = gh(f"repos/{repo}/pulls/{number}/files?per_page=100")
    value = {key: pr[key] for key in PULL_FIELDS}
    value["files"] = [item["filename"] for page in pages for item in page]
    path.write_text(json.dumps(value, indent=2) + "\n")
    return value
