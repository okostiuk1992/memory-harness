"""Generate labeled fixtures for offline screens of memory components.

The world has three projects. Each project has a domain catalog and verified records.
Topics recur across domains, so a topic alone is often ambiguous. Each topic has
paraphrases that share no informative word with its records. The fixtures label every
retrieval query and every qualifier prompt. They contain no model output.

The text is synthetic. It tests ranking and labeling behavior under stated conditions.
It does not replace live Codex runs or external benchmarks.
"""

import argparse
from collections import Counter
from pathlib import Path

from memory_harness.retrieval.application.memory_world_file import write_memory_world


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = write_memory_world(args.output)
    print(
        len(data["records"]),
        "records;",
        len(data["queries"]),
        "queries;",
        len(data["prompts"]),
        "prompts",
    )
    print(Counter((q["type"], q["split"]) for q in data["queries"]))
