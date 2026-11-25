"""Record the configurations of screen reports and live comparisons in the ledger."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from memory_harness.reporting.domain.leaderboard import (
    index_entries,
    live_entries,
    merge,
    policy_entries,
    qualifier_entries,
    retrieval_entries,
)
from memory_harness.reporting.infrastructure.ledger_file import (
    load_ledger,
    save_ledger,
)
from memory_harness.reporting.infrastructure.result_files import read_json_object
from memory_harness.reporting.infrastructure.run_provenance import (
    harness_commit,
    utc_stamp,
)


def record_leaderboard_entries(
    retrieval: Sequence[Path],
    qualifier: Sequence[Path],
    live: Sequence[Path],
    index: Sequence[Path],
    policy: Sequence[Path],
) -> tuple[int, int]:
    """Merge each report into the ledger and save it. Return the new and total entries."""
    ledger = load_ledger()
    run_commit = harness_commit()

    added = 0
    retrieval_by_fixture: dict[str, dict[str, Any]] = {}
    for path in retrieval:
        report = read_json_object(path)
        retrieval_by_fixture[report["protocol"]["fixture_sha256"]] = report
        added += merge(ledger, retrieval_entries(report), run_commit, utc_stamp())
    for path in qualifier:
        report = read_json_object(path)
        linked = retrieval_by_fixture.get(report["protocol"]["fixture_sha256"])
        entries = qualifier_entries(report, linked)
        added += merge(ledger, entries, run_commit, utc_stamp())
    for path in live:
        entries = live_entries(read_json_object(path), str(path.parent.name))
        added += merge(ledger, entries, run_commit, utc_stamp())
    for path in index:
        entries = index_entries(read_json_object(path))
        added += merge(ledger, entries, run_commit, utc_stamp())
    for path in policy:
        entries = policy_entries(read_json_object(path))
        added += merge(ledger, entries, run_commit, utc_stamp())

    save_ledger(ledger)
    return added, len(ledger["entries"])
