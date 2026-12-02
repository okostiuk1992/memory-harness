"""The inputs of the final report, after the result files are read."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from memory_harness.reporting.domain.external_runs import ExternalRun
from memory_harness.reporting.domain.report_boards import DecisionPicks, ReportBoards


@dataclass(frozen=True)
class RunReport:
    """The comparison.json of one run folder, and the name of that folder."""

    folder: str
    data: dict[str, Any]


@dataclass(frozen=True)
class ReportInputs:
    """Every value that the final report shows. A missing optional result is None."""

    retrieval: dict[str, Any]
    retrieval_source: str
    qualifier: dict[str, Any]
    qualifier_source: str
    indexes: dict[str, Any]
    policy: dict[str, Any]
    models_present: bool
    ledger: dict[str, Any] | None
    boards: ReportBoards | None
    decision_picks: DecisionPicks
    chosen: dict[str, Any] | None
    pooled: dict[str, Any] | None
    stage_a: dict[str, Any] | None
    phase7: dict[str, Any] | None
    phase9: dict[str, Any] | None
    phase10: dict[str, Any] | None
    b2: dict[str, Any] | None
    coding_present: bool
    impact: list[tuple[str, dict[str, Any]]]
    live: list[RunReport]
    external: list[ExternalRun]
    commit: str
    generated_at: datetime
