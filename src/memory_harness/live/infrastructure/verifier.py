"""Stage the pinned upstream evaluator and run it on one patch in a container."""

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from mem_construct.workspace.infrastructure.project import git

from memory_harness.live.domain.vibemembench import UPSTREAM_REVISION, verdict_status
from memory_harness.live.infrastructure.json_files import read_json, write_json

VERIFIER_SECONDS = 240
HOST_NETWORK = '"--network", "host",'
NO_NETWORK = '"--network", "none", "--platform", "linux/amd64",'
COPIED_FILES = ("log_parsers.py", "swe_constants.py")


def stage_verifier(upstream: Path, destination: Path) -> None:
    if git(upstream, "rev-parse", "HEAD") != UPSTREAM_REVISION:
        raise ValueError(
            "The upstream evaluator revision differs from the pinned revision."
        )

    vendor = upstream / "scripts/vendor"
    destination.mkdir()
    source = (vendor / "eval.py").read_text()
    if source.count(HOST_NETWORK) != 1:
        raise ValueError("The upstream Docker command changed.")
    (destination / "eval.py").write_text(source.replace(HOST_NETWORK, NO_NETWORK))

    for name in COPIED_FILES:
        shutil.copyfile(vendor / name, destination / name)


def score(
    verifier: Path, spec: dict[str, Any], patch: str, folder: Path, gold: bool
) -> dict[str, Any]:
    folder.mkdir()
    payload = folder / "input.json"
    write_json(payload, [{**spec, "patch": patch}])
    flags = ["--golden-eval"] if gold else []

    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(verifier),
                "--json",
                "input.json",
                "--report-json",
                "verdict.json",
                *flags,
            ],
            cwd=folder,
            check=False,
            capture_output=True,
            text=True,
            timeout=VERIFIER_SECONDS,
        )

        (folder / "verifier.log").write_text(proc.stdout + proc.stderr)
        report = folder / "verdict.json"
        if not report.is_file():
            return {"status": "verifier-error"}

        verdict = read_json(report)["items"][0]
        return {**verdict, "status": verdict_status(verdict)}
    except subprocess.TimeoutExpired:
        return {"status": "verifier-timeout"}
    finally:
        payload.unlink()
