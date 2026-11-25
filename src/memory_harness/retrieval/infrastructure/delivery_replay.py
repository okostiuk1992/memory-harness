"""Replay a live task without Codex: start the task in the store and record its first recall."""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from mem_construct.memory.application.store import Store

from memory_harness.live.infrastructure.codex_tasks import RunTask
from memory_harness.retrieval.domain.deliveries import DeliveredCase, delivered_case
from memory_harness.shared.environment import environment

# A replay reports no Codex usage and no Codex time.
ZERO_USAGE = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}


@contextlib.contextmanager
def suite_memory_state(state: Path) -> Iterator[None]:
    """Point MemConstruct at the store folder of one replayed suite.

    The suite also sets MEMORY_STATE for its own store. The earlier value comes back
    after the block.
    """
    with environment({"MEMORY_STATE": str(state)}):
        yield


def replay(cases: list[DeliveredCase]) -> RunTask:
    """Return a run_task that records the first delivery and starts no Codex task."""

    def run_task(
        cwd: Path, prompt: str, task_id: str, *, trace: Path
    ) -> dict[str, Any]:
        store = Store(cwd)
        labels = store.start(task_id, prompt)
        recalled = dict(store.recall(task_id, prompt, "initial"))
        Path(trace).write_text("")
        case = delivered_case(task_id, labels, recalled)
        cases.append(case)

        return {
            "answer": "",
            "usage": dict(ZERO_USAGE),
            "seconds": 0.0,
            "task": task_id,
            "labels": labels,
            "recalled": case["delivered"],
        }

    return run_task
