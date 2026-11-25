"""Exercise evidence capture and later recall in separate, live Codex sessions."""

import argparse
import json
from pathlib import Path

from memory_harness.live.application.readiness_check import run_readiness_check
from memory_harness.live.domain.readiness import SUMMARY_KEYS


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    a = p.parse_args()
    report = run_readiness_check(a.output)
    print(json.dumps({k: report[k] for k in SUMMARY_KEYS}))
    raise SystemExit(not report["ready"])
