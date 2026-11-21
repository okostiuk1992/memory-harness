"""Render the memory-system study as one self-contained HTML report.

The report reads the tracked results and any later outputs that exist: the model screens,
paired live comparisons, and external VibeMemBench comparisons. A missing stage appears as
a pending card with the command that produces it. The page needs no network access. Charts
are inline SVG with hover details, and each chart has a table view.
"""

import argparse
import html
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6"]
TYPE_LABELS = {
    "id": "Reference ID",
    "named": "Domain name",
    "alias": "Alias",
    "paraphrase": "Paraphrase",
    "file": "Module name",
    "multi": "Two domains",
    "none": "No memory",
    "none_related": "No memory, related words",
}
ARM_LABELS = {
    "lexical-top1": "Keyword overlap, top 1",
    "lexical-top2": "Keyword overlap, top 2",
    "lexical-top3": "Keyword overlap, top 3",
    "fts5-bm25-top1": "SQLite FTS5 BM25, top 1",
    "fts5-bm25-top2": "SQLite FTS5 BM25, top 2",
    "fts5-bm25-top3": "SQLite FTS5 BM25, top 3",
    "tfidf-cutoff": "TF-IDF, dev-tuned cutoff",
    "harness-fixed": "Shipped fixed mode",
    "harness-rules": "Shipped rules mode",
    "harness-domain": "Shipped domain mode",
    "harness-domain-oracle-scopes": "Domain mode, true domains (bound)",
    "harness-domain+keywords-filenames": "Domain mode + module names",
}
QUAL_METRICS = [
    ("test_kind_accuracy", "Task kind"),
    ("test_implicit_kind_accuracy", "Implicit kind"),
    ("test_scope_accuracy", "Domain"),
    ("test_paraphrase_scope_accuracy", "Paraphrased domain"),
    ("test_file_scope_accuracy", "Module-name domain"),
    ("test_both", "Both correct"),
]
POLICY_LABELS = {
    "domain-greedy": "Domain, greedy, one record first",
    "domain-greedy-learned": "Domain, greedy, learned first lookup",
    "domain-ucb": "Domain, UCB, one record first",
    "domain-ucb-learned": "Domain, UCB, learned first lookup",
    "rules-ucb": "Rules mode, UCB",
    "laya-greedy": "Laya task kind, greedy",
    "off": "Memory off",
}
CSS = """
.viz-root{color-scheme:light;--surface:#fcfcfb;--page:#f9f9f7;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
--grid:#e1e0d9;--axis:#c3c2b7;--ring:rgba(11,11,11,.10);--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;
--s5:#e87ba4;--s6:#008300;--good:#006300;--crit:#d03b3b;
--h0:#cde2fb;--h1:#b7d3f6;--h2:#9ec5f4;--h3:#86b6ef;--h4:#6da7ec;--h5:#3987e5;--h6:#256abf;--h7:#184f95;--h8:#0d366b;
--t0:#0b0b0b;--t1:#0b0b0b;--t2:#0b0b0b;--t3:#0b0b0b;--t4:#0b0b0b;--t5:#fff;--t6:#fff;--t7:#fff;--t8:#fff}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface:#1a1a19;
--page:#0d0d0d;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;--ring:rgba(255,255,255,.10);
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#0ca30c;--good:#0ca30c;--crit:#e66767;
--h0:#0d366b;--h1:#104281;--h2:#184f95;--h3:#1c5cab;--h4:#256abf;--h5:#3987e5;--h6:#6da7ec;--h7:#9ec5f4;--h8:#cde2fb;
--t0:#fff;--t1:#fff;--t2:#fff;--t3:#fff;--t4:#fff;--t5:#0b0b0b;--t6:#0b0b0b;--t7:#0b0b0b;--t8:#0b0b0b}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface:#1a1a19;--page:#0d0d0d;--ink:#f0efec;--ink2:#c3c2b7;
--muted:#898781;--grid:#2c2c2a;--axis:#383835;--ring:rgba(255,255,255,.10);--s1:#3987e5;--s2:#d95926;--s3:#199e70;
--s4:#c98500;--s5:#d55181;--s6:#0ca30c;--good:#0ca30c;--crit:#e66767;--h0:#0d366b;--h1:#104281;--h2:#184f95;--h3:#1c5cab;
--h4:#256abf;--h5:#3987e5;--h6:#6da7ec;--h7:#9ec5f4;--h8:#cde2fb;--t0:#fff;--t1:#fff;--t2:#fff;--t3:#fff;--t4:#fff;
--t5:#0b0b0b;--t6:#0b0b0b;--t7:#0b0b0b;--t8:#0b0b0b}
body{margin:0;background:var(--page)}
.viz-root{font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--page);min-height:100vh}
main{max-width:1040px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:21px;margin:40px 0 8px}h3{font-size:16px;margin:24px 0 6px}
p,li{color:var(--ink2);max-width:76ch}.meta{color:var(--muted);font-size:13px}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:18px 20px;margin:14px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.tile .v{font-size:30px;font-weight:600;color:var(--ink)}.tile .l{font-size:13px;color:var(--ink2)}
.tile .n{font-size:12px;color:var(--muted);margin-top:4px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right}th{color:var(--ink2);font-weight:600}
th:first-child,td:first-child{text-align:left}td.l{text-align:left}
details summary{cursor:pointer;color:var(--ink2);font-size:13px;margin-top:8px}
.badge{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;border:1px solid var(--ring)}
.ok::before{content:"✓ ";color:var(--good);font-weight:700}.pending::before{content:"○ ";color:var(--muted)}
.part::before{content:"◐ ";color:var(--s4)}
code,pre{font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace}pre{background:var(--page);padding:10px 12px;
border-radius:8px;overflow:auto;border:1px solid var(--ring)}
svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink2)}svg .muted{fill:var(--muted)}
svg .ink{fill:var(--ink)}svg .halo{paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin:6px 0}
.legend i{display:inline-block;width:10px;height:10px;border-radius:5px;margin-right:6px;vertical-align:middle}
#tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--ring);
border-radius:8px;padding:6px 9px;font-size:12px;box-shadow:0 4px 16px rgba(0,0,0,.12);max-width:320px;z-index:9}
.toggle{float:right;font-size:13px;background:var(--surface);color:var(--ink2);border:1px solid var(--ring);
border-radius:8px;padding:4px 10px;cursor:pointer}.note{font-size:13px;color:var(--muted)}
"""
JS = """
const tip=document.getElementById('tip');
document.addEventListener('mousemove',e=>{const t=e.target.closest('[data-tip]');
if(!t){tip.hidden=true;return}tip.hidden=false;tip.textContent=t.dataset.tip;
const x=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+14)+'px'});
document.getElementById('theme').onclick=()=>{const r=document.documentElement;
const dark=r.dataset.theme?r.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.dataset.theme=dark?'light':'dark'};
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def num(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, int) or abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:.{digits}f}"


def label(arm: str) -> str:
    return ARM_LABELS.get(arm, arm)


def load(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def svg_open(width: float, height: float) -> str:
    return (
        f'<svg viewBox="0 0 {width:.0f} {height:.0f}" width="{width:.0f}" '
        f'style="max-width:100%;height:auto" role="img">'
    )


def wrap(text: str, limit: int = 13) -> list[str]:
    """Split a column header into at most two balanced lines."""
    words = text.split()
    if len(text) <= limit or len(words) == 1:
        return [text]
    best = min(
        range(1, len(words)),
        key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))),
    )
    return [" ".join(words[:best]), " ".join(words[best:])]


def table(
    headers: list[str], rows: list[list[str]], caption: str = "Table view"
) -> str:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows
    )
    return f"<details><summary>{esc(caption)}</summary><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></details>"


def bar_chart(
    rows: list[tuple[str, float, str]], marks: list[tuple[float, str]] = ()
) -> str:
    """Horizontal bars on a 0-1 scale. One series, so the title names it and no legend is needed."""
    left, width, row_h = 270, 400, 26
    height = row_h * len(rows) + 30
    out = [svg_open(left + width + 70, height)]
    for tick in (0, 0.25, 0.5, 0.75, 1):
        x = left + tick * width
        out.append(
            f'<line x1="{x}" x2="{x}" y1="0" y2="{height - 22}" stroke="var(--grid)"/>'
        )
        out.append(
            f'<text x="{x}" y="{height - 6}" text-anchor="middle" class="muted">{tick:.0%}</text>'
        )
    for value, name in marks:
        # The note under the chart names each reference line. The line also has a hover detail.
        x = left + value * width
        out.append(
            f'<g data-tip="{esc(name)}: {value:.1%}"><rect x="{x - 4}" y="0" width="8" height="{height - 22}" fill="transparent"/>'
            f'<line x1="{x}" x2="{x}" y1="0" y2="{height - 22}" stroke="var(--muted)" stroke-width="1"/></g>'
        )
    for n, (name, value, tip) in enumerate(rows):
        y = n * row_h + 16
        w = max(value * width, 0.5)
        out.append(
            f'<text x="{left - 10}" y="{y + 12}" text-anchor="end">{esc(name)}</text>'
        )
        out.append(
            f'<g data-tip="{esc(tip)}"><rect x="{left}" y="{y - 2}" width="{width}" height="22" fill="transparent"/>'
            f'<path d="M{left},{y + 1}h{max(w - 4, 0)}a4,4 0 0 1 4,4v10a4,4 0 0 1 -4,4h-{max(w - 4, 0)}z" fill="var(--s1)"/></g>'
        )
        out.append(
            f'<text x="{left + w + 6}" y="{y + 12}" class="ink halo">{value:.1%}</text>'
        )
    return "".join(out) + "</svg>"


def heatmap(rows: list[str], cols: list[str], values: dict, note: str) -> str:
    left, cell_w, cell_h = 270, 86, 28
    width = left + cell_w * len(cols)
    height = 50 + cell_h * len(rows)
    out = [svg_open(width, height)]
    for c, col in enumerate(cols):
        lines = wrap(col)
        x = left + c * cell_w + cell_w / 2
        spans = "".join(
            f'<tspan x="{x}" dy="{0 if i == 0 else 14}">{esc(t)}</tspan>'
            for i, t in enumerate(lines)
        )
        out.append(
            f'<text x="{x}" y="{34 - 14 * (len(lines) - 1)}" text-anchor="middle">{spans}</text>'
        )
    for r, row in enumerate(rows):
        y = 44 + r * cell_h
        out.append(
            f'<text x="{left - 10}" y="{y + 18}" text-anchor="end">{esc(label(row))}</text>'
        )
        for c, col in enumerate(cols):
            value = values.get((row, col))
            x = left + c * cell_w
            if value is None:
                out.append(
                    f'<rect x="{x + 1}" y="{y + 1}" width="{cell_w - 2}" height="{cell_h - 2}" rx="4" fill="var(--grid)"/>'
                )
                out.append(
                    f'<text x="{x + cell_w / 2}" y="{y + 18}" text-anchor="middle" class="muted">—</text>'
                )
                continue
            step = min(8, max(0, round(value * 8)))
            out.append(
                f'<g data-tip="{esc(label(row))} · {esc(col)}: {value:.1%} {esc(note)}">'
                f'<rect x="{x + 1}" y="{y + 1}" width="{cell_w - 2}" height="{cell_h - 2}" rx="4" fill="var(--h{step})"/>'
                f'<text x="{x + cell_w / 2}" y="{y + 18}" text-anchor="middle" style="fill:var(--t{step})">{value:.0%}</text></g>'
            )
    return "".join(out) + "</svg>"


def line_chart(
    xs: list[float],
    series: list[tuple[str, list[float | None]]],
    x_label: str,
    y_label: str,
    log_x: bool,
    log_y: bool,
    y_range: tuple[float, float],
    x_ticks: list[tuple[float, str]],
    y_ticks: list[tuple[float, str]],
    unit: str,
) -> str:
    left, top, width, height = 60, 12, 640, 260

    def sx(v: float) -> float:
        lo, hi = (math.log10(xs[0]), math.log10(xs[-1])) if log_x else (xs[0], xs[-1])
        return left + (((math.log10(v) if log_x else v) - lo) / (hi - lo)) * width

    def sy(v: float) -> float:
        lo, hi = (math.log10(y_range[0]), math.log10(y_range[1])) if log_y else y_range
        return (
            top + height - (((math.log10(v) if log_y else v) - lo) / (hi - lo)) * height
        )

    out = [svg_open(left + width + 30, top + height + 46)]
    for value, text in y_ticks:
        out.append(
            f'<line x1="{left}" x2="{left + width}" y1="{sy(value)}" y2="{sy(value)}" stroke="var(--grid)"/>'
        )
        out.append(
            f'<text x="{left - 8}" y="{sy(value) + 4}" text-anchor="end" class="muted">{esc(text)}</text>'
        )
    for value, text in x_ticks:
        out.append(
            f'<text x="{sx(value)}" y="{top + height + 18}" text-anchor="middle" class="muted">{esc(text)}</text>'
        )
    out.append(
        f'<line x1="{left}" x2="{left + width}" y1="{top + height}" y2="{top + height}" stroke="var(--axis)"/>'
    )
    out.append(
        f'<text x="{left + width / 2}" y="{top + height + 40}" text-anchor="middle">{esc(x_label)}</text>'
    )
    out.append(
        f'<text x="14" y="{top + height / 2}" transform="rotate(-90 14 {top + height / 2})" text-anchor="middle">{esc(y_label)}</text>'
    )
    for n, (name, values) in enumerate(series):
        color = f"var({SERIES[n]})"
        points = [(sx(x), sy(v), x, v) for x, v in zip(xs, values) if v is not None]
        path = "M" + "L".join(f"{px:.1f},{py:.1f}" for px, py, _, _ in points)
        out.append(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        )
        for px, py, x, v in points:
            out.append(
                f'<g data-tip="{esc(name)} · {x:,.0f}: {v:,.3g} {esc(unit)}"><circle cx="{px:.1f}" cy="{py:.1f}" r="11" fill="transparent"/>'
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{color}" stroke="var(--surface)" stroke-width="2"/></g>'
            )
    return "".join(out) + "</svg>"


def legend(names: list[str]) -> str:
    return (
        '<div class="legend">'
        + "".join(
            f'<span><i style="background:var({SERIES[n]})"></i>{esc(name)}</span>'
            for n, name in enumerate(names)
        )
        + "</div>"
    )


def forest(
    rows: list[tuple[str, float, float, float]], lo: float, hi: float, title: str
) -> str:
    left, width, row_h = 250, 200, 26
    height = 30 + row_h * len(rows)

    def sx(v: float) -> float:
        return left + (v - lo) / (hi - lo) * width

    out = [
        svg_open(left + width + 20, height + 18),
        f'<text x="{left}" y="12" class="ink">{esc(title)}</text>',
    ]
    for tick in (lo, 0.0, hi):
        out.append(
            f'<text x="{sx(tick)}" y="{height + 12}" text-anchor="middle" class="muted">{tick:+.2f}</text>'
        )
    out.append(
        f'<line x1="{sx(0)}" x2="{sx(0)}" y1="20" y2="{height}" stroke="var(--axis)"/>'
    )
    for n, (name, mid, a, b) in enumerate(rows):
        y = 30 + n * row_h
        tip = (
            f"{name}: {mid:+.3f} pass rate vs fixed, 95% interval {a:+.3f} to {b:+.3f}"
        )
        out.append(
            f'<text x="{left - 10}" y="{y + 4}" text-anchor="end">{esc(name)}</text>'
        )
        out.append(
            f'<g data-tip="{esc(tip)}"><rect x="{left}" y="{y - 10}" width="{width}" height="20" fill="transparent"/>'
            f'<line x1="{sx(a)}" x2="{sx(b)}" y1="{y}" y2="{y}" stroke="var(--s1)" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="{sx(mid)}" cy="{y}" r="4.5" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/></g>'
        )
    return "".join(out) + "</svg>"


def pending(title: str, why: str, command: str) -> str:
    return (
        f'<div class="card"><span class="badge pending">Pending</span> <strong>{esc(title)}</strong>'
        f"<p>{esc(why)}</p><pre>{esc(command)}</pre></div>"
    )


def retrieval_section(report: dict, source: str) -> str:
    scores = report["scores"]
    arms = sorted(scores, key=lambda a: -(scores[a]["test_exact"] or 0))
    bound = scores.get("harness-domain-oracle-scopes", {}).get("test_exact")
    shipped = scores.get("harness-domain", {}).get("test_exact")
    rows = [
        (
            label(a),
            scores[a]["test_exact"],
            f"{label(a)}: exact {scores[a]['test_exact']:.1%}, "
            f"complete {pct(scores[a]['test_complete'])}, {scores[a]['test_extra_per_query']:.2f} extra records per query",
        )
        for a in arms
    ]
    marks = [(shipped, "shipped")] if shipped is not None else []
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
    full = [
        [
            esc(label(a)),
            pct(scores[a]["test_exact"]),
            pct(scores[a]["test_complete"]),
            num(scores[a]["test_extra_per_query"], 2),
            pct(scores[a]["test_paraphrase_complete"]),
            pct(scores[a]["test_related_none_abstained"]),
            num(scores[a]["test_context_bytes_per_query"], 1),
            num(scores[a]["median_lookup_ms"], 3),
        ]
        for a in arms
    ]
    return f"""
<h2 id="retrieval">Retrieval</h2>
<p>Each arm returns the records that it would put in the memory packet, at most three. <strong>Exact</strong> means the
packet holds every required record and nothing else; on a task that needs no memory, an empty packet is exact.
<strong>Complete</strong> ignores extra records. Arms tuned thresholds on the dev split; these figures are the
held-out test split. Source: <code>{esc(source)}</code>.</p>
<div class="card"><h3>Exact packets on the test split</h3>{bar_chart(rows, marks)}
<p class="note">The gray line marks the shipped domain mode{"" if shipped is None else f" ({shipped:.1%})"}. The true-domain arm is a
bound, not a candidate: it receives the correct domains from the labels{"" if bound is None else f" ({bound:.1%})"}.</p>
{table(["Arm", "Exact", "Complete", "Extra / query", "Paraphrase complete", "Related no-memory abstained", "Bytes / query", "Median ms"], full)}</div>
<div class="card"><h3>Where each arm succeeds, by query type</h3>
<p>Cells show the complete rate for queries that need memory, and the abstention rate for the two no-memory types.
A cell stands out more from the page as its value rises, and each cell shows its value.</p>{heatmap(arms, [TYPE_LABELS[t] for t in types], values, "on the test split")}
{table(["Arm", *[TYPE_LABELS[t] for t in types]], [[esc(label(a)), *[pct(values[(a, TYPE_LABELS[t])]) for t in types]] for a in arms])}</div>
<p>Read the paraphrase column first. No lexical arm finds a record whose words differ from the query, so an embedder
must close that gap without losing the reference, name, and alias columns. Read the two no-memory columns next. An
arm that always delivers something cannot stay quiet on a related task that needs no rule.</p>"""


def qualifier_section(report: dict, retrieval: dict, source: str) -> str:
    scores = report["scores"]
    arms = list(scores)
    values = {(a, name): scores[a].get(key) for a in arms for key, name in QUAL_METRICS}
    downstream = {
        a.removeprefix("harness-domain+"): s
        for a, s in retrieval["scores"].items()
        if a.startswith("harness-domain+")
    }
    shipped = retrieval["scores"].get("harness-domain", {}).get("test_exact")
    bound = (
        retrieval["scores"].get("harness-domain-oracle-scopes", {}).get("test_exact")
    )
    rows = [
        (
            f"Domain mode + {a}",
            s["test_exact"],
            f"Retrieval with labels from {a}: exact {s['test_exact']:.1%}",
        )
        for a, s in sorted(downstream.items(), key=lambda kv: -kv[1]["test_exact"])
    ]
    marks = [m for m in ((shipped, "shipped"), (bound, "bound")) if m[0] is not None]
    return f"""
<h2 id="qualifiers">Qualifiers</h2>
<p>A qualifier labels a task with its kind (fix, feature, refactor, test, documentation, other) and its business
domains. Half of the 90 test prompts state the kind with a keyword verb; the other half describe the work without one.
Domains appear as names, aliases, paraphrases, module names, two names, or not at all. Source: <code>{esc(source)}</code>.</p>
<div class="card"><h3>Label accuracy on the test split</h3>{heatmap(arms, [n for _, n in QUAL_METRICS], values, "accuracy")}
{table(["Qualifier", *[n for _, n in QUAL_METRICS], "Median ms"], [[esc(a), *[pct(values[(a, n)]) for _, n in QUAL_METRICS], num(scores[a].get("median_label_ms"), 1)] for a in arms])}</div>
<div class="card"><h3>What the labels do for retrieval</h3><p>The same qualifier labels the retrieval queries. The shipped
domain mode then retrieves with those domains. This is the number that matters: a label only helps if it changes the packet.
Gray lines mark the shipped domain mode{"" if shipped is None else f" ({shipped:.1%})"} and the true-domain bound{"" if bound is None else f" ({bound:.1%})"}.</p>
{bar_chart(rows, marks) if rows else '<p class="note">No downstream arms yet.</p>'}
{table(["Arm", "Exact", "Complete", "Extra / query"], [[esc(n), pct(s), pct(downstream[n.removeprefix("Domain mode + ")]["test_complete"]), num(downstream[n.removeprefix("Domain mode + ")]["test_extra_per_query"], 2)] for n, s, _ in rows])}</div>"""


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
    return f"""
<h2 id="policy">Retrieval policy (simulation)</h2>
<p><strong>This section is a simulation.</strong> The store, ranking, and policy are the shipped code, but a model of the
coding agent replaces Codex. Each variant ran 400 tasks through one store for 10 seeds under four sets of assumptions
about the agent. Each point is the pass-rate change against fixed retrieval, with a 95% interval over seeds.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:12px">{"".join(panels)}</div>
{table(["Assumptions", "Variant", "Pass rate vs fixed", "95% interval", "Uncached tokens vs fixed"], rows)}
<div class="card"><h3>Learning within one store (default assumptions)</h3>{legend([POLICY_LABELS.get(v, "Fixed retrieval") for v in keep])}{curve}
<p class="note">Fixed retrieval cannot learn. The learned first lookup starts by exploring and then settles on deeper
lookups where they pay off.</p></div>"""


def live_section(paths: list[Path]) -> str:
    if not paths:
        return pending(
            "Paired live runs",
            "No paired Codex comparison exists yet.",
            "make compare BASELINE=learned CANDIDATE=<preset> SUITE=print ROUNDS=2",
        )
    rows = []
    for path in paths:
        data = json.loads(path.read_text())
        for arm in ("before", "after"):
            s = data["scores"][arm]
            rows.append(
                [
                    esc(path.parent.name),
                    esc(data["presets"][arm]),
                    f"{s['passed']} / {s['trials']}",
                    num(s.get("uncached_input_per_success"), 0),
                    num(s.get("recalls_after_rules"), 0),
                    pct(s.get("cached_fraction")),
                ]
            )
    trials = {json.loads(p.read_text())["scores"]["before"]["trials"] for p in paths}
    return f"""<div class="card"><span class="badge part">Early evidence</span>
<p>These paired Codex runs have {", ".join(map(str, sorted(trials)))} tasks per arm. They show the workflow and the
direction of an effect, not its size. Phase 4 of the plan repeats them with at least two rounds per suite.</p>
<table><thead><tr><th>Run</th><th>Preset</th><th>Verified</th><th>Uncached / success</th><th>Repeat searches</th><th>Cached share</th></tr></thead>
<tbody>{"".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)}</tbody></table></div>"""


def external_section(paths: list[Path]) -> str:
    if not paths:
        return pending(
            "External comparison",
            "No VibeMemBench comparison exists yet.",
            "poetry run python benchmarks/vibemembench.py run runs/vibemembench-01 ...",
        )
    rows = []
    for path in paths:
        data = json.loads(path.read_text())
        cases = len({r["case"] for r in data["results"]})
        for arm, s in data["summary"].items():
            rows.append(
                [
                    esc(path.parent.name),
                    esc(arm),
                    str(cases),
                    f"{s['verified']} / {s['completed_solvers']}",
                    num(s.get("uncached_input_per_verified"), 0),
                ]
            )
    return f"""<div class="card"><span class="badge part">Early evidence</span>
<p>The existing VibeMemBench runs compare the learned keyword configuration with Hindsight on three cases. One verified
fix more or less changes every number here. Phase 5 freezes the selected configuration and adds Mem0, Letta or Zep, and
the plain baselines on at least 30 cases.</p>
<table><thead><tr><th>Run</th><th>Arm</th><th>Cases</th><th>Verified / completed</th><th>Uncached / verified</th></tr></thead>
<tbody>{"".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)}</tbody></table></div>"""


def candidates(retrieval: dict, qualifier: dict, policy: dict, models: bool) -> str:
    scores = retrieval["scores"]
    real = {a: s for a, s in scores.items() if a != "harness-domain-oracle-scopes"}
    best = max(
        real, key=lambda a: (real[a]["test_exact"], -real[a]["test_extra_per_query"])
    )
    para = max(
        real,
        key=lambda a: (real[a]["test_paraphrase_complete"] or 0, real[a]["test_exact"]),
    )
    q = qualifier["scores"]
    best_q = max(q, key=lambda a: (q[a]["test_both"], q[a]["test_scope_accuracy"]))
    main = next(iter(policy["configurations"].values()))
    best_p = max(
        (v for v in main["versus_baseline"] if v != "off"),
        key=lambda v: main["versus_baseline"][v]["pass_rate"]["difference"],
    )
    p = main["versus_baseline"][best_p]["pass_rate"]
    state = "ok" if models else "part"
    rows = [
        (
            "Source of truth",
            "SQLite store",
            "Project rule: verification and supersession stay in the store.",
            "ok",
        ),
        (
            "Retrieval arm",
            label(best),
            f"Best test exact: {real[best]['test_exact']:.1%} with {real[best]['test_extra_per_query']:.2f} extra records per query.",
            state,
        ),
        (
            "Paraphrase coverage",
            label(para),
            f"Best paraphrase complete: {pct(real[para]['test_paraphrase_complete'])}."
            + ("" if models else " Embedders are pending."),
            state,
        ),
        (
            "Vector index",
            "sqlite-vec",
            "Exact, milliseconds at 50,000 records, one transaction with the store.",
            "ok",
        ),
        (
            "Qualifier",
            best_q,
            f"Kind {pct(q[best_q]['test_kind_accuracy'])}, domain {pct(q[best_q]['test_scope_accuracy'])} on test prompts.",
            state,
        ),
        (
            "Policy",
            POLICY_LABELS.get(best_p, best_p),
            f"Simulated: {p['difference']:+.3f} pass rate vs fixed ({p['ci95_over_seeds'][0]:+.3f} to {p['ci95_over_seeds'][1]:+.3f}).",
            "part",
        ),
    ]
    body = "".join(
        f'<tr><td>{esc(a)}</td><td class="l"><span class="badge {s}">{esc(b)}</span></td><td class="l">{esc(c)}</td></tr>'
        for a, b, c, s in rows
    )
    return f"""<div class="card"><table><thead><tr><th>Component</th><th style="text-align:left">Current candidate</th>
<th style="text-align:left">Evidence</th></tr></thead><tbody>{body}</tbody></table>
<p class="note">✓ settled · ◐ leading candidate, more evidence needed. The table recomputes from the inputs each time the report renders.</p></div>"""


def render(args: argparse.Namespace) -> str:
    results = args.results
    models = args.models if (args.models / "retrieval-screen.json").exists() else None
    retrieval_path = (models or results) / (
        "retrieval-screen.json" if models else "screen-retrieval.json"
    )
    qualifier_path = (models or results) / (
        "qualifier-screen.json" if models else "screen-qualifier.json"
    )
    retrieval, qualifier = load(retrieval_path), load(qualifier_path)
    indexes, policy = (
        load(results / "screen-indexes.json"),
        load(results / "policy-simulation.json"),
    )
    if None in (retrieval, qualifier, indexes, policy):
        raise FileNotFoundError(
            "Run `make screen` and keep the tracked results in place."
        )
    live = sorted(
        p
        for p in args.runs.glob("*/comparison.json")
        if "presets" in json.loads(p.read_text())
    )
    external = sorted(p for p in args.runs.glob("vibemembench-*/comparison.json"))
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    scores = retrieval["scores"]
    shipped = scores["harness-domain"]
    best = max(
        (a for a in scores if a != "harness-domain-oracle-scopes"),
        key=lambda a: scores[a]["test_exact"],
    )
    para = max(s["test_paraphrase_complete"] or 0 for s in scores.values())
    q = qualifier["scores"]["keywords"]
    main = next(iter(policy["configurations"].values()))["versus_baseline"][
        "domain-greedy-learned"
    ]["pass_rate"]
    stages = [
        ("Labeled fixture", "ok", "133 records, 352 queries, 150 prompts"),
        (
            "Model-free screens",
            "ok",
            "Lexical, FTS5, TF-IDF, shipped modes, module-name qualifier",
        ),
        ("Vector indexes", "ok", "6 backends at 133, 10,000, and 50,000 records"),
        ("Policy simulation", "ok", "8 variants × 4 assumption sets × 10 seeds"),
        (
            "Model screens",
            "ok" if models else "pending",
            "Embedders, hybrids, reranker, Laya, local LLM",
        ),
        (
            "Paired live runs",
            "part" if live else "pending",
            f"{len(live)} early comparisons" if live else "Needs quota approval",
        ),
        (
            "External comparison",
            "part" if external else "pending",
            f"{len(external)} early VibeMemBench runs" if external else "After freeze",
        ),
    ]
    status = "".join(
        f'<tr><td>{esc(a)}</td><td class="l"><span class="badge {b}">{"Done" if b == "ok" else "Partial" if b == "part" else "Pending"}</span></td><td class="l">{esc(c)}</td></tr>'
        for a, b, c in stages
    )
    model_card = (
        ""
        if models
        else pending(
            "Model screens",
            "Embedders, the hybrid and reranker arms, Laya, and the local LLM run on the Mac. Their results replace the built-in tables above when they exist.",
            'make screen-models SCREEN_ARGS="--device mps --laya --laya-model .model --llm-url http://127.0.0.1:8080/v1"',
        )
    )
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Project memory: component study</title><style>{CSS}</style></head><body><div class="viz-root"><main>
<button class="toggle" id="theme" type="button">Light / dark</button>
<h1>Project memory: component study</h1>
<p class="meta">Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC · commit {esc(commit)} · fixture {esc(retrieval["protocol"]["fixture_sha256"][:12])}</p>
<p>This report tracks the search for the best combination of store, embedder, qualifier, and policy for the project memory
harness, and its comparison with other memory systems. Each section states where its numbers come from. Simulated results are labeled.</p>
<div class="tiles">
<div class="card tile"><div class="v">{scores[best]["test_exact"]:.0%}</div><div class="l">Exact packets, best arm</div><div class="n">{esc(label(best))}; shipped domain mode {shipped["test_exact"]:.0%}</div></div>
<div class="card tile"><div class="v">{para:.0%}</div><div class="l">Best paraphrase coverage</div><div class="n">{"Includes embedders" if models else "No lexical arm matches different words"}</div></div>
<div class="card tile"><div class="v">{q["test_implicit_kind_accuracy"]:.0%}</div><div class="l">Keyword task kind on implicit prompts</div><div class="n">Explicit and implicit together: {q["test_kind_accuracy"]:.0%}</div></div>
<div class="card tile"><div class="v">{main["difference"]:+.1%}</div><div class="l">Simulated pass rate, learned first lookup</div><div class="n">vs fixed retrieval, 95% {main["ci95_over_seeds"][0]:+.1%} to {main["ci95_over_seeds"][1]:+.1%}</div></div>
</div>
<h2>Status</h2><div class="card"><table><thead><tr><th>Stage</th><th style="text-align:left">State</th><th style="text-align:left">Scope</th></tr></thead><tbody>{status}</tbody></table></div>
<h2>Current candidates</h2>{candidates(retrieval, qualifier, policy, bool(models))}
{retrieval_section(retrieval, str(retrieval_path.relative_to(ROOT) if retrieval_path.is_relative_to(ROOT) else retrieval_path))}
{model_card}
{qualifier_section(qualifier, retrieval, str(qualifier_path.relative_to(ROOT) if qualifier_path.is_relative_to(ROOT) else qualifier_path))}
{index_section(indexes)}
{policy_section(policy)}
<h2 id="live">Live Codex checks</h2>{live_section(live)}
<h2 id="external">Comparison with other memory systems</h2>{external_section(external)}
<h2>Method and limits</h2><ul>
<li>The fixture is synthetic. Its module names match domain IDs, which favors module-name evidence. Real repositories need a live check.</li>
<li>Selections use the dev split. Before a default changes, the plan confirms each selection on a second fixture seed.</li>
<li>Index timings come from the host that ran <code>vector_indexes.py</code>, with random vectors.</li>
<li>The policy results come from a model of the agent. Paired live runs must confirm them.</li>
<li>Live and external runs so far have three or four tasks per arm.</li></ul>
<p class="note">Regenerate with <code>make final-report</code>. Plan: <code>docs/claude-code-plan.md</code>.</p>
</main></div><div id="tip" hidden></div><script>{JS}</script></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--models", type=Path, default=ROOT / "runs/screen/models")
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(args))
    print(args.output)
