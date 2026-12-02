"""Rank the ledger boards and compute the paired comparisons that the final report shows."""

from dataclasses import dataclass
from typing import Any

from memory_harness.reporting.domain import leaderboard
from memory_harness.reporting.domain.report_picks import (
    EMBEDDER_FAMILIES,
    RETRIEVAL_FAMILIES,
    best_by_dev,
    retrieval_family,
)

# The shipped qualifier arms, in the order that the report lists them first.
SHIPPED_QUALIFIERS = ("none", "keywords", "keywords-filenames")
SHIPPED_QUALIFIER = "keywords"
# The board tables compare on the dev split. The tool comparisons use the test split.
BOARD_SPLIT = "dev"
TOOL_SPLIT = "test"
RERUN_SCREEN = "Rerun make screen."
RUN_MODEL_SCREENS = "Run the model screens on the Mac: make screen-models."
INDEX_WITHOUT = "numpy-exact"
INDEX_WITH = "sqlite-vec"


@dataclass(frozen=True)
class Versus:
    """A paired difference of a row against a reference row. skipped: no comparison applies."""

    skipped: bool
    result: dict[str, Any] | None
    verdict: str | None


@dataclass(frozen=True)
class VersusMatrix:
    """Tool against tool. cells[i][j] is row i minus row j. None marks the diagonal."""

    rows: list[dict[str, Any]]
    cells: list[list[Versus | None]]
    split: str


@dataclass(frozen=True)
class IndexTiming:
    """The median query time without and with the vector index, at the largest size."""

    size: str
    before_ms: float
    after_ms: float
    agreement: float


@dataclass(frozen=True)
class ToolStep:
    """One with-and-without comparison. A pending step says what to run."""

    step: str
    board: str
    pending: str | None = None
    without_arm: str | None = None
    with_arm: str | None = None
    without_is_preset: bool = False
    with_is_preset: bool = False
    result: dict[str, Any] | None = None
    index: IndexTiming | None = None


@dataclass(frozen=True)
class LiveBoardRow:
    """A live board row, its rank within its suite, and its suite."""

    rank: int
    suite: str
    row: dict[str, Any]


@dataclass(frozen=True)
class RetrievalDecision:
    """The leading eligible retrieval configuration and the leading embedder arm."""

    top: dict[str, Any] | None
    eligible: int
    configurations: int
    confirmed: bool
    embedder: dict[str, Any] | None


@dataclass(frozen=True)
class ReportBoards:
    """The ranked boards of the ledger and every comparison that the report shows."""

    has_entries: bool
    memory_off_recorded: bool
    retrieval: list[dict[str, Any]]
    qualifier: list[dict[str, Any]]
    live: list[LiveBoardRow]
    sdebench: list[dict[str, Any]]
    live_outcomes: dict[str, dict[str, Any]]
    retrieval_attempts: int
    retrieval_versus_shipped: list[Versus]
    qualifier_versus_shipped: list[Versus]
    tool_steps: list[ToolStep]
    retrieval_matrix: VersusMatrix
    qualifier_matrix: VersusMatrix
    decision: RetrievalDecision


@dataclass(frozen=True)
class DecisionPicks:
    """The picks of the decisions table that do not come from the ledger."""

    largest_index: str
    largest_vector: dict[str, Any] | None
    best_policy: str
    best_policy_pass_rate: dict[str, Any]


def versus(reference: dict[str, Any] | None, row: dict[str, Any], split: str) -> Versus:
    """Paired difference of one board row against a reference row."""
    if reference is None or row["arm"] == reference["arm"] or row.get("ceiling"):
        return Versus(skipped=True, result=None, verdict=None)
    result = leaderboard.compare(reference, row, split)
    if result is None:
        return Versus(skipped=False, result=None, verdict=None)
    return Versus(skipped=False, result=result, verdict=leaderboard.verdict(result))


def versus_matrix(rows: list[dict[str, Any]], split: str = TOOL_SPLIT) -> VersusMatrix:
    """Compare each row with each column, paired by query: the row minus the column."""
    cells: list[list[Versus | None]] = []
    for row in rows:
        line: list[Versus | None] = []
        for column in rows:
            if row is column:
                line.append(None)
                continue
            result = leaderboard.compare(column, row, split)
            line.append(
                Versus(
                    skipped=False,
                    result=result,
                    verdict=leaderboard.verdict(result) if result else None,
                )
            )
        cells.append(line)
    return VersusMatrix(rows=rows, cells=cells, split=split)


def families(rank: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    family: dict[str, list[dict[str, Any]]] = {}
    for r in rank:
        family.setdefault(retrieval_family(r["arm"]), []).append(r)
    return family


def retrieval_picks(rank: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the dev-split pick of each retrieval family, without the ceiling."""
    family = families(rank)
    return [
        pick
        for f in RETRIEVAL_FAMILIES
        if f != "Ceiling" and (pick := best_by_dev(family.get(f, []), "exact"))
    ]


def qualifier_order(qrank: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put the shipped qualifiers first, then the other qualifiers in board order."""
    first = [a for a in SHIPPED_QUALIFIERS if any(r["arm"] == a for r in qrank)]
    return sorted(
        qrank,
        key=lambda r: first.index(r["arm"]) if r["arm"] in first else len(first),
    )


def index_step(ledger: dict[str, Any]) -> ToolStep | None:
    index = {e["arm"]: e for e in ledger["entries"] if e["board"] == "index"}
    if INDEX_WITHOUT not in index or INDEX_WITH not in index:
        return None
    size = max(index[INDEX_WITH]["index"], key=int)
    before = index[INDEX_WITHOUT]["index"][size]
    after = index[INDEX_WITH]["index"][size]
    timing = IndexTiming(
        size=size,
        before_ms=before["median_query_ms"],
        after_ms=after["median_query_ms"],
        agreement=after["agreement"],
    )
    return ToolStep(step="Vector index", board="index", index=timing)


def policy_steps(policy: dict[str, Any]) -> list[ToolStep]:
    """The simulated policy steps. Their intervals come over seeds."""
    config = policy["configurations"]["defaults"]
    versus_baseline = config["versus_baseline"]
    fixed = config["baseline"]
    variants = config["variants"]
    steps = []

    if "off" in versus_baseline:
        d = versus_baseline["off"]["pass_rate"]
        low, high = d["ci95_over_seeds"]
        steps.append(
            ToolStep(
                step="Memory policy",
                board="policy",
                without_arm="off",
                with_arm=fixed,
                with_is_preset=True,
                result={
                    "before": variants["off"]["pass_rate"],
                    "after": variants[fixed]["pass_rate"],
                    "difference": -d["difference"],
                    "ci95": [-high, -low],
                },
            )
        )

    others = [
        v for v in versus_baseline if v != "off" and "pass_rate" in versus_baseline[v]
    ]
    if others:
        best = max(sorted(others), key=lambda v: variants[v]["pass_rate"])
        d = versus_baseline[best]["pass_rate"]
        steps.append(
            ToolStep(
                step="Learned policy against the fixed preset",
                board="policy",
                without_arm=fixed,
                with_arm=best,
                without_is_preset=True,
                result={
                    "before": variants[fixed]["pass_rate"],
                    "after": variants[best]["pass_rate"],
                    "difference": d["difference"],
                    "ci95": d["ci95_over_seeds"],
                },
            )
        )

    return steps


def tool_steps(ledger: dict[str, Any], policy: dict[str, Any] | None) -> list[ToolStep]:
    """List each with-and-without comparison. A step without data says what to run."""
    steps: list[ToolStep] = []
    rank = leaderboard.ranked(ledger, "retrieval")
    arms = {r["arm"]: r for r in rank}
    family = families(rank)
    leader = next((r for r in rank if not r["failed"] and not r["ceiling"]), None)

    def pair(
        step: str,
        without: dict[str, Any] | None,
        with_: dict[str, Any] | None,
        board: str,
        why: str,
    ) -> None:
        if not without or not with_:
            steps.append(ToolStep(step=step, board=board, pending=why))
            return
        steps.append(
            ToolStep(
                step=step,
                board=board,
                without_arm=without["arm"],
                with_arm=with_["arm"],
                result=leaderboard.compare(without, with_, TOOL_SPLIT),
            )
        )

    off = arms.get(leaderboard.MEMORY_OFF)
    pair("Memory", off, arms.get("harness-domain"), "retrieval", RERUN_SCREEN)
    if leader and leader["arm"] != "harness-domain":
        pair("Memory, leading configuration", off, leader, "retrieval", RERUN_SCREEN)
    pair(
        "Domain qualifier in retrieval",
        arms.get("harness-domain+none"),
        arms.get("harness-domain"),
        "retrieval",
        RERUN_SCREEN,
    )
    pair(
        "Module-name evidence",
        arms.get("harness-domain"),
        arms.get("harness-domain+keywords-filenames"),
        "retrieval",
        RERUN_SCREEN,
    )
    model_qualifiers = [
        r
        for r in family.get("Shipped ranking + qualifier", [])
        if r["arm"] != "harness-domain+keywords-filenames"
    ]
    pair(
        "Typed decision model or local LLM as qualifier",
        arms.get("harness-domain"),
        best_by_dev(model_qualifiers, "exact"),
        "retrieval",
        RUN_MODEL_SCREENS,
    )
    lexical = best_by_dev(family.get("Lexical", []), "exact")
    vector = best_by_dev(family.get("Vector", []), "exact")
    pair(
        "Embedder instead of lexical search",
        lexical,
        vector,
        "retrieval",
        RUN_MODEL_SCREENS,
    )
    pair(
        "Hybrid BM25 + vector",
        vector,
        best_by_dev(family.get("Hybrid BM25 + vector", []), "exact"),
        "retrieval",
        RUN_MODEL_SCREENS,
    )
    pair(
        "Reranker",
        vector,
        best_by_dev(family.get("Reranker", []), "exact"),
        "retrieval",
        RUN_MODEL_SCREENS,
    )
    pair(
        "Embedder check on the shipped ranking",
        arms.get("harness-domain"),
        best_by_dev(family.get("Shipped ranking + embedder check", []), "exact"),
        "retrieval",
        RUN_MODEL_SCREENS,
    )

    qrank = leaderboard.ranked(ledger, "qualifier")
    qarms = {r["arm"]: r for r in qrank}
    pair(
        "Qualifier labels",
        qarms.get("none"),
        qarms.get(SHIPPED_QUALIFIER),
        "qualifier",
        RERUN_SCREEN,
    )
    pair(
        "Module names in the qualifier",
        qarms.get(SHIPPED_QUALIFIER),
        qarms.get("keywords-filenames"),
        "qualifier",
        RERUN_SCREEN,
    )
    pair(
        "Typed decision model or local LLM labels",
        qarms.get(SHIPPED_QUALIFIER),
        best_by_dev([r for r in qrank if r["arm"] not in SHIPPED_QUALIFIERS], "both"),
        "qualifier",
        RUN_MODEL_SCREENS,
    )

    index = index_step(ledger)
    if index:
        steps.append(index)
    if policy:
        steps += policy_steps(policy)
    return steps


def live_board(ledger: dict[str, Any]) -> list[LiveBoardRow]:
    """Rank the live board. The rank restarts for each suite."""
    rows = []
    seen: dict[str, int] = {}
    for r in leaderboard.ranked(ledger, "live"):
        suite = leaderboard.live_suite(r)
        seen[suite] = seen.get(suite, 0) + 1
        rows.append(LiveBoardRow(rank=seen[suite], suite=suite, row=r))
    return rows


def retrieval_decision(board: list[dict[str, Any]]) -> RetrievalDecision:
    """Pick the top eligible configuration and the top eligible arm with an embedder."""
    baseline = next((r for r in board if r["arm"] == leaderboard.BASELINE), None)
    eligible = [r for r in board if not r["failed"] and not r["ceiling"]]
    top = eligible[0] if eligible else None
    confirmed = (
        top is not None
        and top["confirmation"] is not None
        and baseline is not None
        and baseline["confirmation"] is not None
        and top["confirmation"] > baseline["confirmation"]
    )
    vectors = [r for r in eligible if retrieval_family(r["arm"]) in EMBEDDER_FAMILIES]
    return RetrievalDecision(
        top=top,
        eligible=len(eligible),
        configurations=len(board) - 1,
        confirmed=confirmed,
        embedder=vectors[0] if vectors else None,
    )


def report_boards(
    ledger: dict[str, Any] | None, policy: dict[str, Any] | None
) -> ReportBoards | None:
    """Rank every board and compute every comparison. Return None without a ledger."""
    if not ledger:
        return None

    retrieval = leaderboard.ranked(ledger, "retrieval")
    qualifier = leaderboard.ranked(ledger, "qualifier")
    memory_off = bool(leaderboard.find(ledger, "retrieval", leaderboard.MEMORY_OFF))
    has_entries = bool(ledger["entries"])

    baseline = next((r for r in retrieval if r["arm"] == leaderboard.BASELINE), None)
    shipped = next((r for r in qualifier if r["arm"] == SHIPPED_QUALIFIER), None)
    retrieval_versus = (
        [versus(baseline, r, BOARD_SPLIT) for r in retrieval] if has_entries else []
    )
    qualifier_versus = (
        [versus(shipped, r, BOARD_SPLIT) for r in qualifier] if has_entries else []
    )

    # The tool section shows these only when the ledger records the memory-off arm.
    steps = tool_steps(ledger, policy) if memory_off else []
    retrieval_matrix = versus_matrix(retrieval_picks(retrieval) if memory_off else [])
    qualifier_matrix = versus_matrix(qualifier_order(qualifier) if memory_off else [])

    return ReportBoards(
        has_entries=has_entries,
        memory_off_recorded=memory_off,
        retrieval=retrieval,
        qualifier=qualifier,
        live=live_board(ledger),
        sdebench=leaderboard.ranked(ledger, "sdebench"),
        live_outcomes=leaderboard.live_outcomes(ledger),
        retrieval_attempts=sum(
            1 for e in ledger["entries"] if e["board"] == "retrieval"
        ),
        retrieval_versus_shipped=retrieval_versus,
        qualifier_versus_shipped=qualifier_versus,
        tool_steps=steps,
        retrieval_matrix=retrieval_matrix,
        qualifier_matrix=qualifier_matrix,
        decision=retrieval_decision(retrieval),
    )


def decision_picks(indexes: dict[str, Any], policy: dict[str, Any]) -> DecisionPicks:
    """Pick the largest index size and the policy variant with the largest gain."""
    largest = max(indexes["sizes"], key=int)
    main = next(iter(policy["configurations"].values()))["versus_baseline"]
    best = max(
        (v for v in main if v != "off"),
        key=lambda v: main[v]["pass_rate"]["difference"],
    )
    return DecisionPicks(
        largest_index=largest,
        largest_vector=indexes["sizes"][largest].get(INDEX_WITH),
        best_policy=best,
        best_policy_pass_rate=main[best]["pass_rate"],
    )
