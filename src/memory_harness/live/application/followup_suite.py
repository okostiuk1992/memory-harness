"""Run one follow-up suite: seed the rules, run each case in a fresh worktree, and score it."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from memory_harness.live.domain import followup_suites
from memory_harness.live.domain.followup_suites import (
    ADAPTER_FILE,
    ADAPTER_SOURCE,
    CONTRACT_EVIDENCE,
    CONTRACT_FILE,
    CONTRACT_PROMPT,
    CONTRACT_TASK,
    CONTRACT_VERDICT,
    INITIAL_COMMIT,
    ORACLE_PROOF,
    REPOSITORY_FOLDER,
    RETIRED_RULE_INDEX,
    REVISION_CASE,
    Rule,
    domain_catalog,
    followup_suite,
    oracle_source,
)
from memory_harness.live.infrastructure.codex_tasks import (
    MODE,
    MODEL,
    RunTask,
    installed_codex_version,
    task,
    uncached_tokens,
)
from memory_harness.live.infrastructure.fixture_store import (
    FixtureStore,
    add_worktree,
    create_fixture_repository,
    oracle_passes,
    source_sha256,
    use_memory_state,
)
from memory_harness.shared.files import file_sha256, module_sha256


def run_followup_suite(
    root: Path,
    suite: str,
    *,
    progress: Callable[[str], None],
    run_task: RunTask = task,
    codex_version: Callable[[], str] = installed_codex_version,
    check_oracle: Callable[[Path, str], bool] = oracle_passes,
) -> None:
    """Run every case of the suite and write root/report.json after each case."""
    rules, cases, replacement = followup_suite(suite)

    root.mkdir(parents=True, exist_ok=False)
    repo = root / REPOSITORY_FOLDER
    use_memory_state(root / "state")
    create_fixture_repository(
        repo, domain_catalog(rules), {ADAPTER_FILE: ADAPTER_SOURCE}, INITIAL_COMMIT
    )

    db = FixtureStore(repo)
    db.start(CONTRACT_TASK, CONTRACT_PROMPT)

    def verified(rule: Rule, replaces: int | None = None) -> int:
        return db.add_verified_rule(
            CONTRACT_TASK,
            rule.scope,
            rule.text,
            CONTRACT_EVIDENCE,
            CONTRACT_VERDICT,
            rule.example,
            replaces=replaces,
        )

    ids = [verified(rule) for rule in rules]

    report: dict[str, Any] = {
        "mode": MODE,
        "suite": suite,
        "model": MODEL,
        "codex": codex_version(),
        "source_sha256": source_sha256(),
        "fixture_sha256": module_sha256(followup_suites),
        "cases": [],
    }

    for key, prompt, ticket, name, expression, expected_number in cases:
        if key == REVISION_CASE:
            assert replacement is not None
            ids.append(verified(replacement, replaces=ids[RETIRED_RULE_INDEX]))

        cwd = root / key
        add_worktree(repo, cwd)
        if ticket:
            (cwd / CONTRACT_FILE).write_text(ticket + "\n")
        trace = root / (key + ".jsonl")
        result = run_task(cwd, prompt, key, trace=trace)
        passed = check_oracle(cwd, oracle_source(name, expression))

        cost = uncached_tokens(result["usage"])
        db.record_outcome(key, passed, ORACLE_PROOF, cost)
        events = db.events(key)
        expected = ids[expected_number - 1] if expected_number else None
        event_ids = [[r["id"] for r in event["records"]] for event in events]

        report["cases"].append(
            {
                "case": key,
                "passed": passed,
                "expected_id": expected,
                "event_ids": event_ids,
                "actions": [e["action"] for e in events],
                "queries": [e["query"] for e in events],
                "retired_id": ids[RETIRED_RULE_INDEX] if key == REVISION_CASE else None,
                "labels": result["labels"],
                "usage": result["usage"],
                "uncached_input_tokens": cost,
                "seconds": result["seconds"],
                "trace_sha256": file_sha256(trace),
            }
        )
        (root / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        progress(f"{key} {passed} {event_ids}")
