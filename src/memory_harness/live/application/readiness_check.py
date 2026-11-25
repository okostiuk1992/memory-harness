"""Check evidence capture and later recall in separate, live Codex sessions."""

from pathlib import Path
from typing import Any

from memory_harness.live.domain.readiness import (
    BILLING_FILE,
    BILLING_SOURCE,
    DEFAULT_QUANTUM,
    DOMAINS,
    INITIAL_COMMIT,
    PREVIEW_FUNCTION,
    PREVIEW_PROMPT,
    PREVIEW_PROOF,
    PREVIEW_TASK,
    REFUNDS_SCOPE,
    REVISED_QUANTUM_RULE,
    REVISION_EVENT,
    REVISION_EVIDENCE,
    REVISION_EXAMPLE,
    REVISION_PROMPT,
    REVISION_QUERY,
    REVISION_TASK,
    REVISION_VERDICT,
    SETTLEMENT_FUNCTION,
    SETTLEMENT_PROOF,
    SETTLEMENT_TASK,
    normalized_example,
    normalized_rule,
    oracle_source,
    settlement_candidate,
    settlement_prompt,
)
from memory_harness.live.infrastructure.codex_tasks import (
    MODE,
    MODEL,
    task,
    uncached_tokens,
)
from memory_harness.live.infrastructure.fixture_store import (
    FixtureStore,
    oracle_passes,
    use_memory_state,
)
from memory_harness.shared.files import file_sha256
from memory_harness.live.infrastructure.readiness_repository import (
    add_readiness_worktree,
    create_readiness_repository,
    write_readiness_report,
)


def run_readiness_check(output: Path, quantum: int = DEFAULT_QUANTUM) -> dict[str, Any]:
    """Run the two sessions and the revision, and write output/result.json."""
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    use_memory_state(output / "state")
    repo = output / "repository"
    create_readiness_repository(
        repo, DOMAINS, {BILLING_FILE: BILLING_SOURCE}, INITIAL_COMMIT
    )
    a, b = repo, output / "worktree"
    add_readiness_worktree(repo, b)

    first = task(
        a, settlement_prompt(quantum), SETTLEMENT_TASK, trace=output / "A.jsonl"
    )
    store = FixtureStore(a)
    ok = oracle_passes(a, oracle_source(SETTLEMENT_FUNCTION, quantum))
    store.record_outcome(
        SETTLEMENT_TASK, ok, SETTLEMENT_PROOF, uncached_tokens(first["usage"])
    )
    ids = []
    if ok:
        for text, proposed in store.candidate_claims(SETTLEMENT_TASK):
            # The oracle verifies only the normalized rounding claim, not arbitrary agent prose.
            if settlement_candidate(text, proposed, quantum):
                ids.append(
                    store.add_verified_rule(
                        SETTLEMENT_TASK,
                        REFUNDS_SCOPE,
                        normalized_rule(quantum),
                        SETTLEMENT_PROOF,
                        SETTLEMENT_PROOF,
                        normalized_example(quantum),
                    )
                )
                break

    second = task(b, PREVIEW_PROMPT, PREVIEW_TASK, trace=output / "B.jsonl")
    good = oracle_passes(b, oracle_source(PREVIEW_FUNCTION, quantum))

    for item, trace in [(first, "A.jsonl"), (second, "B.jsonl")]:
        item["trace_sha256"] = file_sha256(output / trace)
    store.record_outcome(
        PREVIEW_TASK, good, PREVIEW_PROOF, uncached_tokens(second["usage"])
    )

    correction = None
    if ids:
        new = store.add_verified_rule(
            PREVIEW_TASK,
            REFUNDS_SCOPE,
            REVISED_QUANTUM_RULE,
            REVISION_EVIDENCE,
            REVISION_VERDICT,
            REVISION_EXAMPLE,
            replaces=ids[0],
        )
        delivered = store.recall_ids(
            REVISION_TASK, REVISION_PROMPT, REVISION_QUERY, REVISION_EVENT
        )
        correction = new in delivered and ids[0] not in delivered

    report = {
        "model": MODEL,
        "mode": MODE,
        "quantum": quantum,
        "settlement": first,
        "preview": second,
        "settlement_pass": ok,
        "preview_pass": good,
        "corrected_recall": correction,
        "verified_ids": ids,
        "ready": bool(
            ok and good and set(ids) & set(second["recalled"]) and correction
        ),
    }

    write_readiness_report(output / "result.json", report)
    return report
