"""Compare groups of repeated runs with bootstrap confidence intervals."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.bootstrap import compare_groups
from memory_harness.shared.files import write_json
from memory_harness.reporting.infrastructure.trial_rows import load_rows

DEFAULT_SAMPLES = 10000
DEFAULT_SEED = 0


def compare_trial_groups(
    groups: Mapping[str, Sequence[Path]],
    baseline: str | None = None,
    samples: int = DEFAULT_SAMPLES,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Load the trials of each group from its reports and compare the groups."""
    trials = {
        name: [t for path in paths for t in load_rows(path)]
        for name, paths in groups.items()
    }
    return compare_groups(trials, baseline, samples, seed)


def write_trial_comparison(
    output: Path,
    groups: Mapping[str, Sequence[Path]],
    baseline: str | None,
    samples: int,
    seed: int,
) -> dict[str, Any]:
    """Compare the groups and write the comparison to output."""
    report = compare_trial_groups(groups, baseline, samples, seed)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    return report
