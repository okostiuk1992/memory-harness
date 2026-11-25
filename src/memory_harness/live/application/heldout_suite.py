"""Run one held-out suite: new tasks that share a store of competing rules."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from memory_harness.live.domain import heldout_suites
from memory_harness.live.domain.followup_suites import CONTRACT_TASK
from memory_harness.live.domain.heldout_suites import (
    CONTRACT_EVIDENCE,
    CONTRACT_PROMPT,
    CONTRACT_VERDICT,
    DEFAULT_SUITE,
    INITIAL_COMMIT,
    LEGACY_SOURCE,
    ORACLE_PROOF,
    REPOSITORY_FOLDER,
    domain_catalog,
    heldout_suite,
    oracle_source,
    uncached_input,
)
from memory_harness.live.infrastructure.codex_tasks import (
    MODE,
    MODEL,
    RunTask,
    installed_codex_version,
    task,
)
from memory_harness.live.infrastructure.fixture_store import (
    FixtureStore,
    add_worktree,
    context_text,
    create_fixture_repository,
    oracle_passes,
    source_sha256,
    use_memory_state,
)
from memory_harness.shared.files import file_sha256, module_sha256


def run_heldout_suite(
    root: Path,
    suite: str = DEFAULT_SUITE,
    *,
    progress: Callable[[str], None],
    run_task: RunTask = task,
    codex_version: Callable[[], str] = installed_codex_version,
    check_oracle: Callable[[Path, str], bool] = oracle_passes,
) -> None:
    """Run every case of the suite and write root/report.json after each case."""
    rules, cases, checks, module = heldout_suite(suite)

    root.mkdir(parents=True, exist_ok=False)
    repo = root / REPOSITORY_FOLDER
    use_memory_state(root / "state")
    create_fixture_repository(
        repo, domain_catalog(rules), {module: LEGACY_SOURCE}, INITIAL_COMMIT
    )

    db = FixtureStore(repo)
    db.start(CONTRACT_TASK, CONTRACT_PROMPT)
    ids = [
        db.add_verified_rule(
            CONTRACT_TASK,
            rule.scope,
            rule.text,
            CONTRACT_EVIDENCE,
            CONTRACT_VERDICT,
            rule.example,
        )
        for rule in rules
    ]

    rows: list[dict[str, Any]] = []
    manifest = {
        "model": MODEL,
        "suite": suite,
        "mode": MODE,
        "codex": codex_version(),
        "source_sha256": source_sha256(),
        "fixture_sha256": module_sha256(heldout_suites),
        "active_rules": len(ids),
        "cases": rows,
    }

    for key, prompt, indices in cases:
        path = root / key
        add_worktree(repo, path)
        trace = root / (key + ".jsonl")
        r = run_task(path, prompt, key, trace=trace)
        call, expected = checks[key]
        passed = check_oracle(path, oracle_source(module, call, expected))

        usage = r["usage"]
        cost = uncached_input(usage)
        db.record_outcome(key, passed, ORACLE_PROOF, cost)
        events = db.events(key)
        initial_context = context_text(events[0])

        rows.append(
            {
                "task": key,
                "passed": passed,
                "expected_ids": [ids[i] for i in indices],
                "initial_ids": r["recalled"],
                "initial_context_bytes": len(initial_context.encode()),
                "initial_context_chars": len(initial_context),
                "recall_calls_after_start": len(events) - 1,
                "labels": r["labels"],
                "usage": usage,
                "uncached_input_tokens": cost,
                "seconds": r["seconds"],
                "trace_sha256": file_sha256(trace),
            }
        )
        (root / "report.json").write_text(json.dumps(manifest, indent=2))
        progress(f"{MODE} {key} {passed} {cost}")
