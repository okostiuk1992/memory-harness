"""Render the offline effect of each tool: with and without the tool, and tool against tool."""

from memory_harness.reporting.domain import leaderboard
from memory_harness.reporting.domain.report_picks import (
    RETRIEVAL_FAMILIES,
    best_by_dev,
    retrieval_family,
)
from memory_harness.reporting.interface.report_charts import effect_chart
from memory_harness.reporting.interface.report_html import (
    NOT_RECORDED,
    esc,
    interval_text,
    num,
    pct,
    pending,
)
from memory_harness.reporting.interface.report_labels import (
    POLICY_LABELS,
    QUALIFIER_NAMES,
    label,
    qualifier_name,
)

RESULT_BADGES = {
    "better": '<span class="badge ok">Better</span>',
    "worse": '<span class="badge worse">Worse</span>',
    "no clear difference": '<span class="badge even">No clear difference</span>',
}


def tool_steps(ledger: dict, policy: dict | None) -> list[dict]:
    """List each with-and-without comparison. A step without data says what to run."""
    steps: list[dict] = []
    rank = leaderboard.ranked(ledger, "retrieval")
    arms = {r["arm"]: r for r in rank}
    family: dict[str, list[dict]] = {}
    for r in rank:
        family.setdefault(retrieval_family(r["arm"]), []).append(r)
    leader = next((r for r in rank if not r["failed"] and not r["ceiling"]), None)
    models = "Run the model screens on the Mac: make screen-models."

    def pair(
        step: str, without: dict | None, with_: dict | None, board: str, why: str
    ) -> None:
        if not without or not with_:
            steps.append({"step": step, "pending": why})
            return
        name = label if board == "retrieval" else qualifier_name
        steps.append(
            {
                "step": step,
                "board": board,
                "without": name(without["arm"]),
                "with": name(with_["arm"]),
                "measure": "Exact packets"
                if board == "retrieval"
                else "Both labels correct",
                "result": leaderboard.compare(without, with_, "test"),
            }
        )

    off = arms.get(leaderboard.MEMORY_OFF)
    pair("Memory", off, arms.get("harness-domain"), "retrieval", "Rerun make screen.")
    if leader and leader["arm"] != "harness-domain":
        pair(
            "Memory, leading configuration",
            off,
            leader,
            "retrieval",
            "Rerun make screen.",
        )
    pair(
        "Domain qualifier in retrieval",
        arms.get("harness-domain+none"),
        arms.get("harness-domain"),
        "retrieval",
        "Rerun make screen.",
    )
    pair(
        "Module-name evidence",
        arms.get("harness-domain"),
        arms.get("harness-domain+keywords-filenames"),
        "retrieval",
        "Rerun make screen.",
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
        models,
    )
    lexical = best_by_dev(family.get("Lexical", []), "exact")
    vector = best_by_dev(family.get("Vector", []), "exact")
    pair("Embedder instead of lexical search", lexical, vector, "retrieval", models)
    pair(
        "Hybrid BM25 + vector",
        vector,
        best_by_dev(family.get("Hybrid BM25 + vector", []), "exact"),
        "retrieval",
        models,
    )
    pair(
        "Reranker",
        vector,
        best_by_dev(family.get("Reranker", []), "exact"),
        "retrieval",
        models,
    )
    pair(
        "Embedder check on the shipped ranking",
        arms.get("harness-domain"),
        best_by_dev(family.get("Shipped ranking + embedder check", []), "exact"),
        "retrieval",
        models,
    )

    qrank = leaderboard.ranked(ledger, "qualifier")
    qarms = {r["arm"]: r for r in qrank}
    pair(
        "Qualifier labels",
        qarms.get("none"),
        qarms.get("keywords"),
        "qualifier",
        "Rerun make screen.",
    )
    pair(
        "Module names in the qualifier",
        qarms.get("keywords"),
        qarms.get("keywords-filenames"),
        "qualifier",
        "Rerun make screen.",
    )
    pair(
        "Typed decision model or local LLM labels",
        qarms.get("keywords"),
        best_by_dev([r for r in qrank if r["arm"] not in QUALIFIER_NAMES], "both"),
        "qualifier",
        models,
    )

    index = {e["arm"]: e for e in ledger["entries"] if e["board"] == "index"}
    if "numpy-exact" in index and "sqlite-vec" in index:
        size = max(index["sqlite-vec"]["index"], key=int)
        before = index["numpy-exact"]["index"][size]
        after = index["sqlite-vec"]["index"][size]
        steps.append(
            {
                "step": "Vector index",
                "without": "No index: exact scan in NumPy",
                "with": "sqlite-vec in the store file",
                "measure": f"Median query, ms, at {int(size):,} records",
                "before_text": num(before["median_query_ms"], 1),
                "after_text": num(after["median_query_ms"], 1),
                "difference_text": (
                    f"{after['median_query_ms'] - before['median_query_ms']:+.1f} ms, "
                    f"same top 3 in {after['agreement']:.0%}"
                ),
                "result_text": '<span class="muted-text">One run, no interval</span>',
            }
        )

    if policy:
        config = policy["configurations"]["defaults"]
        versus = config["versus_baseline"]
        fixed = config["baseline"]
        variants = config["variants"]

        if "off" in versus:
            d = versus["off"]["pass_rate"]
            low, high = d["ci95_over_seeds"]
            steps.append(
                {
                    "step": "Memory policy",
                    "board": "policy",
                    "without": "Memory off",
                    "with": f"Preset {fixed}",
                    "measure": "Pass rate",
                    "result": {
                        "before": variants["off"]["pass_rate"],
                        "after": variants[fixed]["pass_rate"],
                        "difference": -d["difference"],
                        "ci95": [-high, -low],
                    },
                }
            )

        others = [v for v in versus if v != "off" and "pass_rate" in versus[v]]
        if others:
            best = max(sorted(others), key=lambda v: variants[v]["pass_rate"])
            d = versus[best]["pass_rate"]
            steps.append(
                {
                    "step": "Learned policy against the fixed preset",
                    "board": "policy",
                    "without": f"Preset {fixed}",
                    "with": POLICY_LABELS.get(best, best),
                    "measure": "Pass rate",
                    "result": {
                        "before": variants[fixed]["pass_rate"],
                        "after": variants[best]["pass_rate"],
                        "difference": d["difference"],
                        "ci95": d["ci95_over_seeds"],
                    },
                }
            )

    return steps


def versus_matrix(entries: list[tuple[str, dict]], split: str = "test") -> str:
    """Tool against tool: each cell is the row minus the column, paired by query."""
    head = '<th style="text-align:left">Row minus column, pts</th>' + "".join(
        f"<th>{esc(name)}</th>" for name, _ in entries
    )

    body = []
    for row_name, row in entries:
        cells = [f"<td>{esc(row_name)}</td>"]
        for col_name, col in entries:
            if row is col:
                cells.append('<td class="dv" style="color:var(--muted)">—</td>')
                continue
            result = leaderboard.compare(col, row, split)
            if result is None:
                cells.append(f'<td class="dv">{NOT_RECORDED}</td>')
                continue
            outcome = leaderboard.verdict(result)
            d = result["difference"] * 100
            step = 1 if abs(d) < 5 else 2 if abs(d) < 15 else 3
            css = {"better": f"dv-p{step}", "worse": f"dv-n{step}"}.get(outcome, "dv-z")
            tip = (
                f"{row_name} minus {col_name}: {interval_text(result)}; gained {result['gained']}, "
                f"lost {result['lost']} of {result['queries']} {split} queries; {outcome}"
            )
            cells.append(f'<td class="dv {css}" data-tip="{esc(tip)}">{d:+.0f}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")

    legend_html = (
        '<div class="legend"><span><i class="sq" style="background:var(--dp2)"></i>Row better: the interval is above 0</span>'
        '<span><i class="sq" style="background:var(--dn2)"></i>Row worse: the interval is below 0</span>'
        '<span><i class="sq" style="background:var(--dz);outline:1px solid var(--ring)"></i>No clear difference</span>'
        '<span class="muted-text">Darker: 5 and 15 points or more</span></div>'
    )

    return (
        f'{legend_html}<div style="overflow-x:auto"><table class="matrix"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def tools_section(ledger: dict | None, policy: dict | None) -> str:
    if not ledger or not leaderboard.find(ledger, "retrieval", leaderboard.MEMORY_OFF):
        return pending(
            "Impact of each tool, offline",
            "Record the memory-off arm and per-query outcomes in the ledger.",
            "make screen && make leaderboard",
        )

    steps = tool_steps(ledger, policy)
    body = []
    waiting = [s["step"] for s in steps if "pending" in s]
    for s in steps:
        if "pending" in s:
            continue
        r = s.get("result")
        if r:
            low, high = r["ci95"]
            before, after = pct(r["before"]), pct(r["after"])
            difference = (
                f"{r['difference'] * 100:+.1f} ({low * 100:+.1f} to {high * 100:+.1f})"
            )
            outcome = RESULT_BADGES[leaderboard.verdict(r)]
        else:
            before, after = s["before_text"], s["after_text"]
            difference, outcome = esc(s["difference_text"]), s["result_text"]
        step = esc(s["step"]) + (
            ' <span class="muted-text">(simulated)</span>'
            if s.get("board") == "policy"
            else ""
        )
        cells = [
            f"<td>{step}</td>",
            f'<td class="l">{esc(s["without"])}</td>',
            f'<td class="l">{esc(s["with"])}</td>',
            f'<td class="l">{esc(s["measure"])}</td>',
            f'<td class="n">{before}</td>',
            f'<td class="n">{after}</td>',
            f'<td class="n">{difference}</td>',
            f'<td class="n">{outcome}</td>',
        ]
        body.append("<tr>" + "".join(cells) + "</tr>")

    head = "".join(
        f'<th style="text-align:{"left" if i < 4 else "right"}">{esc(h)}</th>'
        for i, h in enumerate(
            [
                "Step",
                "Without the tool",
                "With the tool",
                "Measure",
                "Without",
                "With",
                "Difference, pts (95% interval)",
                "Result",
            ]
        )
    )
    overview = f'<div style="overflow-x:auto"><table class="tools"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
    waiting_note = (
        f'<p class="note"><span class="badge pending">Pending</span> {esc("; ".join(waiting))}. '
        "These steps need the model screens: <code>make screen-models</code> on the Mac.</p>"
        if waiting
        else ""
    )

    rank = leaderboard.ranked(ledger, "retrieval")
    family: dict[str, list[dict]] = {}
    for r in rank:
        family.setdefault(retrieval_family(r["arm"]), []).append(r)
    retrieval_arms = [
        (label(pick["arm"]), pick)
        for f in RETRIEVAL_FAMILIES
        if f != "Ceiling" and (pick := best_by_dev(family.get(f, []), "exact"))
    ]
    qrank = leaderboard.ranked(ledger, "qualifier")
    first = [a for a in QUALIFIER_NAMES if any(r["arm"] == a for r in qrank)]
    qualifier_arms = [
        (qualifier_name(r["arm"]), r)
        for r in sorted(
            qrank,
            key=lambda r: first.index(r["arm"]) if r["arm"] in first else len(first),
        )
    ]

    return f"""
<h2 id="tools">Impact of each tool, offline</h2>
<p>The offline screens ask the same question as the live table, one tool at a time: what changes when the tool is added?
Each row compares the configuration without the tool with the configuration that adds it, on the same labeled queries,
without Codex. The configuration with the tool is the dev-split pick of its family; the numbers come from the test split.
Differences are paired by query, with a 95% bootstrap interval. A tool is better or worse only when the whole interval sits
on one side of zero. The simulated rows come from the policy model and use intervals over seeds.</p>
<div class="card"><h3>With and without each tool</h3>{overview}{waiting_note}
<p class="note">Retrieval rows use the test split; qualifier rows use the test prompts. The vector index row has one timing
run, so it has no interval. Run <code>python benchmarks/leaderboard.py compare WITHOUT WITH --split test</code> for any
pair.</p></div>
<div class="card"><h3>Difference with the tool, in points</h3>{effect_chart(steps)}</div>
<div class="card"><h3>Retrieval: tool against tool</h3><p class="note">Exact packets on the test split. Each family is
represented by its dev-split pick. Read along a row: positive numbers mean the row configuration delivered the exact
packet on more queries than the column configuration. Hover a cell for the interval and the number of queries gained and
lost.</p>{versus_matrix(retrieval_arms)}</div>
<div class="card"><h3>Qualifiers: tool against tool</h3><p class="note">Prompts with both labels correct, on the test
split.</p>{versus_matrix(qualifier_arms)}</div>"""
