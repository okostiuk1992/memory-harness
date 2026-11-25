"""Render the live sections: the impact of memory, the pooled live summary, and each paired run."""

from typing import Any

from memory_harness.reporting.domain.report_inputs import RunReport
from memory_harness.reporting.interface.report_charts import forest, ratio_chart
from memory_harness.reporting.interface.report_html import (
    NOT_RECORDED,
    esc,
    measure_table,
    pending,
    table,
)


def total(rows: list[dict], key: str) -> str:
    """Sum a per-task field. A run that lacks the field for any task did not record it."""
    values: list[Any] = [r.get(key) for r in rows]
    if not values or any(v is None for v in values):
        return NOT_RECORDED
    return f"{sum(values):,}"


def usage_rows(rows: list[dict], passed: int) -> list[tuple[str, str]]:
    """Token totals, and tokens per correct result. Failed attempts count toward the cost."""
    inp = sum(r["usage"]["input_tokens"] for r in rows)
    unc = sum(
        r["usage"]["input_tokens"] - r["usage"]["cached_input_tokens"] for r in rows
    )
    out = sum(r["usage"].get("output_tokens", 0) for r in rows)

    def per(value: int) -> str:
        return f"{value / passed:,.0f}" if passed else "—"

    return [
        ("Total Codex input tokens, including cached input", f"{inp:,}"),
        ("Uncached Codex input tokens", f"{unc:,}"),
        ("Total input per correct result", per(inp)),
        ("Uncached input per correct result", per(unc)),
        ("Output tokens per correct result", per(out)),
    ]


def time_rows(
    agent: list[float | None], memory: list[float | None], passed: int
) -> list[tuple[str, str]]:
    """Seconds per correct result. End-to-end time adds memory work before the agent starts."""
    if not agent or any(a is None for a in agent):
        return [
            ("Codex seconds per correct result", NOT_RECORDED),
            ("End-to-end seconds per correct result", NOT_RECORDED),
        ]
    if not passed:
        return [
            ("Codex seconds per correct result", "—"),
            ("End-to-end seconds per correct result", "—"),
        ]

    codex = sum(a for a in agent if a is not None)
    end_to_end = (
        NOT_RECORDED
        if any(m is None for m in memory)
        else f"{(codex + sum(m for m in memory if m is not None)) / passed:,.1f}"
    )

    return [
        ("Codex seconds per correct result", f"{codex / passed:,.1f}"),
        ("End-to-end seconds per correct result", end_to_end),
    ]


def impact_section(configs: list[tuple[str, dict]], live: list[RunReport]) -> str:
    if not configs or configs[0][0] != "Memory off":
        return pending(
            "Impact of memory",
            "Run a memory-off arm beside the memory configurations.",
            "make compare BASELINE=off CANDIDATE=<preset> SUITE=print ROUNDS=2",
        )
    off = configs[0][1]

    def cell(
        value: float | None, base: float | None, fmt: str, lower_better: bool
    ) -> str:
        if value is None:
            return NOT_RECORDED
        text = fmt.format(value)
        if base in (None, 0) or value is base:
            return text
        change = (value - base) / base * 100
        good = change < 0 if lower_better else change > 0
        color = "var(--good)" if good and abs(change) >= 1 else "var(--muted)"
        return f'{text} <span style="color:{color}">({change:+.0f}%)</span>'

    measures = [
        ("Correctness", None),
        (
            "Tasks passed",
            [
                f"{c['passed']}/{c['tasks']}"
                + (
                    ""
                    if c is off
                    else f' <span class="muted-text">({(c["rate"] - off["rate"]) * 100:+.0f} pts)</span>'
                )
                for _, c in configs
            ],
        ),
        ("Tokens", None),
        (
            "Total input per task, including cached",
            [
                cell(c["input_task"], off["input_task"], "{:,.0f}", True)
                for _, c in configs
            ],
        ),
        (
            "Total input per correct result",
            [
                cell(c["input_pass"], off["input_pass"], "{:,.0f}", True)
                for _, c in configs
            ],
        ),
        (
            "Uncached input per correct result",
            [
                cell(c["uncached_pass"], off["uncached_pass"], "{:,.0f}", True)
                for _, c in configs
            ],
        ),
        (
            "Output tokens per correct result",
            [
                cell(c["output_pass"], off["output_pass"], "{:,.0f}", True)
                for _, c in configs
            ],
        ),
        ("Speed", None),
        (
            "Codex seconds per task",
            [
                cell(c["seconds_task"], off["seconds_task"], "{:.1f}", True)
                for _, c in configs
            ],
        ),
        (
            "Classifier time before Codex, median ms",
            [cell(c["memory_ms"], None, "{:,.0f}", True) for _, c in configs],
        ),
        (
            "End-to-end seconds per correct result",
            [cell(c["e2e_pass"], off["e2e_pass"], "{:.1f}", True) for _, c in configs],
        ),
    ]

    head = "".join(f"<th>{esc(h)}</th>" for h in ["Measure", *[n for n, _ in configs]])
    body = []
    for name, values in measures:
        if values is None:
            body.append(
                f'<tr><td colspan="{len(configs) + 1}" style="text-align:left;font-weight:600;color:var(--ink2);padding-top:14px">{esc(name)}</td></tr>'
            )
        else:
            body.append(
                f"<tr><td>{esc(name)}</td>"
                + "".join(f"<td>{v}</td>" for v in values)
                + "</tr>"
            )
    table_html = f'<table class="measures"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'

    memory = configs[1:]
    charts = [
        (
            "Tasks passed",
            [
                (n, c["rate"], f"{n}: {c['passed']}/{c['tasks']} passed")
                for n, c in configs
            ],
            off["rate"],
            "{:.0%}",
            "higher is better",
        ),
        (
            "Uncached input per correct result",
            [
                (n, c["uncached_pass"], f"{n}: {c['uncached_pass']:,.0f} tokens")
                for n, c in configs
                if c["uncached_pass"]
            ],
            off["uncached_pass"],
            "{:,.0f}",
            "lower is better",
        ),
        (
            "End-to-end seconds per correct result",
            [
                (
                    n,
                    c["e2e_pass"],
                    f"{n}: {c['e2e_pass']:.1f} s, including the classifier",
                )
                for n, c in configs
                if c["e2e_pass"]
            ],
            off["e2e_pass"],
            "{:.1f} s",
            "lower is better",
        ),
    ]

    chart_html = "".join(
        f'<div class="card"><h3>{esc(t)}</h3>{ratio_chart(rows, ref, fmt, better)}</div>'
        for t, rows, ref, fmt, better in charts
    )

    paired = ""
    for run in live:
        data = run.data
        if data["presets"]["before"] == "off" and "paired_difference" in data:
            d = data["paired_difference"]
            parts = []
            for key, name in (
                ("pass_rate", "pass rate"),
                ("uncached_input_tokens", "uncached input per task"),
                ("input_tokens", "total input per task"),
            ):
                if key in d:
                    v = d[key]
                    scale, fmt = (
                        (100, "{:+.0f} pts") if key == "pass_rate" else (1, "{:+,.0f}")
                    )
                    parts.append(
                        f"{name} {fmt.format(v['difference'] * scale)} (95% {fmt.format(v['ci95'][0] * scale)} to {fmt.format(v['ci95'][1] * scale)})"
                    )
            paired += f'<p class="note">Paired run {esc(run.folder)}, {esc(data["presets"]["after"])} minus memory off: {esc("; ".join(parts))}.</p>'

    best = max(
        memory, key=lambda nc: (nc[1]["rate"], -(nc[1]["uncached_pass"] or 1e12))
    )

    def leader(key: str, lower: bool) -> tuple[str, dict]:
        rows = [nc for nc in memory if nc[1][key] is not None]
        return (min if lower else max)(rows, key=lambda nc: nc[1][key])

    top_rate = leader("rate", False)
    top_tokens = leader("uncached_pass", True)
    top_time = leader("e2e_pass", True)
    tiles = f"""<div class="tiles">
<div class="card tile"><div class="v">{(top_rate[1]["rate"] - off["rate"]) * 100:+.0f} pts</div>
<div class="l">Correctness: tasks passed</div><div class="n">{esc(top_rate[0])}: {top_rate[1]["passed"]}/{top_rate[1]["tasks"]}
vs {off["passed"]}/{off["tasks"]} with memory off</div></div>
<div class="card tile"><div class="v">{(top_tokens[1]["uncached_pass"] / off["uncached_pass"] - 1) * 100:+.0f}%</div>
<div class="l">Tokens: uncached input per correct result</div><div class="n">{esc(top_tokens[0])}:
{top_tokens[1]["uncached_pass"]:,.0f} vs {off["uncached_pass"]:,.0f} with memory off</div></div>
<div class="card tile"><div class="v">{(top_time[1]["e2e_pass"] / off["e2e_pass"] - 1) * 100:+.0f}%</div>
<div class="l">Speed: end-to-end seconds per correct result</div><div class="n">{esc(top_time[0])}:
{top_time[1]["e2e_pass"]:.1f} s vs {off["e2e_pass"]:.1f} s with memory off</div></div></div>"""

    return f"""
<h2 id="impact">Impact of memory</h2>
<p>A memory system earns its place in three ways: more tasks pass, each correct result costs fewer tokens, and each
correct result arrives sooner. The table compares each configuration with memory off on the same {off["tasks"]} live Codex
coding tasks. A correct result is a task that passed its independent check. Percentages in brackets are
changes against memory off; green marks an improvement.</p>
{tiles}
<div class="card">{table_html}
<p class="note">Read the per-passed-task rows. Memory adds context and lets Codex finish work that it would otherwise abandon,
so tokens and time per task can rise while tokens and time per correct result fall. Codex seconds exclude the classifier,
which runs before Codex starts; the end-to-end row adds it. Highest pass rate, then fewest uncached tokens per correct result:
{esc(best[0])}.</p>{paired}</div>
{chart_html}"""


PRESET_LABELS = {
    "off": "Memory off",
    "fixed": "Fixed retrieval",
    "learned": "Shipped domain mode",
    "learned-laya": "Domain mode with Laya",
    "harness-domain+keywords-filenames": "Module names",
    "harness-filenames+minilm-l6-fallback": "Embedder fallback",
    "harness-filenames+minilm-l6-guarded": "Guarded embedder fallback",
}


# Phase 4 sizes rounds so that the interval can exclude this relative harm.
HARM_MARGIN = 0.10


def live_gate(c: dict) -> tuple[str, str]:
    """Return the badge state and text of the Phase 4 gate for one pooled comparison."""
    change = c["difference"].get("uncached_input_per_success")
    passed = (c["baseline_stats"]["passed"], c["candidate_stats"]["passed"])
    if passed[1] < passed[0]:
        return "pending", "Fails: fewer tasks passed"
    if change is None:
        return "part", "Not decided: too few passed tasks for the ratio"
    low, high = change["ci95"]
    if low > 0:
        return "pending", "Fails: the interval shows an increase"
    if high < 0:
        return "ok", "Passes: the interval excludes any increase"
    if high < HARM_MARGIN:
        return "ok", f"Passes: the interval excludes a {HARM_MARGIN:.0%} increase"
    return "part", "Not decided: the interval includes harm"


def live_summary_section(summary: dict | None) -> str:
    """Draw each pooled paired difference with its 95% interval, and the table view."""
    if not summary or not summary["comparisons"]:
        return pending(
            "Pooled live comparisons",
            "No paired Codex comparison is pooled yet.",
            "make live-summary",
        )

    rows = summary["comparisons"]

    def name(c: dict) -> str:
        return f"{PRESET_LABELS.get(c['candidate'], c['candidate'])} vs {PRESET_LABELS.get(c['baseline'], c['baseline'])}"

    cost = [
        (
            f"{name(c)} (n={c['trials_per_arm']})",
            c["difference"]["uncached_input_per_success"]["relative_change"],
            *c["difference"]["uncached_input_per_success"]["ci95"],
        )
        for c in rows
        if c["difference"].get("uncached_input_per_success")
    ]
    passes = [
        (
            f"{name(c)} (n={c['trials_per_arm']})",
            c["difference"]["pass_rate"]["difference"],
            *c["difference"]["pass_rate"]["ci95"],
        )
        for c in rows
    ]

    def bounds(items: list[tuple[str, float, float, float]]) -> tuple[float, float]:
        low = min(min(i[2] for i in items), -HARM_MARGIN)
        high = max(max(i[3] for i in items), HARM_MARGIN)
        return low - 0.05, high + 0.05

    cost_chart = forest(
        cost,
        *bounds(cost),
        "Uncached input per verified success, relative change",
        tick=lambda v: f"{v:+.0%}",
        tip=lambda n, m, a, b: (
            f"{n}: {m:+.1%} uncached input per verified success, 95% interval {a:+.1%} to {b:+.1%}"
        ),
    )
    pass_chart = forest(
        passes,
        *bounds(passes),
        "Pass rate, difference",
        tick=lambda v: f"{v * 100:+.0f} pts",
        tip=lambda n, m, a, b: (
            f"{n}: {m * 100:+.1f} pts pass rate, 95% interval {a * 100:+.1f} to {b * 100:+.1f}"
        ),
    )

    body = []
    for c in rows:
        change = c["difference"].get("uncached_input_per_success")
        state, verdict = live_gate(c)
        p = c["difference"]["pass_rate"]
        body.append(
            [
                esc(PRESET_LABELS.get(c["baseline"], c["baseline"])),
                esc(PRESET_LABELS.get(c["candidate"], c["candidate"])),
                esc(", ".join(c["suites"])),
                f"{c['rounds']} round{'s' if c['rounds'] != 1 else ''}, {c['tasks']} tasks, {c['trials_per_arm']} per arm",
                f"{c['baseline_stats']['passed']}/{c['trials_per_arm']} → {c['candidate_stats']['passed']}/{c['trials_per_arm']}",
                f"{p['difference'] * 100:+.1f} pts ({p['ci95'][0] * 100:+.1f} to {p['ci95'][1] * 100:+.1f})",
                f"{change['relative_change']:+.1%} ({change['ci95'][0]:+.1%} to {change['ci95'][1]:+.1%})"
                if change
                else NOT_RECORDED,
                f"{c['lookups_per_task']['baseline']:.2f} → {c['lookups_per_task']['candidate']:.2f}"
                if c["lookups_per_task"]
                else NOT_RECORDED,
                f'<span class="badge {state}">{esc(verdict)}</span>',
            ]
        )

    return f"""<p>Each comparison pools every round of <code>make compare</code> for one pair of presets. The Phase 4 gate needs
no loss of accuracy, and a 95% interval for uncached input per verified success that excludes harm. Failed attempts keep
their cost. The intervals resample tasks and keep the repeats of a task together, so a suite with few tasks gives wide
intervals. Source: <code>results/live-summary.json</code>, from <code>benchmarks/live_summary.py</code>.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr));gap:12px">
<div class="card">{cost_chart}<p class="note">A point left of zero means less uncached input for each verified success.
The gate treats an increase of {HARM_MARGIN:.0%} or more as harm.</p></div><div class="card">{pass_chart}</div></div>
{table(["Baseline", "Candidate", "Suites", "Size", "Passed", "Pass rate (95%)", "Uncached input per verified success (95%)", "Lookups per task", "Phase 4 gate"], body)}"""


def live_section(runs: list[RunReport]) -> str:
    if not runs:
        return pending(
            "Paired live runs",
            "No paired Codex comparison exists yet.",
            "make compare BASELINE=learned CANDIDATE=<preset> SUITE=print ROUNDS=2",
        )

    cards = []
    for run in runs:
        data = run.data
        columns: list[str] = []
        measures: dict[str, list[str]] = {}
        for arm in ("before", "after"):
            s = data["scores"][arm]
            cases = [c for pair in data["pairs"] for c in pair[arm]["cases"]]
            columns.append(data["presets"][arm])
            values = [
                (
                    "Memory records returned at task start",
                    f"{sum(len(c['initial']) for c in cases):,}",
                ),
                (
                    "Initial memory text, in characters",
                    total(cases, "initial_context_chars"),
                ),
                (
                    "Follow-up memory searches",
                    f"{sum(call['tool'] == 'recall' for c in cases for call in c['calls']):,}",
                ),
                (
                    "Searches after every required rule arrived",
                    f"{s['recalls_after_rules']:,}",
                ),
                (
                    "Tasks that needed memory and received every rule",
                    f"{s['received_all']}/{s['requiring_memory']}",
                ),
                *usage_rows(cases, s["passed"]),
                *time_rows(
                    [c.get("seconds") for c in cases],
                    [
                        None if c.get("memory_ms") is None else c["memory_ms"] / 1000
                        for c in cases
                    ],
                    s["passed"],
                ),
                ("Tasks passed", f"{s['passed']}/{s['trials']}"),
            ]

            for key, value in values:
                measures.setdefault(key, []).append(value)

        diff = data.get("paired_difference", {}).get("uncached_input_tokens")
        note = ""
        if diff:
            verdict = (
                "The interval excludes zero."
                if diff["ci_excludes_zero"]
                else "The interval includes zero, so this run shows no clear difference."
            )
            note = (
                f'<p class="note">Paired difference in uncached input per task ({esc(columns[1])} minus {esc(columns[0])}): '
                f"{diff['difference']:+,.0f} tokens, 95% interval {diff['ci95'][0]:+,.0f} to {diff['ci95'][1]:+,.0f}. {verdict}</p>"
            )

        suites = sorted({pair["before"]["suite"] for pair in data["pairs"]})
        cards.append(
            f'<div class="card"><h3>{esc(run.folder)} · {esc(", ".join(suites))} suite · '
            f"{data['scores']['before']['trials']} tasks per arm</h3>{measure_table(columns, list(measures.items()))}{note}</div>"
        )

    return (
        '<p><span class="badge part">Early evidence</span> These paired runs have few tasks per arm. They show the '
        "workflow and the direction of an effect, not its size. Phase 4 of the plan repeats them with at least two "
        "rounds per suite.</p>" + "".join(cards)
    )
