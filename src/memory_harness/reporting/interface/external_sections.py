"""Render the comparisons with other memory systems: Stage A, Phases 7, 9, and 10, and the early runs."""

import statistics

from memory_harness.reporting.domain.report_inputs import RunReport
from memory_harness.reporting.interface.live_sections import (
    HARM_MARGIN,
    time_rows,
    usage_rows,
)
from memory_harness.reporting.interface.report_charts import forest
from memory_harness.reporting.interface.report_html import (
    NOT_RECORDED,
    esc,
    measure_table,
    pending,
    table,
)

STAGE_A_LABELS = {
    "frozen": "Frozen, no catalog",
    "frozen-catalog": "Frozen + generated catalog",
    "frozen-notes": "Frozen recall + notes",
    "off": "Memory off",
    "notes": "Generated notes",
    "full-history": "Full history",
    "harness-notes": "Notes from the harness",
    "skill-notes": "Notes through the skill",
    "learned-keywords": "Keyword rules with UCB",
    "package-notes-8": "Package notes, 8 commits",
    "package-skill": "Package skill",
}


# The charts use short names, so the label column stays narrow on a phone.
STAGE_A_SHORT = {
    "frozen": "Frozen",
    "frozen-catalog": "Catalog",
    "frozen-notes": "Frozen+notes",
    "off": "Off",
    "notes": "Notes",
    "full-history": "Full history",
    "harness-notes": "Harness notes",
    "skill-notes": "Skill notes",
    "learned-keywords": "Keywords, UCB",
    "package-notes-8": "Package 8",
    "package-skill": "Package skill",
}


def stage_a_section(summary: dict | None, intro: str | None = None) -> str:
    """Draw the pass rates and paired differences with 95% intervals, and the tables.

    Stage A and Phase 7 share this layout. Phase 7 passes its own introduction.
    """
    if not summary or not summary["summary"]:
        return pending(
            "Stage A",
            "No Stage A VibeMemBench run is pooled yet.",
            "make stage-a-summary",
        )

    arms, stats = summary["arms"], summary["summary"]
    n = len(summary["common_cases"])
    repeated = summary.get("attempts") == "all"

    def arm_name(arm: str) -> str:
        return STAGE_A_LABELS.get(arm, arm)

    rates = forest(
        [
            (arm_name(a), stats[a]["verified_rate"], *stats[a]["verified_rate_ci95"])
            for a in arms
        ],
        0.0,
        1.0,
        f"Verified fixes on the {n} cases that every arm ran",
        tick=lambda v: f"{v:.0%}",
        tip=lambda name, m, a, b: (
            f"{name}: {m:.0%} verified, 95% interval {a:.0%} to {b:.0%}"
        ),
    )
    pairs = summary["pairs"]

    def short(arm: str) -> str:
        return STAGE_A_SHORT.get(arm, arm)

    def pair_name(p: dict) -> str:
        return f"{short(p['candidate'])} vs {short(p['baseline'])} (n={p['cases']})"

    differences = forest(
        [
            (pair_name(p), p["pass_rate"]["difference"], *p["pass_rate"]["ci95"])
            for p in pairs
        ],
        -0.5,
        0.5,
        "Verified fixes, paired difference",
        tick=lambda v: f"{v * 100:+.0f} pts",
        tip=lambda name, m, a, b: (
            f"{name}: {m * 100:+.1f} pts, 95% interval {a * 100:+.1f} to {b * 100:+.1f}"
        ),
    )

    costed = [p for p in pairs if p["uncached_input_per_verified"]]
    cost_chart = (
        forest(
            [
                (
                    f"{short(p['candidate'])} vs {short(p['baseline'])} (n={p['cost_cases']})",
                    p["uncached_input_per_verified"]["relative_change"],
                    *p["uncached_input_per_verified"]["ci95"],
                )
                for p in costed
            ],
            min(-0.5, min(p["uncached_input_per_verified"]["ci95"][0] for p in costed)),
            max(0.5, max(p["uncached_input_per_verified"]["ci95"][1] for p in costed)),
            "Uncached input per verified fix, relative change",
            tick=lambda v: f"{v:+.0%}",
            tip=lambda name, m, a, b: (
                f"{name}: {m:+.1%} uncached input per verified fix, 95% interval {a:+.1%} to {b:+.1%}"
            ),
        )
        if costed
        else ""
    )

    def cost(a: str) -> str:
        value = stats[a]["uncached_input_per_verified"]
        if value is None:
            return "—"
        mark = "≥ " if stats[a]["cost_is_lower_bound"] else ""
        return f"{mark}{value:,.0f}"

    def cost_ci(a: str) -> str:
        ci = stats[a]["uncached_input_per_verified_ci95"]
        return f"{ci[0]:,.0f}–{ci[1]:,.0f}" if ci else "—"

    def route(a: str, key: str) -> str:
        r = stats[a]["routing"]
        return f"{r[key]}/{r['recorded']}" if r else "—"

    measures = [
        ("Cases", [f"{stats[a]['cases']}" for a in arms]),
        *(
            [("Attempts", [f"{stats[a]['attempts']}" for a in arms])]
            if repeated
            else []
        ),
        (
            "Verified fixes",
            [
                f"{stats[a]['verified']}/{stats[a].get('attempts', stats[a]['cases'])}"
                for a in arms
            ],
        ),
        (
            "Verified rate, 95% interval",
            [
                f"{stats[a]['verified_rate_ci95'][0]:.0%}–{stats[a]['verified_rate_ci95'][1]:.0%}"
                for a in arms
            ],
        ),
        (
            "Tests pass at any token cost",
            [f"{stats[a]['passed_tests_ignoring_budget']}" for a in arms],
        ),
        ("Over the token budget", [f"{stats[a]['budget_exceeded']}" for a in arms]),
        ("Solver time limit reached", [f"{stats[a]['solver_timeouts']}" for a in arms]),
        ("Uncached input per verified fix", [cost(a) for a in arms]),
        ("Uncached input per verified fix, 95% interval", [cost_ci(a) for a in arms]),
        (
            "End-to-end seconds per verified fix",
            [
                f"{stats[a]['end_to_end_seconds_per_verified']:,.0f}"
                if stats[a].get("end_to_end_seconds_per_verified")
                else "—"
                for a in arms
            ],
        ),
        (
            "End-to-end seconds per verified fix, 95% interval",
            [
                "–".join(
                    f"{v:,.0f}"
                    for v in stats[a]["end_to_end_seconds_per_verified_ci95"]
                )
                if stats[a].get("end_to_end_seconds_per_verified_ci95")
                else "—"
                for a in arms
            ],
        ),
        (
            "Memory lookup, median seconds",
            [
                f"{stats[a]['lookup_seconds_median']:.2f}"
                if stats[a].get("lookup_seconds_median") is not None
                else "—"
                for a in arms
            ],
        ),
        (
            "Memory text, mean UTF-8 bytes",
            [f"{stats[a]['memory_utf8_bytes_mean']:,.0f}" for a in arms],
        ),
        ("Cases with a domain catalog", [route(a, "with_catalog") for a in arms]),
        ("Cases with a domain scope", [route(a, "domain_scoped") for a in arms]),
        (
            "Vector records delivered",
            [
                f"{stats[a]['routing']['vector_records']}"
                if stats[a]["routing"]
                else "—"
                for a in arms
            ],
        ),
    ]

    def per_arm(key: str, title: str, unit: str, scale: float, digits: str) -> str:
        """Draw one per-verified-fix measure for each arm, with its 95% interval."""
        rows = [
            (
                short(a),
                stats[a][key] / scale,
                *(v / scale for v in stats[a][f"{key}_ci95"]),
            )
            for a in arms
            if stats[a].get(key) and stats[a].get(f"{key}_ci95")
        ]
        if not rows:
            return ""
        high = max(r[3] for r in rows) * 1.05
        return forest(
            rows,
            0.0,
            high,
            title,
            tick=lambda v: f"{v:{digits}}{unit}",
            tip=lambda name, m, a, b: (
                f"{name}: {m:{digits}}{unit} per verified fix, 95% interval {a:{digits}}{unit} to {b:{digits}}{unit}"
            ),
        )

    token_chart = per_arm(
        "uncached_input_per_verified",
        "Uncached input per verified fix",
        "k",
        1000,
        ",.0f",
    )
    time_chart = per_arm(
        "end_to_end_seconds_per_verified",
        "End-to-end seconds per verified fix",
        " s",
        1,
        ",.0f",
    )

    pair_rows = []
    for p in pairs:
        c = p["uncached_input_per_verified"]
        r = p["pass_rate"]
        pair_rows.append(
            [
                esc(arm_name(p["baseline"])),
                esc(arm_name(p["candidate"])),
                f"{p['cases']}",
                f"{p['baseline_only']} / {p['candidate_only']}",
                f"{r['difference'] * 100:+.1f} pts ({r['ci95'][0] * 100:+.1f} to {r['ci95'][1] * 100:+.1f})",
                f"{c['relative_change']:+.1%} ({c['ci95'][0]:+.1%} to {c['ci95'][1]:+.1%}), {p['cost_cases']} cases"
                if c
                else NOT_RECORDED,
            ]
        )
    excluded = [
        [
            esc(name),
            esc(g["status"]),
            esc(str(g["passed_match"])),
            esc(str(g["exit_code"])),
        ]
        for name, g in summary["excluded"].items()
    ]

    partial = [
        a for a in arms if summary["arm_cases"][a] != max(summary["arm_cases"].values())
    ]
    counts = ", ".join(f"{arm_name(a)} {summary['arm_cases'][a]}" for a in arms)
    partial_note = (
        f'<p class="note">The arms ran different numbers of cases: {esc(counts)}. '
        "The table and the first chart use only the cases that every arm ran. Each paired comparison uses the cases that both arms ran.</p>"
        if partial
        else ""
    )

    budget = summary["budget"]
    better = (
        "Cases better for the baseline / the candidate"
        if repeated
        else "Only baseline / only candidate verified"
    )
    intro = (
        intro
        or f"""<p><span class="badge part">Review required</span> Stage A runs the frozen configuration and plain baselines on
{n} VibeMemBench cases from different repositories. Each arm makes one attempt per case, with at most
{budget["memory_utf8_bytes"]:,} bytes of memory, {budget["solver_seconds"]} solver seconds, and
{budget["solver_uncached_input_tokens"]:,} uncached input tokens. A fix counts only when the upstream tests pass within that
budget. A timeout reports no tokens, so its cost counts as zero and the arm cost is a lower bound (≥). The paired cost
change leaves out the cases where either arm timed out. The intervals resample cases. The catalog arm uses a catalog that
<code>build_catalog.py</code> generated from the base checkout, and no person reviewed it. Source:
<code>results/stage-a-summary.json</code>, from <code>benchmarks/stage_a_summary.py</code>.</p>"""
    )

    return f"""{intro}
{partial_note}
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr));gap:12px">
<div class="card">{rates}</div><div class="card">{differences}<p class="note">A point right of zero means more verified
fixes than the baseline.</p></div>{f'<div class="card">{cost_chart}<p class="note">A point left of zero means less uncached input for each verified fix.</p></div>' if cost_chart else ""}
{f'<div class="card">{token_chart}<p class="note">A timeout counts zero tokens, so these values are lower bounds.</p></div>' if token_chart else ""}
{f'<div class="card">{time_chart}<p class="note">Solver seconds plus the memory lookup. A timeout counts the full solver limit.</p></div>' if time_chart else ""}</div>
<div class="card" style="overflow-x:auto">{measure_table([arm_name(a) for a in arms], measures)}</div>
{table(["Baseline", "Candidate", "Cases", better, "Verified fixes (95%)", "Uncached input per verified fix (95%)"], pair_rows, "Paired comparisons, table view")}
{table(["Case", "Gold result", "Expected tests match", "Container exit code"], excluded, f"{len(excluded)} cases left out because the gold patch did not pass") if excluded else ""}"""


def phase7_gate(pair: dict, baseline: str = "the notes alone") -> tuple[str, str]:
    """Return the badge state and text of a notes gate: frozen-notes against notes in Phase 7.

    Phase 9 uses the same gate for harness-notes against the keyword rules with UCB.
    """
    change = pair["uncached_input_per_verified"]
    if pair["pass_rate"]["difference"] < 0:
        verdict = f"Fails: fewer verified fixes than {baseline}"
        if change and change["ci95"][0] > 0:
            verdict += ", and the cost interval is above zero"
        return "pending", verdict
    if change is None:
        return "part", "Not decided: too few verified fixes for the cost ratio"
    if change["ci95"][0] > 0:
        return "pending", "Fails: the cost interval is above zero"
    if change["ci95"][1] < HARM_MARGIN:
        return "ok", f"Passes: the cost interval excludes a {HARM_MARGIN:.0%} increase"
    return "part", "Not decided: the cost interval includes harm"


def phase7_section(summary: dict | None) -> str:
    """Show the Phase 7 comparison of the notes, the frozen recall, and the two together."""
    if not summary or not summary["summary"]:
        return pending(
            "Phase 7",
            "No Phase 7 attempt is pooled yet.",
            "make phase7-summary",
        )

    gate = next(
        (
            p
            for p in summary["pairs"]
            if (p["baseline"], p["candidate"]) == ("notes", "frozen-notes")
        ),
        None,
    )
    state, verdict = phase7_gate(gate) if gate else ("part", "Not decided")

    attempts = sorted(
        {v["attempts"] // v["cases"] for v in summary["summary"].values()}
    )
    intro = f"""<p><span class="badge {state}">{esc(verdict)}</span> Phase 7 asks whether the frozen recall adds
anything to the generated notes. The <code>frozen-notes</code> arm sends the frozen recall first and then the notes, within
the same {summary["budget"]["memory_utf8_bytes"]:,} bytes. Each arm ran {", ".join(map(str, attempts))} attempts on each of
{len(summary["common_cases"])} cases. Attempt 1 of the notes and the frozen arm is the Stage A run. The gate needs at least
as many verified fixes as the notes alone and a 95% cost interval below +{HARM_MARGIN:.0%}. The intervals resample cases with
all their attempts. Source: <code>results/phase7-summary.json</code>, from <code>make phase7-summary</code>.</p>"""

    return stage_a_section(summary, intro)


def phase9_section(summary: dict | None) -> str:
    """Show the Phase 9 comparison of the notes from the harness, the notes skill, and the keyword rules with UCB."""
    if not summary or not summary["summary"]:
        return pending(
            "Phase 9",
            "No Phase 9 attempt is pooled yet.",
            "make phase9-summary",
        )

    gate = next(
        (
            p
            for p in summary["pairs"]
            if (p["baseline"], p["candidate"]) == ("learned-keywords", "harness-notes")
        ),
        None,
    )
    state, verdict = (
        phase7_gate(gate, "the keyword rules with UCB")
        if gate
        else ("part", "Not decided")
    )

    attempts = sorted(
        {v["attempts"] // v["cases"] for v in summary["summary"].values()}
    )
    intro = f"""<p><span class="badge {state}">{esc(verdict)}</span> Phase 9 asks whether notes from the git history
can be the start context of a repository without a domain catalog. The <code>harness-notes</code> arm runs
<code>project-memory notes</code> with the issue text and sends its output, within
{summary["budget"]["memory_utf8_bytes"]:,} bytes. The <code>skill-notes</code> arm gives the solver a skill that runs the
same command, and the harness sends no memory. Each arm ran {", ".join(map(str, attempts))} attempts on each of
{len(summary["common_cases"])} cases, with an isolated solver home. The gate compares <code>harness-notes</code> with
<code>learned-keywords</code>: the keyword rules, the UCB policy, and the learned first lookup, with lexical retrieval. It needs at least as many verified fixes and a 95% cost interval below +{HARM_MARGIN:.0%}. The intervals
resample cases with all their attempts. Source: <code>results/phase9-summary.json</code>, from
<code>make phase9-summary</code>.</p>"""

    return stage_a_section(summary, intro)


def phase10_section(summary: dict | None) -> str:
    """Show the Phase 10 comparison of the git-notes-memory package with the harness notes."""
    if not summary or not summary["summary"]:
        return pending(
            "Phase 10",
            "No Phase 10 attempt is pooled yet.",
            "make phase10-summary",
        )

    gate = next(
        (
            p
            for p in summary["pairs"]
            if (p["baseline"], p["candidate"]) == ("harness-notes", "package-notes-8")
        ),
        None,
    )
    state, verdict = (
        phase7_gate(gate, "the harness notes") if gate else ("part", "Not decided")
    )

    attempts = sorted(
        {v["attempts"] // v["cases"] for v in summary["summary"].values()}
    )
    intro = f"""<p><span class="badge {state}">{esc(verdict)}</span> Phase 10 asks whether the git-notes-memory
package can replace the notes of the harness. The <code>package-notes-8</code> arm runs the package script with the issue
text and 8 commits, and sends its output within {summary["budget"]["memory_utf8_bytes"]:,} bytes. The
<code>package-skill</code> arm installs the package skill, and the harness sends no memory. The other arms are the Phase 9
attempts. Each arm ran {", ".join(map(str, attempts))} attempts on each of {len(summary["common_cases"])} cases, with an
isolated solver home. The gate compares <code>package-notes-8</code> with <code>harness-notes</code>. It needs at least as
many verified fixes and a 95% cost interval below +{HARM_MARGIN:.0%}. Source: <code>results/phase10-summary.json</code>,
from <code>make phase10-summary</code>.</p>"""

    return stage_a_section(summary, intro)


def external_section(runs: list[RunReport]) -> str:
    if not runs:
        return pending(
            "External comparison",
            "No VibeMemBench comparison exists yet.",
            "poetry run python benchmarks/vibemembench.py run runs/vibemembench-01 ...",
        )

    cards, skipped = [], []
    for run in runs:
        data = run.data
        arms = list(data["summary"])

        # An aborted run leaves arms with different cases. Its numbers compare nothing, so the report names it only.
        cases = [
            frozenset(r["case"] for r in data["results"] if r["arm"] == arm)
            for arm in arms
        ]
        if not cases or not cases[0] or len(set(cases)) > 1:
            skipped.append(run.folder)
            continue

        measures: dict[str, list[str]] = {}
        for arm in arms:
            s = data["summary"][arm]
            rows = [r for r in data["results"] if r["arm"] == arm]
            done = [r for r in rows if r.get("usage")]
            lookups = sorted(
                r["memory"]["recall_seconds"]
                for r in rows
                if (r.get("memory") or {}).get("recall_seconds") is not None
            )
            prep = [
                r["memory"]["prepare_seconds"]
                for r in rows
                if (r.get("memory") or {}).get("prepare_seconds") is not None
            ]
            extraction = [
                ((r.get("memory") or {}).get("retain_usage") or {}).get("input_tokens")
                for r in rows
            ]

            values = [
                ("Cases", f"{len({r['case'] for r in rows})}"),
                (
                    "Memory text per case, mean UTF-8 bytes",
                    f"{sum(r.get('memory_utf8_bytes') or 0 for r in rows) / len(rows):,.0f}"
                    if rows
                    else "—",
                ),
                (
                    "Memory lookup, median seconds",
                    f"{lookups[len(lookups) // 2]:.2f}" if lookups else NOT_RECORDED,
                ),
                (
                    "Extraction model input tokens",
                    f"{sum(e for e in extraction if e):,}"
                    if any(extraction)
                    else "none",
                ),
                (
                    "Memory preparation, mean seconds per case",
                    f"{statistics.fmean(prep):,.1f}" if prep else NOT_RECORDED,
                ),
                *(usage_rows(done, s["verified"]) if done else []),
                *(
                    time_rows(
                        [r.get("seconds") for r in done],
                        [(r.get("memory") or {}).get("recall_seconds") for r in done],
                        s["verified"],
                    )
                    if done
                    else []
                ),
                ("Solver runs completed", f"{s['completed_solvers']}/{len(rows)}"),
                ("Verified fixes", f"{s['verified']}/{len(rows)}"),
            ]

            for key, value in values:
                measures.setdefault(key, []).append(value)

        width = max(len(v) for v in measures.values())
        rows_out = [(k, v + ["—"] * (width - len(v))) for k, v in measures.items()]
        cards.append(
            f'<div class="card"><h3>{esc(run.folder)}</h3>{measure_table(arms, rows_out)}</div>'
        )

    return (
        '<p><span class="badge part">Early evidence</span> The existing VibeMemBench runs compare the learned keyword '
        "configuration with Hindsight on at most three cases. One verified fix more or less changes every number here. "
        "Codex token totals exclude the extraction model, which the table lists separately. End-to-end seconds add the "
        "memory lookup to the Codex time. They exclude memory preparation, which a project pays once for its history and "
        "not for each task; the preparation row shows it. Phase 5 freezes the selected "
        "configuration and adds Mem0, Letta or Zep, and the plain baselines on at least 30 cases.</p>"
        + "".join(cards)
        + (
            f'<p class="note">Skipped incomplete runs, where the arms did not run the same cases: {esc(", ".join(skipped))}.</p>'
            if skipped
            else ""
        )
    )
