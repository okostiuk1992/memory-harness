"""Compute the totals and rates that the report tables show for runs and screens."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

MS_PER_SECOND = 1000
# The query types whose expected delivery is no record.
NO_MEMORY_TYPES = ("none", "none_related")


@dataclass(frozen=True)
class UsageTotals:
    """Codex token totals of some task runs. Failed attempts count toward the cost."""

    input_tokens: int
    uncached_input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class SecondsPerSuccess:
    """Seconds per correct result. End-to-end time adds memory work before Codex starts.

    agent_recorded is False when a run lacks the Codex time of a task. The per-success
    values are None when no task passed. end_to_end is also None when a run lacks a
    memory time.
    """

    agent_recorded: bool
    codex: float | None
    end_to_end: float | None


def field_total(rows: Sequence[Mapping[str, Any]], key: str) -> Any:
    """Sum a per-task field. Return None when a task lacks it or when there is no task."""
    values: list[Any] = [r.get(key) for r in rows]
    if not values or any(v is None for v in values):
        return None
    return sum(values)


def usage_totals(rows: Sequence[Mapping[str, Any]]) -> UsageTotals:
    return UsageTotals(
        input_tokens=sum(r["usage"]["input_tokens"] for r in rows),
        uncached_input_tokens=sum(
            r["usage"]["input_tokens"] - r["usage"]["cached_input_tokens"] for r in rows
        ),
        output_tokens=sum(r["usage"].get("output_tokens", 0) for r in rows),
    )


def per_success(value: int, passed: int) -> float | None:
    """Return the value per correct result, or None when no task passed."""
    return value / passed if passed else None


def seconds_per_success(
    agent: Sequence[float | None], memory: Sequence[float | None], passed: int
) -> SecondsPerSuccess:
    if not agent or any(a is None for a in agent):
        return SecondsPerSuccess(agent_recorded=False, codex=None, end_to_end=None)
    if not passed:
        return SecondsPerSuccess(agent_recorded=True, codex=None, end_to_end=None)

    codex = sum(a for a in agent if a is not None)
    end_to_end = (
        None
        if any(m is None for m in memory)
        else (codex + sum(m for m in memory if m is not None)) / passed
    )
    return SecondsPerSuccess(
        agent_recorded=True, codex=codex / passed, end_to_end=end_to_end
    )


def records_at_start(cases: Sequence[Mapping[str, Any]]) -> int:
    """Count the memory records that the paired run delivered at task start."""
    return sum(len(c["initial"]) for c in cases)


def follow_up_searches(cases: Sequence[Mapping[str, Any]]) -> int:
    """Count the recall tool calls that the agent made after the task started."""
    return sum(call["tool"] == "recall" for c in cases for call in c["calls"])


def memory_seconds(cases: Sequence[Mapping[str, Any]]) -> list[float | None]:
    """Return the memory time of each task in seconds. None marks a missing time."""
    return [
        None if c.get("memory_ms") is None else c["memory_ms"] / MS_PER_SECOND
        for c in cases
    ]


def no_memory_abstention(detail: Mapping[str, Mapping[str, Any]]) -> float | None:
    """Return the share of no-memory queries left empty, weighted by query count."""
    parts = [
        (detail[t]["queries"], detail[t]["none_abstained"])
        for t in NO_MEMORY_TYPES
        if t in detail
    ]
    count = sum(n for n, _ in parts)
    return sum(n * v for n, v in parts) / count if count else None


def no_memory_empty_rate(dev: Mapping[str, Any]) -> float | None:
    """Return the mean empty rate of the no-memory query types on a board row."""
    empty = [dev[k] for k in NO_MEMORY_TYPES if dev.get(k) is not None]
    return sum(empty) / len(empty) if empty else None
