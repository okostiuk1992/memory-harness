"""Keep a leaderboard of every memory configuration that the screens and live runs try.

Each `add` reads screen reports, index and policy screens, live comparisons, and sde-bench
summaries. It records one entry per configuration in a tracked ledger. An entry keeps its first and last
run, its commit, its fixture, and a history with one line per changed result, so every
attempt stays visible. Retrieval and qualifier entries also keep one 0/1 outcome per query,
so `compare` can test any two arms query by query: with a tool against without it, or one
tool against another. The board ranks retrieval configurations by dev exact packets.
Guardrails from the selection rules decide which entries are eligible. Test values sit
beside dev values, and a second fixture seed confirms a configuration without exposing
the main test split to tuning.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from memory_harness.reporting.application.leaderboard import (
    record_leaderboard_entries,
)
from memory_harness.reporting.domain.leaderboard import (
    OUTCOME,
    compare,
    find,
    ranked,
    verdict,
)
from memory_harness.reporting.infrastructure.ledger_file import load_ledger

BOARDS = ("retrieval", "qualifier", "live", "index", "policy", "sdebench")
DEFAULT_TOP = 15


def parser_for_leaderboard() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="op", required=True)
    add = sub.add_parser(
        "add",
        help="Record the configurations from screen reports and live comparisons.",
    )
    add.add_argument("--retrieval", type=Path, action="append", default=[])
    add.add_argument("--qualifier", type=Path, action="append", default=[])
    add.add_argument("--live", type=Path, action="append", default=[])
    add.add_argument("--index", type=Path, action="append", default=[])
    add.add_argument("--policy", type=Path, action="append", default=[])
    add.add_argument(
        "--sdebench",
        type=Path,
        action="append",
        default=[],
        help="An sde-bench summary, <session>-summary.json.",
    )

    show = sub.add_parser("show", help="Print a board.")
    show.add_argument("board", choices=BOARDS)
    show.add_argument("--top", type=int, default=DEFAULT_TOP)

    pair = sub.add_parser(
        "compare",
        help="Compare two arms query by query: the second arm minus the first.",
    )
    pair.add_argument("without", help="The arm without the tool, or the first tool.")
    pair.add_argument("with_", metavar="with", help="The arm with the tool.")
    pair.add_argument("--board", choices=tuple(OUTCOME), default="retrieval")
    pair.add_argument("--split", choices=("dev", "test"), default="dev")

    history = sub.add_parser("history", help="Print every recorded run of an arm.")
    history.add_argument("arm")
    return parser


def print_comparison(
    parser: argparse.ArgumentParser, ledger: dict[str, Any], args: argparse.Namespace
) -> None:
    first = find(ledger, args.board, args.without)
    second = find(ledger, args.board, args.with_)
    if first is None or second is None:
        parser.error("Both arms must be on the board, on the main fixture.")
    result = compare(first, second, args.split)
    if result is None:
        parser.error("Record per-query outcomes for both arms: rerun `make screen`.")

    low, high = result["ci95"]
    print(
        f"{args.split}: {args.without} {result['before']:.1%} -> {args.with_} {result['after']:.1%}  "
        f"difference {result['difference'] * 100:+.1f} pts (95% {low * 100:+.1f} to {high * 100:+.1f})  "
        f"gained {result['gained']}, lost {result['lost']} of {result['queries']}: {verdict(result)}"
    )


def print_history(ledger: dict[str, Any], arm: str) -> None:
    for entry in ledger["entries"]:
        if entry["arm"] != arm:
            continue
        print(
            f"{entry['board']} {entry['configuration']} ({entry['fixture_sha256'][:16]})"
        )
        for line in entry.get("history", []):
            print("  " + json.dumps(line))


def board_line(n: int, row: dict[str, Any], board: str) -> str:
    """Return one printed line of a board."""
    if board == "index":
        line = row["index"][max(row["index"], key=int)]
        return f"{n:2} {row['arm']:14} agreement {line['agreement']:.3f}  median {line['median_query_ms']} ms"
    if board == "policy":
        policy = row["policy"]
        return f"{n:2} {row['configuration']:52} pass {policy['pass_rate']:.3f}  uncached/success {policy['uncached_per_success']}"
    if board == "sdebench":
        run = row["sdebench"]
        return f"{n:2} {row['configuration']:34} solved {run['solved']}/{run['attempts']}  corrections/task {run['corrections_per_task']:.3f}  uncached/task {run['uncached_input_per_task']:,.0f}"
    if board == "live":
        live = row["live"]
        return f"{n:2} {row['arm']:20} passed {live['passed']}/{live['trials']}  uncached/success {live['uncached_input_per_success']}"

    metric = "exact" if board == "retrieval" else "both"
    state = (
        "ceiling"
        if row["ceiling"]
        else "FAIL " + "; ".join(row["failed"])
        if row["failed"]
        else "eligible"
    )
    return f"{n:2} {row['arm']:40} dev {row['dev'][metric]:.3f}  test {row['test'][metric]:.3f}  {state}"


def main() -> None:
    parser = parser_for_leaderboard()
    args = parser.parse_args()

    if args.op == "add":
        added, total = record_leaderboard_entries(
            args.retrieval,
            args.qualifier,
            args.live,
            args.index,
            args.policy,
            args.sdebench,
        )
        print(f"{added} new entries; {total} in the ledger.")
        return

    ledger = load_ledger()
    if args.op == "compare":
        print_comparison(parser, ledger, args)
        return
    if args.op == "history":
        print_history(ledger, args.arm)
        return

    for n, row in enumerate(ranked(ledger, args.board)[: args.top], 1):
        print(board_line(n, row, args.board))
