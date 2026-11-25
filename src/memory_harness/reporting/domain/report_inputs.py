"""The inputs of the final report, after the result files are read."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any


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
    chosen: dict[str, Any] | None
    pooled: dict[str, Any] | None
    stage_a: dict[str, Any] | None
    phase7: dict[str, Any] | None
    phase9: dict[str, Any] | None
    phase10: dict[str, Any] | None
    coding_present: bool
    coding_tasks: list[tuple[str, list[dict[str, Any]]]]
    live: list[RunReport]
    external: list[RunReport]
    commit: str
    generated_at: datetime
