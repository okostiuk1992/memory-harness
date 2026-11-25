"""Run the Codex solver on a copy of a base checkout and save its patch."""

import hashlib
import shutil
import subprocess
from pathlib import Path
from typing import Any

from mem_construct import codex
from mem_construct.workspace.infrastructure.project import git

from memory_harness.live.domain.vibemembench import solver_prompt

TOOL_OUTPUT_TOKEN_LIMIT = 2048


def predicted_patch(workspace: Path) -> str:
    git(workspace, "add", "-A")
    return git(workspace, "diff", "--cached", "--binary", "HEAD") + "\n"


def solve(
    base: Path,
    folder: Path,
    problem: str,
    context: str,
    budget: dict[str, Any],
    skills: tuple[Path, ...] = (),
) -> dict[str, Any]:
    workspace = folder / "source"
    shutil.copytree(base, workspace, symlinks=True)
    trace = folder / "codex.jsonl"

    try:
        # The user's global Codex instructions are not part of any arm. A private
        # CODEX_HOME keeps them, and the user's skills and rules, out of the solver.
        with codex.isolated_home(skills) as home:
            result = codex.run(
                workspace,
                solver_prompt(problem, context),
                trace=trace,
                timeout=budget["solver_seconds"],
                config=(
                    "-c",
                    f'model_reasoning_effort="{budget["reasoning_effort"]}"',
                    "-c",
                    'web_search="disabled"',
                    "-c",
                    f"tool_output_token_limit={TOOL_OUTPUT_TOKEN_LIMIT}",
                ),
                home=home,
            )
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            output = exc.stdout.encode() if isinstance(exc.stdout, str) else exc.stdout
            trace.write_bytes(output)
        raise

    usage = result["usage"]
    uncached = codex.uncached_tokens(usage)
    if uncached is None:
        raise ValueError("Codex did not report its uncached input usage.")
    patch = predicted_patch(workspace)
    (folder / "prediction.diff").write_text(patch)

    return {
        "seconds": result["seconds"],
        "usage": usage,
        "uncached_input_tokens": uncached,
        "budget_exceeded": uncached > budget["solver_uncached_input_tokens"],
        "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(),
    }
