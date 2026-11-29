"""Run the Node test files of a tree and read their JUnit report."""

import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from memory_harness.live.domain.repo_replay import TestRun

TEST_COMMAND = ("node", "--import", "./scripts/register-test-alias.mjs", "--test")
TEST_SECONDS = 120
ERROR_TAIL = 300


def run_node_tests(tree: Path, test_files: list[str]) -> TestRun:
    """Return pass, fail, or skip for each test case, named file::test."""
    present = [path for path in test_files if (tree / path).exists()]
    if not present:
        return {"results": {}, "error": None}
    try:
        proc = subprocess.run(
            [*TEST_COMMAND, "--test-reporter=junit", *present],
            cwd=tree,
            capture_output=True,
            text=True,
            timeout=TEST_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return {"results": {}, "error": "timeout"}

    start = proc.stdout.find("<?xml")
    if start < 0:
        return {"results": {}, "error": (proc.stderr or proc.stdout)[-ERROR_TAIL:]}
    try:
        report = ET.fromstring(proc.stdout[start:])
    except ET.ParseError as exc:
        return {"results": {}, "error": f"unreadable report: {exc}"}

    results = {}
    for case in report.iter("testcase"):
        name = f"{Path(case.get('file', '')).name}::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            results[name] = "fail"
        elif case.find("skipped") is not None:
            results[name] = "skip"
        else:
            results[name] = "pass"
    return {"results": results, "error": None}
