"""Check the base checkouts and the container images of VibeMemBench cases."""

import subprocess
from pathlib import Path

from mem_construct.workspace.infrastructure.project import git


def is_clean_checkout(base: Path, commit: str) -> bool:
    """Return whether the checkout is at the commit and has no local change."""
    return git(base, "rev-parse", "HEAD") == commit and not git(
        base, "status", "--porcelain"
    )


def docker_image_id(name: str) -> str:
    return subprocess.run(
        ["docker", "image", "inspect", name, "--format", "{{.Id}}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
