"""Run Codex tasks through MemConstruct and report the installed Codex version."""

import subprocess
from pathlib import Path
from typing import Any, Protocol

from mem_construct import codex
from mem_construct.codex import MODEL, task, uncached_tokens
from mem_construct.memory.application.store import MODE

__all__ = [
    "MODE",
    "MODEL",
    "RunTask",
    "installed_codex_version",
    "task",
    "uncached_tokens",
]


class RunTask(Protocol):
    """Run one task in a worktree and return its answer, usage, and labels."""

    def __call__(
        self, cwd: Path, prompt: str, task_id: str, *, trace: Path
    ) -> dict[str, Any]: ...


def installed_codex_version() -> str:
    return subprocess.check_output([codex.binary(), "--version"], text=True).strip()
