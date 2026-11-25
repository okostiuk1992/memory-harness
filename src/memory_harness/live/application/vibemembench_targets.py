"""Select VibeMemBench targets, check out their bases, and pin their history pull requests."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from memory_harness.live.domain.vibemembench import target_number
from memory_harness.live.domain.vibemembench_selection import (
    HISTORY,
    MANIFEST_KEYS,
    patch_files,
    pull_request_url,
    select,
    selection_note,
)
from memory_harness.live.infrastructure.dataset import read_rows
from memory_harness.live.infrastructure.json_files import read_json
from memory_harness.live.infrastructure.github_history import (
    candidates,
    check_out,
    clone_without_checkout,
    pull,
)


def history_of(
    spec: dict[str, Any], clone: Path, cache: Path
) -> tuple[list[int], bool]:
    """Return the history pull requests of a case and whether GitHub renamed the repository."""
    repo, name = spec["repo"], spec["instance_id"]
    created = datetime.fromisoformat(spec["created_at"] + "+00:00")
    history: list[int] = []
    for number in candidates(
        clone, spec["base_commit"], patch_files(spec["patch"]), target_number(name)
    ):
        pr = pull(repo, number, cache)
        if pr and pr["html_url"] != pull_request_url(repo, number):
            # GitHub reports a renamed repository. The history check needs the name
            # that the dataset uses, so leave this case out.
            return history, True
        if pr and datetime.fromisoformat(pr["merged_at"]) < created:
            history.append(number)
        if len(history) == HISTORY:
            break
    return history, False


def select_vibemembench_targets(
    parquet: Path,
    manifest_path: Path,
    smoke_path: Path,
    work: Path,
    count: int,
    seed: int,
    progress: Callable[[str], None],
) -> int:
    """Write a manifest of up to count cases. Return the number of cases written."""
    rows = read_rows(parquet)
    smoke = read_json(smoke_path)
    cache = work / "pulls"
    cache.mkdir(parents=True, exist_ok=True)

    cases: list[dict[str, Any]] = []
    smoke_ids = {c["instance_id"] for c in smoke["cases"]}
    for spec in select(rows, seed, smoke_ids):
        if len(cases) == count:
            break
        repo, name = spec["repo"], spec["instance_id"]
        clone = work / "repos" / repo.replace("/", "__")
        if not clone.exists():
            clone_without_checkout(repo, clone)

        base = work / "bases" / name
        if not base.exists():
            # A standalone clone, not a worktree. The runner copies the base for each
            # arm, and a copied worktree would share its index and HEAD with the base.
            clone_without_checkout(repo, base)
            check_out(base, spec["base_commit"])

        history, renamed = history_of(spec, clone, cache)
        if renamed:
            progress(f"SKIP {name}: GitHub reports the repository under another name")
            continue
        if len(history) < HISTORY:
            progress(f"SKIP {name}: only {len(history)} merged pull requests")
            continue

        cases.append(
            {
                "instance_id": name,
                "base_commit": spec["base_commit"],
                "history_prs": sorted(history),
            }
        )
        progress(f"{name}: history {sorted(history)}")

    manifest = {key: smoke[key] for key in MANIFEST_KEYS}
    manifest["selection"] = selection_note(seed)
    manifest["cases"] = cases
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return len(cases)
