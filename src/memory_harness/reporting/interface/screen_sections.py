"""Render the offline screen sections: retrieval and qualifier finalists, indexes, and the policy simulation."""

from memory_harness.reporting.domain import leaderboard
from memory_harness.reporting.domain.report_picks import (
    RETRIEVAL_FAMILIES,
    dev_pick,
    retrieval_family,
)
from memory_harness.reporting.interface.report_charts import forest, heatmap, line_chart
from memory_harness.reporting.interface.report_html import (
    NOT_RECORDED,
    NOT_RUN_LIVE,
    esc,
    finalist_table,
    legend,
    num,
    pct,
    table,
)
from memory_harness.reporting.interface.report_labels import (
    POLICY_LABELS,
    QUAL_METRICS,
    TYPE_LABELS,
    label,
)


def chars_per_exact(chars: float | None, exact: float | None) -> str:
    """Memory text per correct packet. Both values average over the same queries, so their ratio is exact."""
    if chars is None:
        return NOT_RECORDED
    return f"{chars / exact:,.0f}" if exact else "—"


def live_cells(live: dict[str, dict], arm: str) -> tuple[str, str]:
    row = live.get(arm)
    if row is None:
        return NOT_RUN_LIVE, NOT_RUN_LIVE
    return (
        num(row["uncached_per_correct"], 0),
        num(row["seconds_per_correct"], 1)
        if row["seconds_per_correct"] is not None
        else NOT_RECORDED,
    )


CHANGE_KEYS = ("test_exact", "test_complete")


def retrieval_finalists(report: dict, ledger: dict | None = None) -> str:
    scores, detail = report["scores"], report["detail"]
    groups: dict[str, list[str]] = {}
    for arm in scores:
        groups.setdefault(retrieval_family(arm), []).append(arm)

    def dev_value(arm: str) -> tuple:
        dev = detail[arm]["dev"]["all"]
        return (dev["exact"], -dev["extra_per_query"])

    picks = [
        (f, dev_pick(groups[f], dev_value)) for f in RETRIEVAL_FAMILIES if f in groups
    ]

    def no_memory(arm: str) -> str:
        test = detail[arm]["test"]
        parts = [
            (test[t]["queries"], test[t]["none_abstained"])
            for t in ("none", "none_related")
            if t in test
        ]
        count = sum(n for n, _ in parts)
        return pct(sum(n * v for n, v in parts) / count) if count else "—"

    off = scores.get(leaderboard.MEMORY_OFF)

    def value(arm: str, key: str, kind: str) -> str:
        v = scores[arm].get(key)
        if v is None:
            return NOT_RECORDED if kind != "pct" else "—"
        text = (
            pct(v)
            if kind == "pct"
            else num(v, 2 if kind == "n2" else 3 if kind == "ms" else 0)
        )
        if (
            kind == "pct"
            and off
            and arm != leaderboard.MEMORY_OFF
            and key in CHANGE_KEYS
        ):
            base = off.get(key)
            if base is not None:
                change = (v - base) * 100
                color = "var(--good)" if change >= 1 else "var(--muted)"
                text += f' <span style="color:{color}">({change:+.0f} pts)</span>'
        return text

    rows = [
        (
            "Memory records returned per query",
            [value(a, "test_records_per_query", "n2") for _, a in picks],
        ),
        (
            "Memory text per query, in characters",
            [value(a, "test_context_chars_per_query", "n0") for _, a in picks],
        ),
        ("Exact packets", [value(a, "test_exact", "pct") for _, a in picks]),
        (
            "Queries with every required record",
            [value(a, "test_complete", "pct") for _, a in picks],
        ),
        (
            "Extra records per query",
            [value(a, "test_extra_per_query", "n2") for _, a in picks],
        ),
        (
            "Paraphrase queries complete",
            [value(a, "test_paraphrase_complete", "pct") for _, a in picks],
        ),
        (
            "Two-domain queries complete",
            [value(a, "test_multi_complete", "pct") for _, a in picks],
        ),
        ("No-memory tasks left empty", [no_memory(a) for _, a in picks]),
        ("Median lookup, ms", [value(a, "median_lookup_ms", "ms") for _, a in picks]),
        (
            "Memory characters per exact packet",
            [
                chars_per_exact(
                    scores[a].get("test_context_chars_per_query"),
                    scores[a]["test_exact"],
                )
                for _, a in picks
            ],
        ),
    ]

    live = leaderboard.live_outcomes(ledger) if ledger else {}
    rows.append(
        (
            "Live: uncached input per correct result",
            [live_cells(live, a)[0] for _, a in picks],
        )
    )
    rows.append(
        (
            "Live: end-to-end seconds per correct result",
            [live_cells(live, a)[1] for _, a in picks],
        )
    )

    return finalist_table([(f, label(a)) for f, a in picks], rows)


QUALIFIER_FAMILIES = [
    ("keywords", "Shipped keywords"),
    ("keywords-filenames", "Keywords + module names"),
    ("centroid-", "Embedding classifier"),
    ("laya", "Laya"),
    ("llm", "Local LLM"),
]


def qualifier_finalists(report: dict, retrieval: dict) -> str:
    scores, detail = report["scores"], report["detail"]
    groups: dict[str, list[str]] = {}
    for arm in scores:
        if arm == "none":
            groups["No qualifier"] = ["none"]
            continue
        family = next(
            (
                name
                for prefix, name in QUALIFIER_FAMILIES
                if arm == prefix
                or (prefix.endswith("-") and arm.startswith(prefix))
                or (prefix == "laya" and arm.startswith("laya"))
            ),
            "Other typed decision model",
        )
        groups.setdefault(family, []).append(arm)
    order = (
        ["No qualifier"]
        + [name for _, name in QUALIFIER_FAMILIES]
        + ["Other typed decision model"]
    )

    def dev_value(arm: str) -> tuple:
        dev = detail[arm]["dev"]["all"]
        return (dev["both"], dev["scope_accuracy"])

    picks = [(f, dev_pick(groups[f], dev_value)) for f in order if f in groups]
    downstream = retrieval["scores"]

    def retrieval_exact(arm: str) -> str:
        key = "harness-domain" if arm == "keywords" else f"harness-domain+{arm}"
        return pct(downstream[key]["test_exact"]) if key in downstream else NOT_RECORDED

    none = scores.get("none")

    def with_change(arm: str, key: str) -> str:
        v = scores[arm].get(key)
        if v is None or none is None or arm == "none" or none.get(key) is None:
            return pct(v)
        change = (v - none[key]) * 100
        color = "var(--good)" if change >= 1 else "var(--muted)"
        return f'{pct(v)} <span style="color:{color}">({change:+.0f} pts)</span>'

    rows = [
        (name, [with_change(a, key) for _, a in picks]) for key, name in QUAL_METRICS
    ]
    rows.append(
        ("Retrieval exact with these labels", [retrieval_exact(a) for _, a in picks])
    )
    rows.append(
        (
            "Median label time, ms",
            [num(scores[a].get("median_label_ms"), 1) for _, a in picks],
        )
    )
    return finalist_table(picks, rows)


def retrieval_section(
    report: dict, source: str, ledger: dict | None, pending_models: str
) -> str:
    """Show the retrieval finalists and where each arm succeeds by query type."""
    order = (
        [r["arm"] for r in leaderboard.ranked(ledger, "retrieval")] if ledger else []
    )
    arms = [a for a in order if a in report["scores"]] + [
        a for a in report["scores"] if a not in order
    ]

    types = [t for t in TYPE_LABELS if t in report["detail"][arms[0]]["test"]]
    values = {}
    for a in arms:
        detail = report["detail"][a]["test"]
        for t in types:
            row = detail.get(t, {})
            values[(a, TYPE_LABELS[t])] = (
                row.get("none_abstained")
                if t.startswith("none")
                else row.get("complete")
            )

    heat = heatmap(arms, [TYPE_LABELS[t] for t in types], values, "on the test split")
    heat_table = table(
        ["Arm", *[TYPE_LABELS[t] for t in types]],
        [
            [esc(label(a)), *[pct(values[(a, TYPE_LABELS[t])]) for t in types]]
            for a in arms
        ],
    )

    return f"""
<h2 id="retrieval">Retrieval</h2>
<p>Each arm returns the records that it would put in the memory packet, at most three. <strong>Exact</strong> means the
packet holds every required record and nothing else; on a task that needs no memory, an empty packet is exact.
<strong>Complete</strong> ignores extra records. Source: <code>{esc(source)}</code>.</p>
<div class="card"><h3>Finalists</h3><p class="note">Each column is the best arm of one family on the dev split. Points
in brackets are changes against memory off. The
values come from the test split. The shipped domain mode is the baseline, and the true-domain arm is a ceiling, not a
candidate. The live rows fill in when a live preset carries the same name as the arm.</p>{retrieval_finalists(report, ledger)}</div>
{pending_models}
<div class="card"><h3>Where each arm succeeds, by query type</h3>
<p class="note">Rows follow the leaderboard order. Cells show the complete rate on the test split for queries that need
memory, and the abstention rate for the two no-memory types. Read the paraphrase column first: a lexical arm cannot match
words that differ from the record. Then read the two no-memory columns: an arm that always delivers something cannot stay
quiet on a related task that needs no rule.</p>{heat}{heat_table}</div>"""


def qualifier_section(report: dict, retrieval: dict, source: str) -> str:
    """Show the qualifier finalists. The leaderboard lists every qualifier."""
    return f"""
<h2 id="qualifiers">Qualifiers</h2>
<p>A qualifier labels a task with its kind (fix, feature, refactor, test, documentation, other) and its business
domains. Half of the 90 test prompts state the kind with a keyword verb; the other half describe the work without one.
Domains appear as names, aliases, paraphrases, module names, two names, or not at all. A label only helps if it changes
the memory packet, so the last rows run the shipped domain mode with each qualifier's labels. Source:
<code>{esc(source)}</code>.</p>
<div class="card"><h3>Finalists</h3><p class="note">Each column is the best qualifier of one family on the dev split,
by prompts with both labels correct. The values come from the test split. Points in brackets are changes
against no qualifier.</p>{qualifier_finalists(report, retrieval)}</div>"""


def index_section(report: dict) -> str:
    sizes = sorted(int(s) for s in report["sizes"])
    backends = list(report["sizes"][str(sizes[0])])
    series = [
        (b, [report["sizes"][str(s)].get(b, {}).get("median_query_ms") for s in sizes])
        for b in backends
    ]

    rows = []
    for b in backends:
        row = [
            esc(b),
            "Yes" if report["sizes"][str(sizes[0])][b]["exact_search"] else "No",
        ]
        for s in sizes:
            r = report["sizes"][str(s)].get(b, {})
            agree = next((v for k, v in r.items() if k.startswith("agreement")), None)
            row += [num(r.get("median_query_ms"), 3), pct(agree)]
        row.append(f"{report['sizes'][str(sizes[-1])][b]['disk_bytes'] / 1e6:,.1f} MB")
        rows.append(row)

    headers = (
        ["Index", "Exact"]
        + [h for s in sizes for h in (f"ms @ {s:,}", f"agree @ {s:,}")]
        + [f"Disk @ {sizes[-1]:,}"]
    )
    chart = line_chart(
        [float(s) for s in sizes],
        series,
        "Verified records (log scale)",
        "Median query, ms (log)",
        True,
        True,
        (0.005, 100.0),
        [(float(s), f"{s:,}") for s in sizes],
        [(0.01, "0.01"), (0.1, "0.1"), (1, "1"), (10, "10"), (100, "100")],
        "ms",
    )

    return f"""
<h2 id="indexes">Vector indexes</h2>
<p>The SQLite store stays the source of truth; a vector index is derived from verified records. With exact search, every
index returns the same neighbors, so ranking quality comes from the embedder. The index choice is about speed,
footprint, and whether the index can share a transaction with verification. These runs use seeded random vectors, which
are the worst case for approximate (HNSW) indexes.</p>
<div class="card"><h3>Median filtered top-3 query time</h3>{legend(backends)}{chart}
{table(headers, rows)}</div>
<p><strong>Reading:</strong> at project scale every exact index answers in milliseconds, far below one Codex turn.
sqlite-vec is exact and lives inside the store's own SQLite file, so a record and its vector change in one transaction.
The approximate indexes lose neighbors as the store grows and buy speed the harness does not need.</p>"""


def policy_section(report: dict) -> str:
    configs = report["configurations"]
    panels, rows = [], []
    variants = [v for v in POLICY_LABELS if v != "off"]
    lows, highs = [], []

    for data in configs.values():
        for v in variants:
            lows.append(data["versus_baseline"][v]["pass_rate"]["ci95_over_seeds"][0])
            highs.append(data["versus_baseline"][v]["pass_rate"]["ci95_over_seeds"][1])
    lo, hi = min(min(lows), -0.02) - 0.01, max(highs) + 0.01

    for name, data in configs.items():
        items = []
        for v in variants:
            d = data["versus_baseline"][v]["pass_rate"]
            items.append((POLICY_LABELS[v], d["difference"], *d["ci95_over_seeds"]))
            rows.append(
                [
                    esc(name),
                    esc(POLICY_LABELS[v]),
                    f"{d['difference']:+.3f}",
                    f"{d['ci95_over_seeds'][0]:+.3f} to {d['ci95_over_seeds'][1]:+.3f}",
                    f"{data['versus_baseline'][v]['mean_uncached']['difference']:+,.0f}",
                ]
            )
        panels.append(
            f'<div class="card">{forest(items, lo, hi, "Assumptions: " + name)}</div>'
        )

    main = configs[next(iter(configs))]
    keep = ["fixed", "domain-greedy", "domain-greedy-learned"]
    windows = main["variants"][keep[0]]["windows"]
    xs = [float(int(w["tasks"].split("-")[1])) for w in windows]
    curve = line_chart(
        xs,
        [
            (
                POLICY_LABELS.get(v, "Fixed retrieval"),
                [w["pass_rate"] for w in main["variants"][v]["windows"]],
            )
            for v in keep
        ],
        "Tasks completed in one store",
        "Pass rate per window of 50",
        False,
        False,
        (0.7, 1.0),
        [(x, f"{x:.0f}") for x in xs],
        [(0.7, "70%"), (0.8, "80%"), (0.9, "90%"), (1.0, "100%")],
        "pass rate",
    )
    curve_table = table(
        ["Tasks completed", *(POLICY_LABELS.get(v, "Fixed retrieval") for v in keep)],
        [
            [
                w["tasks"],
                *(
                    f"{main['variants'][v]['windows'][i]['pass_rate']:.1%}"
                    for v in keep
                ),
            ]
            for i, w in enumerate(windows)
        ],
        "Table view, simulated pass rate per window",
    )

    return f"""
<h2 id="policy">Retrieval policy (simulation)</h2>
<p><strong>This section is a simulation.</strong> The store, ranking, and policy are the shipped code, but a model of the
coding agent replaces Codex. Each variant ran 400 tasks through one store for 10 seeds under four sets of assumptions
about the agent. Each point is the pass-rate change against fixed retrieval, with a 95% interval over seeds.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr));gap:12px">{"".join(panels)}</div>
{table(["Assumptions", "Variant", "Pass rate vs fixed", "95% interval", "Uncached tokens vs fixed"], rows)}
<div class="card"><h3>Learning within one store (default assumptions)</h3>{legend([POLICY_LABELS.get(v, "Fixed retrieval") for v in keep])}{curve}
<p class="note">Fixed retrieval cannot learn. The learned first lookup starts by exploring and then settles on deeper
lookups where they pay off.</p>{curve_table}</div>"""
