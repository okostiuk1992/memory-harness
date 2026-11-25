"""Rules that select VibeMemBench targets and the pull requests of their history.

The selection keeps Python cases and takes one case from each repository. It keeps the
smoke cases and fills the rest with a seeded sample. The history is the four latest pull
requests merged before the base commit that changed a file of the gold patch. When fewer
than four exist, the latest merged pull requests fill the rest.
"""

import random
import re
from typing import Any

HISTORY = 4
PR_NUMBER = re.compile(r"(?:\(#(\d+)\)\s*$|^Merge pull request #(\d+))")
MANIFEST_KEYS = ("dataset", "revision", "split", "parquet_sha256")


def select(
    rows: list[dict[str, Any]], seed: int, smoke: set[str]
) -> list[dict[str, Any]]:
    """Return one Python case per repository: the smoke cases, then a seeded order."""
    by_repo: dict[str, list[dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda r: r["instance_id"]):
        if row["language"] == "python":
            by_repo.setdefault(row["repo"], []).append(row)
    rng = random.Random(seed)
    chosen = []
    for repo, cases in sorted(by_repo.items()):
        pinned = [c for c in cases if c["instance_id"] in smoke]
        chosen.append(pinned[0] if pinned else rng.choice(cases))
    first = [c for c in chosen if c["instance_id"] in smoke]
    rest = [c for c in chosen if c["instance_id"] not in smoke]
    rng.shuffle(rest)
    return first + rest


def patch_files(patch: str) -> list[str]:
    return sorted(set(re.findall(r"^diff --git a/(\S+) b/", patch, re.M)))


def pull_request_number(subject: str) -> int | None:
    """Return the pull request number that a commit subject cites, if any."""
    match = PR_NUMBER.search(subject)
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def pull_request_url(repo: str, number: int) -> str:
    return f"https://github.com/{repo}/pull/{number}"


def selection_note(seed: int) -> str:
    return (
        f"Python cases, one per repository, the smoke cases first, then seed {seed}. "
        f"History: the {HISTORY} latest pull requests merged before the base commit that "
        "changed a gold-patch file, then the latest merged pull requests."
    )
