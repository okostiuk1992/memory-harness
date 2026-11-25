"""Prepare the pinned VibeMemBench cases: their dataset rows and verified histories."""

from pathlib import Path
from typing import Any

from memory_harness.live.domain.vibemembench import history_records
from memory_harness.live.infrastructure.dataset import (
    fetch_pull,
    read_cached_pull,
    read_specs,
    require_pyarrow,
)
from memory_harness.shared.files import file_sha256, read_json, replace_json


def prepare_vibemembench_cases(
    parquet: Path, destination: Path, cached_pulls: Path | None, manifest_path: Path
) -> None:
    """Write one file per pinned case with its dataset row and its history records."""
    # The original command imported PyArrow first, so a missing PyArrow fails before
    # the parquet checksum reads the whole file.
    require_pyarrow()
    manifest = read_json(manifest_path)
    if file_sha256(parquet) != manifest["parquet_sha256"]:
        raise ValueError("The parquet checksum differs from the pinned dataset.")

    pins = {pin["instance_id"]: pin for pin in manifest["cases"]}
    specs = {row["instance_id"]: row for row in read_specs(parquet, list(pins))}
    if specs.keys() != pins.keys():
        raise ValueError("The dataset is missing a pinned case.")

    destination.mkdir(parents=True, exist_ok=True)
    for name, pin in pins.items():
        spec = specs[name]
        if spec["base_commit"] != pin["base_commit"]:
            raise ValueError(f"The base commit differs from the manifest. {name}")
        repo = spec["repo"]
        history: dict[str, Any] = {}
        for number in pin["history_prs"]:
            if cached_pulls is None:
                pr = fetch_pull(repo, number)
            else:
                pr = read_cached_pull(cached_pulls, repo, number)
            history[str(number)] = pr

        records = history_records(pin, spec, history)
        replace_json(destination / f"{name}.json", {"spec": spec, "history": records})
