"""Ask Codex to write the issue of a task from its hidden tests."""

from pathlib import Path
from typing import Any

from mem_construct import codex

ISSUE_SECONDS = 600
ISSUE_REASONING = "medium"


def write_issue(checkout: Path, prompt: str, trace: Path) -> dict[str, Any]:
    """Run one read-only Codex turn in the checkout. Return the issue and the usage."""
    # A private CODEX_HOME keeps the user's instructions and skills out of the writer.
    with codex.isolated_home() as home:
        result = codex.run(
            checkout,
            prompt,
            trace=trace,
            sandbox="read-only",
            timeout=ISSUE_SECONDS,
            config=(
                "-c",
                f'model_reasoning_effort="{ISSUE_REASONING}"',
                "-c",
                'web_search="disabled"',
            ),
            home=home,
        )
    return {
        "text": result["answer"],
        "usage": result["usage"],
        "seconds": result["seconds"],
        "model": codex.MODEL,
        "reasoning_effort": ISSUE_REASONING,
    }
