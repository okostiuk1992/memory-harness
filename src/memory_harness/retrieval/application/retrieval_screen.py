"""Screen the frozen configuration on the labeled memory world without Codex.

The arm returns the records that the shipped store delivers for each query, so
abstention counts. The arm needs the running worker.
"""

from pathlib import Path
from typing import Any

from memory_harness.retrieval.domain import memory_world, screen_scoring
from memory_harness.retrieval.domain.screen_scoring import (
    MAX_DELIVERED,
    add_arm,
    compact,
    export,
    new_report,
)
from memory_harness.retrieval.infrastructure import screen_stores
from memory_harness.retrieval.infrastructure.host import host_facts
from memory_harness.shared.files import files_sha256, write_json
from memory_harness.retrieval.infrastructure.screen_stores import (
    harness_stores,
    timed,
    worker_is_running,
    worker_socket_path,
)
from memory_harness.retrieval.infrastructure.world_words import build_world

# The name of the frozen configuration. Earlier screens also had other built arms.
BUILT_ARMS: dict[str, tuple[str, dict[str, str]]] = {
    "built-harness-filenames+minilm-l6-guarded": (
        "Built: the frozen configuration, through the running worker",
        {},
    ),
}
NO_WORKER = "Start the worker with `MemConstruct worker` before the screen."
# protocol.source_sha256 hashes these files, joined in this order: the screen run, its
# scoring, and its store seeding. A change to any of them changes the hash.
SCREEN_SOURCES = (
    Path(__file__),
    Path(screen_scoring.__file__),
    Path(screen_stores.__file__),
)


def built_arms(
    fixture: dict[str, Any],
) -> dict[str, tuple[str, dict[str, list[int]], float]]:
    """Run the built settings through the shipped store, with no scopes from the screen."""
    if not worker_is_running():
        raise ValueError(NO_WORKER)
    arms = {}
    for name, (description, settings) in BUILT_ARMS.items():
        settings = {**settings, "MEMORY_SOCKET": worker_socket_path()}
        with harness_stores(fixture, settings) as search:
            arms[name] = (description, *timed(fixture, search))
    return arms


def run_retrieval_screen(
    export_path: Path | None, seed: int = memory_world.SEED
) -> dict[str, Any]:
    """Build the fixture for the seed, screen each built arm, and return the report."""
    fixture = build_world(seed)

    if export_path:
        export_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(export_path, export(fixture))

    protocol = {
        "world_version": memory_world.VERSION,
        "max_delivered": MAX_DELIVERED,
        "source_sha256": files_sha256(SCREEN_SOURCES),
        **host_facts(),
    }
    report = new_report(fixture, protocol)
    for name, (description, delivered, latency) in built_arms(fixture).items():
        add_arm(report, fixture, name, description, delivered, latency)
    return report


def write_retrieval_screen(
    report: dict[str, Any], output: Path, track: Path | None
) -> None:
    """Write the full report, and a compact copy without per-query rows when track is set."""
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    if track:
        track.parent.mkdir(parents=True, exist_ok=True)
        write_json(track, compact(report))
