"""Render the offline effect of each tool: with and without the tool, and tool against tool."""

from memory_harness.reporting.domain.leaderboard import verdict
from memory_harness.reporting.domain.report_boards import (
    ReportBoards,
    ToolStep,
    VersusMatrix,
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
    label,
    qualifier_name,
)

RESULT_BADGES = {
    "better": '<span class="badge ok">Better</span>',
    "worse": '<span class="badge worse">Worse</span>',
    "no clear difference": '<span class="badge even">No clear difference</span>',
}
MEASURES = {
    "retrieval": "Exact packets",
    "qualifier": "Both labels correct",
    "policy": "Pass rate",
}


def step_name(board: str, arm: str, is_preset: bool) -> str:
    if board == "retrieval":
        return label(arm)
    if board == "qualifier":
        return qualifier_name(arm)
    return f"Preset {arm}" if is_preset else POLICY_LABELS.get(arm, arm)


def tool_step_row(step: ToolStep) -> dict:
    """Return the display values of one tool step."""
    if step.pending is not None:
        return {"step": step.step, "pending": step.pending}
    if step.index is not None:
        timing = step.index
        return {
            "step": step.step,
            "without": "No index: exact scan in NumPy",
            "with": "sqlite-vec in the store file",
            "measure": f"Median query, ms, at {int(timing.size):,} records",
            "before_text": num(timing.before_ms, 1),
            "after_text": num(timing.after_ms, 1),
            "difference_text": (
                f"{timing.after_ms - timing.before_ms:+.1f} ms, "
                f"same top 3 in {timing.agreement:.0%}"
            ),
            "result_text": '<span class="muted-text">One run, no interval</span>',
        }
    assert step.without_arm is not None and step.with_arm is not None
    return {
        "step": step.step,
        "board": step.board,
        "without": step_name(step.board, step.without_arm, step.without_is_preset),
        "with": step_name(step.board, step.with_arm, step.with_is_preset),
        "measure": MEASURES[step.board],
        "result": step.result,
    }


def tool_step_rows(steps: list[ToolStep]) -> list[dict]:
    return [tool_step_row(step) for step in steps]


def versus_matrix(names: list[str], matrix: VersusMatrix) -> str:
    """Tool against tool: each cell is the row minus the column, paired by query."""
    split = matrix.split
    head = '<th style="text-align:left">Row minus column, pts</th>' + "".join(
        f"<th>{esc(name)}</th>" for name in names
    )

    body = []
    for row_name, line in zip(names, matrix.cells):
        cells = [f"<td>{esc(row_name)}</td>"]
        for col_name, cell in zip(names, line):
            if cell is None:
                cells.append('<td class="dv" style="color:var(--muted)">—</td>')
                continue
            result = cell.result
            if result is None:
                cells.append(f'<td class="dv">{NOT_RECORDED}</td>')
                continue
            outcome = cell.verdict
            d = result["difference"] * 100
            step = 1 if abs(d) < 5 else 2 if abs(d) < 15 else 3
            css = {"better": f"dv-p{step}", "worse": f"dv-n{step}"}.get(
                outcome or "", "dv-z"
            )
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


def tools_section(boards: ReportBoards | None) -> str:
    if not boards or not boards.memory_off_recorded:
        return pending(
            "Impact of each tool, offline",
            "Record the memory-off arm and per-query outcomes in the ledger.",
            "make screen && make leaderboard",
        )

    steps = tool_step_rows(boards.tool_steps)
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
            outcome = RESULT_BADGES[verdict(r)]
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

    retrieval_names = [label(r["arm"]) for r in boards.retrieval_matrix.rows]
    qualifier_names = [qualifier_name(r["arm"]) for r in boards.qualifier_matrix.rows]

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
lost.</p>{versus_matrix(retrieval_names, boards.retrieval_matrix)}</div>
<div class="card"><h3>Qualifiers: tool against tool</h3><p class="note">Prompts with both labels correct, on the test
split.</p>{versus_matrix(qualifier_names, boards.qualifier_matrix)}</div>"""
