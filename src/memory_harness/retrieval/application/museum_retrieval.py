"""Check retrieval on the museum contracts without Codex and without training the policy.

The check runs the frozen configuration without the worker, so the vector fallback never
runs and the result does not depend on the embedder.
"""

import tempfile
from pathlib import Path
from typing import Any

from memory_harness.live.infrastructure.fixture_store import file_sha256, source_sha256
from memory_harness.retrieval.domain import museum_fixture
from memory_harness.retrieval.domain.museum_fixture import (
    CASES,
    CONTRACT_EVIDENCE,
    OWNER_PROMPT,
    OWNER_TASK,
    OWNER_VERDICT,
    RULE_KIND,
    RULES,
    SUPERSEDED,
    case_row,
    museum_catalog,
)
from memory_harness.retrieval.infrastructure.museum_store import (
    MODE,
    SOURCE_MODULES,
    MuseumStore,
    context_bytes,
)
from memory_harness.retrieval.infrastructure.result_files import write_json
from memory_harness.shared.environment import environment

# A socket path where no worker listens, so the vector fallback cannot run.
NO_WORKER_SOCKET = "no-worker.sock"


def evaluate_museum_cases(folder: Path) -> list[dict[str, Any]]:
    """Seed the rules in a new store under folder and score each case."""
    db = MuseumStore(folder, museum_catalog())
    try:
        db.start(OWNER_TASK, OWNER_PROMPT)
        for index, (scope, claim, example) in enumerate(RULES, 1):
            mid = db.add_verified_rule(
                OWNER_TASK,
                scope,
                claim,
                CONTRACT_EVIDENCE,
                OWNER_VERDICT,
                RULE_KIND,
                example,
                SUPERSEDED.get(index),
            )
            assert mid == index

        rows = []
        for name, queries, expected in CASES:
            labels = db.start(name, queries[0])
            events = [db.recall(name, query, str(i)) for i, query in enumerate(queries)]
            ids = [r["id"] for r in events[-1]["records"]]
            rows.append(case_row(name, expected, ids, labels, context_bytes(events[0])))
        return rows
    finally:
        db.close()


def run_museum_retrieval_check(output: Path) -> dict[str, int]:
    """Write the report to output. Return the exact cases per mode."""
    with tempfile.TemporaryDirectory() as folder:
        with environment({"MEMORY_SOCKET": str(Path(folder) / NO_WORKER_SOCKET)}):
            runs = {MODE: evaluate_museum_cases(Path(folder))}

    report = {
        "fixture_sha256": file_sha256(Path(museum_fixture.__file__)),
        "source_sha256": source_sha256(SOURCE_MODULES),
        "runs": runs,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    return {mode: sum(row["exact"] for row in rows) for mode, rows in runs.items()}
