"""Render the leaderboard and the decisions so far."""

from memory_harness.reporting.domain import leaderboard
from memory_harness.reporting.domain.report_picks import (
    EMBEDDER_FAMILIES,
    retrieval_family,
)
from memory_harness.reporting.interface.report_charts import scatter
from memory_harness.reporting.interface.report_html import (
    NOT_RECORDED,
    esc,
    num,
    pct,
    pending,
)
from memory_harness.reporting.interface.report_labels import POLICY_LABELS, label
from memory_harness.reporting.interface.screen_sections import (
    chars_per_exact,
    live_cells,
)


def versus_cell(reference: dict | None, row: dict, split: str) -> str:
    """Paired difference of one board row against a reference row, in points."""
    if reference is None or row["arm"] == reference["arm"] or row.get("ceiling"):
        return "—"
    result = leaderboard.compare(reference, row, split)
    if result is None:
        return NOT_RECORDED

    low, high = result["ci95"]
    outcome = leaderboard.verdict(result)
    color = {"better": "var(--good)", "worse": "var(--crit)"}.get(
        outcome, "var(--muted)"
    )
    tip = f"{split} queries: gained {result['gained']}, lost {result['lost']} of {result['queries']}; {outcome}"

    return (
        f'<span data-tip="{esc(tip)}">{result["difference"] * 100:+.1f} '
        f'<span style="color:{color}">({low * 100:+.1f} to {high * 100:+.1f})</span></span>'
    )


def runs_cell(row: dict) -> str:
    history = row.get("history") or []
    lines = []
    for h in history:
        values = ", ".join(
            f"{k} {v:.3g}" if isinstance(v, float) else f"{k} {v}"
            for k, v in h.items()
            if k not in ("seen", "commit") and v is not None
        )
        lines.append(f"{h['seen'][:16].replace('T', ' ')} {h['commit']}: {values}")
    if not lines:
        return str(row["runs"])
    return f'<span data-tip="{esc(" | ".join(lines))}" style="text-decoration:underline dotted">{row["runs"]}</span>'


def leaderboard_section(ledger: dict | None) -> str:
    if not ledger or not ledger["entries"]:
        return pending(
            "Leaderboard", "No configuration is recorded yet.", "make leaderboard"
        )

    rows = leaderboard.ranked(ledger, "retrieval")
    live = leaderboard.live_outcomes(ledger)
    baseline = next((r for r in rows if r["arm"] == "harness-domain"), None)
    body = []
    for n, r in enumerate(rows, 1):
        dev, test = r["dev"], r["test"]
        if r["ceiling"]:
            state = '<span class="badge">Ceiling</span>'
        elif r["failed"]:
            state = f'<span class="badge" data-tip="{esc("; ".join(r["failed"]))}">✗ {len(r["failed"])} rule{"s" if len(r["failed"]) > 1 else ""}</span>'
        else:
            state = '<span class="badge ok">Eligible</span>'

        empty = [dev[k] for k in ("none", "none_related") if dev.get(k) is not None]
        cells = [
            "" if r["ceiling"] else str(n),
            f'<td class="l">{esc(label(r["arm"]))}</td>',
            state,
            f"<strong>{pct(dev['exact'])}</strong>",
            pct(test["exact"]),
            versus_cell(baseline, r, "dev"),
            pct(dev["complete"]),
            num(dev["extra_per_query"], 2),
            pct(dev.get("paraphrase")),
            pct(sum(empty) / len(empty)) if empty else "—",
            num(dev.get("records_per_query"), 2),
            num(dev.get("context_chars_per_query"), 0),
            chars_per_exact(dev.get("context_chars_per_query"), dev["exact"]),
            num(r.get("lookup_ms"), 2),
            *live_cells(live, r["arm"]),
            pct(r["confirmation"]) if r["confirmation"] is not None else NOT_RECORDED,
            runs_cell(r),
            esc(r["commit"]),
        ]

        body.append(
            "<tr>"
            + "".join(c if c.startswith("<td") else f"<td>{c}</td>" for c in cells)
            + "</tr>"
        )

    head = [
        "#",
        "Configuration",
        "Status",
        "Dev exact",
        "Test exact",
        "Dev vs shipped, pts (95% interval)",
        "Dev complete",
        "Dev extra / query",
        "Dev paraphrase",
        "Dev no-memory empty",
        "Records / query",
        "Chars / query",
        "Chars / exact packet",
        "Lookup ms",
        "Live uncached / correct result",
        "Live end-to-end s / correct result",
        "Seed 2027 test exact",
        "Runs",
        "Commit",
    ]
    table_html = (
        '<div style="overflow-x:auto"><table class="board"><thead><tr>'
        + "".join(f"<th>{esc(h)}</th>" for h in head)
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table></div>"
    )
    points = [
        (
            label(r["arm"]),
            r["dev"]["exact"],
            r["test"]["exact"],
            0 if not r["failed"] else 1,
        )
        for r in rows
        if not r["ceiling"]
    ]

    qrows = leaderboard.ranked(ledger, "qualifier")
    shipped = next((r for r in qrows if r["arm"] == "keywords"), None)
    qbody = "".join(
        "<tr>"
        + "".join(
            f"<td>{c}</td>"
            for c in [
                str(n),
                esc(r["arm"]),
                f"<strong>{pct(r['dev']['both'])}</strong>",
                pct(r["test"]["both"]),
                versus_cell(shipped, r, "dev"),
                pct(r["dev"]["kind"]),
                pct(r["dev"]["implicit_kind"]),
                pct(r["dev"]["scope"]),
                pct(r["dev"]["paraphrase_scope"]),
                pct(r["dev"]["file_scope"]),
                pct(r["dev"]["retrieval_exact"]),
                pct(r["test"]["retrieval_exact"]),
                num(r.get("lookup_ms"), 2),
                runs_cell(r),
            ]
        )
        + "</tr>"
        for n, r in enumerate(qrows, 1)
    )

    qhead = [
        "#",
        "Qualifier",
        "Dev both correct",
        "Test both correct",
        "Dev vs shipped keywords, pts (95% interval)",
        "Dev kind",
        "Dev implicit kind",
        "Dev domain",
        "Dev paraphrased domain",
        "Dev module-name domain",
        "Dev retrieval exact",
        "Test retrieval exact",
        "Label ms",
        "Runs",
    ]
    qtable = (
        '<div style="overflow-x:auto"><table class="board"><thead><tr>'
        + "".join(f"<th>{esc(h)}</th>" for h in qhead)
        + f"</tr></thead><tbody>{qbody}</tbody></table></div>"
    )

    lrows = leaderboard.ranked(ledger, "live")
    live_html = ""
    if lrows:
        # The board ranks each suite on its own, so the rank restarts for each suite.
        ranks: list[int] = []
        seen: dict[str, int] = {}
        for r in lrows:
            suite = leaderboard.live_suite(r)
            seen[suite] = seen.get(suite, 0) + 1
            ranks.append(seen[suite])
        lbody = "".join(
            "<tr>"
            + "".join(
                f"<td>{c}</td>"
                for c in [
                    str(n),
                    esc(leaderboard.live_suite(r)),
                    esc(r["arm"]),
                    esc(r["source"]),
                    f"{r['live']['passed']}/{r['live']['trials']}",
                    num(
                        r["live"]["input_tokens"] / r["live"]["passed"]
                        if r["live"].get("input_tokens") and r["live"]["passed"]
                        else None,
                        0,
                    ),
                    num(r["live"]["uncached_input_per_success"], 0),
                    num(r["live"].get("seconds_per_success"), 1)
                    if r["live"].get("seconds_per_success") is not None
                    else NOT_RECORDED,
                    num(r["live"]["records_at_start"], 0),
                    num(r["live"]["recalls_after_rules"], 0),
                    str(r["runs"]),
                ]
            )
            + "</tr>"
            for n, r in zip(ranks, lrows)
        )
        live_html = f"""<div class="card"><h3>Live presets</h3><p class="note">Each row is one preset in one paired run. Within each suite, ranked by
pass rate, then uncached input per correct result, then end-to-end seconds per correct result. The same preset can differ
a lot between runs of four tasks, which is why Phase 4 repeats every comparison.</p><table class="board"><thead><tr><th>#</th>
<th>Suite</th><th>Preset</th><th>Run</th><th>Passed</th><th>Total input / correct result</th><th>Uncached / correct result</th>
<th>End-to-end s / correct result</th><th>Records at start</th><th>Searches after rules</th><th>Runs</th></tr></thead>
<tbody>{lbody}</tbody></table></div>"""

    attempts = sum(1 for e in ledger["entries"] if e["board"] == "retrieval")
    return f"""
<h2 id="leaderboard">Leaderboard for tuning</h2>
<p>Every configuration that a screen or live run tries gets one entry in <code>results/leaderboard.json</code>, including
the ones that lose. Each entry keeps a history line for every run that changed its result; hover the runs count to see it.
Tune on the dev split only. The column against the shipped mode is paired by query: run
<code>python benchmarks/leaderboard.py compare harness-domain ARM</code> for the same number on the command line. The board ranks eligible configurations by dev exact packets. Test values
sit beside them, and the seed-2027 column confirms a configuration on a fresh fixture. A configuration is eligible when it
keeps reference, name, and alias coverage within 2 points of the shipped mode, delivers at most {leaderboard.MAX_EXTRA}
extra records per query, and looks up in under {leaderboard.MAX_LATENCY_MS:.0f} ms. Hover a failed status to see which
rule failed. The ledger holds {attempts} retrieval attempts; more attempts make a lucky dev result more likely, so trust a
lead only after the seed-2027 check.</p>
<div class="card"><h3>Retrieval configurations</h3>{table_html}</div>
<div class="card"><h3>Dev against test</h3><p class="note">Points on the diagonal scored the same on both splits. Points far
below it did better on the data used for tuning than on held-out data.</p>
{scatter(points, ["Eligible", "Fails a selection rule"])}</div>
<div class="card"><h3>Qualifiers</h3><p class="note">Ranked by dev prompts with both labels correct. The retrieval columns
run the shipped domain mode with each qualifier's labels.</p>{qtable}</div>
{live_html}"""


def chosen_rows(chosen: dict, ledger: dict | None) -> list[tuple[str, ...]]:
    """Rows from results/decisions.json. Dev, test, and seed-2027 values come from the ledger."""
    board = (
        {r["arm"]: r for r in leaderboard.ranked(ledger, "retrieval")} if ledger else {}
    )
    approved = chosen.get("status") == "approved"

    rows: list[tuple[str, ...]] = []
    for d in chosen["decisions"]:
        entry = board.get(d.get("arm") or "")
        values = (
            (
                pct(entry["dev"]["exact"]),
                pct(entry["test"]["exact"]),
                pct(entry["confirmation"])
                if entry["confirmation"] is not None
                else NOT_RECORDED,
            )
            if entry
            else ("", "", "")
        )
        state = (
            "pending"
            if d["outcome"] == "unmet"
            else "ok"
            if approved or d["outcome"] == "reject"
            else "part"
        )
        rows.append((d["component"], d["pick"], d["result"], state, *values))

    return rows


def decisions(
    ledger: dict | None, indexes: dict, policy: dict, chosen: dict | None = None
) -> str:
    """Summarize the current pick for each component from the leaderboard and the result files."""
    rows: list[tuple[str, ...]] = [
        (
            "Source of truth",
            "SQLite store",
            "Project rule: verification and supersession stay in the store.",
            "ok",
        )
    ]

    if chosen:
        rows += chosen_rows(chosen, ledger)
    elif ledger:
        board = leaderboard.ranked(ledger, "retrieval")
        baseline = next((r for r in board if r["arm"] == leaderboard.BASELINE), None)
        eligible = [r for r in board if not r["failed"] and not r["ceiling"]]
        if eligible:
            top = eligible[0]
            confirmed = (
                top["confirmation"] is not None
                and baseline is not None
                and baseline["confirmation"] is not None
                and top["confirmation"] > baseline["confirmation"]
            )
            note = (
                f"Top eligible on dev: {pct(top['dev']['exact'])} exact (test {pct(top['test']['exact'])}). "
                f"{len(eligible)} of {len(board) - 1} configurations are eligible. "
                + (
                    "Confirmed on seed 2027."
                    if confirmed
                    else "Needs the seed-2027 check."
                )
            )
            rows.append(
                (
                    "Retrieval configuration",
                    label(top["arm"]),
                    note,
                    "ok" if confirmed else "part",
                )
            )

        vectors = [
            r for r in eligible if retrieval_family(r["arm"]) in EMBEDDER_FAMILIES
        ]
        if vectors:
            rows.append(
                (
                    "Embedder setup",
                    label(vectors[0]["arm"]),
                    f"Best eligible arm with an embedder: {pct(vectors[0]['dev']['exact'])} dev exact.",
                    "part",
                )
            )
        else:
            rows.append(
                (
                    "Embedder setup",
                    "Pending",
                    "No eligible arm uses an embedder yet. Run the model screens.",
                    "pending",
                )
            )

        qualifiers = leaderboard.ranked(ledger, "qualifier")
        if qualifiers:
            q = qualifiers[0]
            rows.append(
                (
                    "Qualifier",
                    q["arm"],
                    f"Both labels correct on {pct(q['dev']['both'])} of dev prompts. Retrieval exact with its labels: "
                    f"{pct(q['dev']['retrieval_exact'])} on dev.",
                    "part",
                )
            )

    biggest = max(indexes["sizes"], key=int)
    vec = indexes["sizes"][biggest].get("sqlite-vec")
    if vec and vec["exact_search"] and not chosen:
        rows.append(
            (
                "Vector index",
                "sqlite-vec",
                f"Exact. {vec['median_query_ms']:.1f} ms median at {int(biggest):,} records. "
                "Shares a transaction with the store.",
                "ok",
            )
        )

    main = next(iter(policy["configurations"].values()))["versus_baseline"]
    best = max(
        (v for v in main if v != "off"),
        key=lambda v: main[v]["pass_rate"]["difference"],
    )
    d = main[best]["pass_rate"]
    rows.append(
        (
            "Retrieval policy",
            POLICY_LABELS.get(best, best),
            f"Simulated: {d['difference']:+.3f} pass rate vs fixed ({d['ci95_over_seeds'][0]:+.3f} to "
            f"{d['ci95_over_seeds'][1]:+.3f}). Every live MemCon preset uses this policy; "
            "the live run details compare the presets.",
            "ok",
        )
    )

    names = {"ok": "Settled", "part": "Leading", "pending": "Pending"}
    if chosen:
        names["part"] = "Proposed"
    columns = ("Dev exact", "Test exact", "Seed 2027 test") if chosen else ()
    body = ""
    for a, b, c, state, *values in rows:
        cells = "".join(f"<td>{v}</td>" for v in (values or [""] * len(columns)))
        body += (
            f'<tr><td>{esc(a)}</td><td class="l"><span class="badge {state}">{esc(b)}</span></td>'
            f'{cells}<td class="l">{esc(c)}</td></tr>'
        )

    head = "".join(f"<th>{c}</th>" for c in columns)
    key = " ".join(f'<span class="badge {k}">{v}</span>' for k, v in names.items())
    source = (
        "Picks come from results/decisions.json and follow the rules on the dev split. "
        "Values come from results/leaderboard.json. Seed 2027 is a fresh fixture whose arms tune again on its own dev split."
        if chosen
        else "The table recomputes from the leaderboard and the result files each time the report renders."
    )

    return f"""<h2 id="decisions">Decisions so far</h2><div class="card"><table><thead><tr><th>Component</th>
<th style="text-align:left">Current pick</th>{head}<th style="text-align:left">Evidence</th></tr></thead><tbody>{body}</tbody></table>
<p class="note">{key} {esc(source)}</p></div>"""
