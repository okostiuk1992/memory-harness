"""Write the final report page from the tracked results and the run folders."""

from collections.abc import Callable
from pathlib import Path

from memory_harness.reporting.domain.external_runs import external_runs
from memory_harness.reporting.domain.report_boards import decision_picks, report_boards
from memory_harness.reporting.domain.report_inputs import ReportInputs
from memory_harness.reporting.domain.report_picks import impact_numbers
from memory_harness.reporting.infrastructure.report_files import (
    early_vibemembench_runs,
    has_model_screens,
    load_optional,
    paired_live_runs,
    read_coding_tasks,
    utc_now,
    write_page,
)
from memory_harness.reporting.infrastructure.run_provenance import head_commit
from memory_harness.shared.paths import display_path

MISSING_SCREENS = "Run `make screen` and keep the tracked results in place."


def collect_report_inputs(results: Path, models: Path, runs: Path) -> ReportInputs:
    """Read every result that the report shows. Prefer the model screens when they exist."""
    screens = models if has_model_screens(models) else results
    retrieval_path = screens / (
        "retrieval-screen.json" if screens == models else "screen-retrieval.json"
    )
    qualifier_path = screens / (
        "qualifier-screen.json" if screens == models else "screen-qualifier.json"
    )

    retrieval, qualifier = load_optional(retrieval_path), load_optional(qualifier_path)
    indexes = load_optional(results / "screen-indexes.json")
    policy = load_optional(results / "policy-simulation.json")
    if retrieval is None or qualifier is None or indexes is None or policy is None:
        raise FileNotFoundError(MISSING_SCREENS)

    ledger = load_optional(results / "leaderboard.json")
    external = early_vibemembench_runs(runs)

    return ReportInputs(
        retrieval=retrieval,
        retrieval_source=display_path(retrieval_path),
        qualifier=qualifier,
        qualifier_source=display_path(qualifier_path),
        indexes=indexes,
        policy=policy,
        models_present=screens == models,
        ledger=ledger,
        boards=report_boards(ledger, policy),
        decision_picks=decision_picks(indexes, policy),
        chosen=load_optional(results / "decisions.json"),
        pooled=load_optional(results / "live-summary.json"),
        stage_a=load_optional(results / "stage-a-summary.json"),
        phase7=load_optional(results / "phase7-summary.json"),
        phase9=load_optional(results / "phase9-summary.json"),
        phase10=load_optional(results / "phase10-summary.json"),
        b2=load_optional(results / "b2-summary.json"),
        coding_present=(results / "coding").exists(),
        impact=impact_numbers(read_coding_tasks(results)),
        live=paired_live_runs(runs),
        external=external_runs([(run.folder, run.data) for run in external]),
        commit=head_commit(),
        generated_at=utc_now(),
    )


def write_final_report(
    output: Path,
    results: Path,
    models: Path,
    runs: Path,
    render: Callable[[ReportInputs], str],
) -> None:
    """Read the results, render the page with the given renderer, and write it."""
    page = render(collect_report_inputs(results, models, runs))
    write_page(output, page)
