"""Render the memory-system study as one self-contained HTML report.

The report reads the tracked results and any later outputs that exist: the model screens,
paired live comparisons, and external VibeMemBench comparisons. A missing stage appears as
a pending card with the command that produces it. The page needs no network access. Charts
are inline SVG with hover details, and each chart has a table view.
"""

import argparse
import html
import statistics
import sys
import json
import math
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import leaderboard  # noqa: E402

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
    "memory-off": "Memory off",
    "harness-domain+none": "Domain mode, no qualifier",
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
CODING_ARMS = [
    ("off", "Memory off"),
    ("fixed", "Fixed retrieval"),
    ("rules", "MemCon, keyword labels"),
    ("laya", "MemCon + Laya"),
    ("domain", "MemCon + Laya + DDD"),
]
NOT_RECORDED = '<span class="muted-text">not recorded</span>'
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
.viz-root{color-scheme:light;--surface:#fcfcfb;--page:#f9f9f7;--ink:#0b0b0b;--ink2:#52514e;--muted:#706e68;
--grid:#e1e0d9;--axis:#c3c2b7;--ring:rgba(11,11,11,.10);--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;
--s5:#e87ba4;--s6:#008300;--good:#006300;--crit:#d03b3b;
--h0:#cde2fb;--h1:#b7d3f6;--h2:#9ec5f4;--h3:#86b6ef;--h4:#6da7ec;--h5:#3987e5;--h6:#256abf;--h7:#184f95;--h8:#0d366b;
--t0:#0b0b0b;--t1:#0b0b0b;--t2:#0b0b0b;--t3:#0b0b0b;--t4:#0b0b0b;--t5:#0b0b0b;--t6:#fff;--t7:#fff;--t8:#fff}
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
.card{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:18px 20px;margin:14px 0;overflow-x:auto}
details{overflow-x:auto}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.tile .v{font-size:30px;font-weight:600;color:var(--ink)}.tile .l{font-size:13px;color:var(--ink2)}
.tile .n{font-size:12px;color:var(--muted);margin-top:4px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right}th{color:var(--ink2);font-weight:600}
th:first-child,td:first-child{text-align:left}td.l{text-align:left}
details summary{cursor:pointer;color:var(--ink2);font-size:13px;margin-top:8px}
.badge{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;border:1px solid var(--ring)}
.ok::before{content:"✓ ";color:var(--good);font-weight:700}.pending::before{content:"○ ";color:var(--muted)}
.part::before{content:"◐ ";color:var(--s4)}.muted-text{color:var(--muted)}.nav{font-size:13px;color:var(--muted);margin:8px 0 4px}.nav a{color:var(--ink2);text-decoration:none}.nav a:hover{text-decoration:underline}table.board{font-size:12.5px}table.board th,table.board td{white-space:nowrap;padding:6px 7px}
table.board th{white-space:normal;vertical-align:bottom;min-width:64px}table.board td:nth-child(2){text-align:left;color:var(--ink)}
table.board th:nth-child(2){text-align:left;min-width:190px}table.board td:first-child,table.board th:first-child{min-width:18px;color:var(--muted)}
table.board td:nth-child(2),table.board th:nth-child(2){position:sticky;left:0;z-index:1;background:var(--surface);box-shadow:1px 0 0 var(--grid)}
table.measures td:first-child{color:var(--ink);min-width:230px}table.measures th:not(:first-child),table.measures td:not(:first-child){min-width:120px}
code,pre{font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace}pre{background:var(--page);padding:10px 12px;
border-radius:8px;overflow:auto;border:1px solid var(--ring)}
svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink2)}svg .muted{fill:var(--muted)}
svg .ink{fill:var(--ink)}svg .halo{paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin:6px 0}
.legend i{display:inline-block;width:10px;height:10px;border-radius:5px;margin-right:6px;vertical-align:middle}
#tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--ring);
border-radius:8px;padding:6px 9px;font-size:12px;box-shadow:0 4px 16px rgba(0,0,0,.12);max-width:320px;z-index:9}
.viz-root{--dp1:#cde2fb;--dp2:#6da7ec;--dp3:#184f95;--dn1:#f9d3d2;--dn2:#ee8d8c;--dn3:#b52f2e;--dz:#f0efec;
--dt12:#0b0b0b;--dt3:#fff}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{--dp1:#104281;--dp2:#256abf;
--dp3:#9ec5f4;--dn1:#4d1d1d;--dn2:#8f2f2f;--dn3:#f09a9a;--dz:#383835;--dt12:#f0efec;--dt3:#0b0b0b}}
:root[data-theme="dark"] .viz-root{--dp1:#104281;--dp2:#256abf;--dp3:#9ec5f4;--dn1:#4d1d1d;--dn2:#8f2f2f;--dn3:#f09a9a;
--dz:#383835;--dt12:#f0efec;--dt3:#0b0b0b}
table.matrix{width:auto}table.pinned td:first-child,table.pinned th:first-child{position:sticky;left:0;z-index:1;background:var(--surface);box-shadow:1px 0 0 var(--grid)}table.pinned td:first-child{min-width:200px}table.tools td,table.tools th{white-space:normal;vertical-align:top}
table.tools td.n{white-space:nowrap}table.tools td:first-child{color:var(--ink);min-width:150px}
table.matrix td.dv{text-align:center;font-weight:600;min-width:64px;border:2px solid var(--surface);border-radius:6px}
table.matrix th{white-space:normal;vertical-align:bottom;text-align:center;min-width:64px}table.matrix td:first-child{min-width:190px;color:var(--ink)}
.dv-p1{background:var(--dp1);color:var(--dt12)}.dv-p2{background:var(--dp2);color:var(--dt12)}.dv-p3{background:var(--dp3);color:var(--dt3)}
.dv-n1{background:var(--dn1);color:var(--dt12)}.dv-n2{background:var(--dn2);color:var(--dt12)}.dv-n3{background:var(--dn3);color:var(--dt3)}
.dv-z{background:var(--dz);color:var(--ink)}.legend i.sq{border-radius:3px}
.worse::before{content:"✕ ";color:var(--crit);font-weight:700}.even::before{content:"= ";color:var(--muted);font-weight:700}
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


def measure_table(columns: list[str], rows: list[tuple[str, list[str]]]) -> str:
    """Show measures as rows and systems as columns, so one system reads down a column."""
    head = "".join(f"<th>{esc(c)}</th>" for c in ["Measure", *columns])
    body = "".join(
        f"<tr><td>{esc(name)}</td>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>"
        for name, values in rows
    )
    return f'<table class="measures"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def finalist_table(
    columns: list[tuple[str, str]], rows: list[tuple[str, list[str]]]
) -> str:
    """Like measure_table, with a family name and the selected arm in each column header."""
    head = "<th>Measure</th>" + "".join(
        f'<th>{esc(family)}<br><span class="muted-text" style="font-weight:400">{esc(arm)}</span></th>'
        for family, arm in columns
    )
    body = "".join(
        f"<tr><td>{esc(name)}</td>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>"
        for name, values in rows
    )
    return f'<div style="overflow-x:auto"><table class="measures pinned"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


RETRIEVAL_FAMILIES = [
    "Memory off",
    "Shipped baseline",
    "Lexical",
    "Other shipped modes",
    "Shipped ranking, no qualifier",
    "Shipped ranking + qualifier",
    "Vector",
    "Hybrid BM25 + vector",
    "Shipped ranking + embedder check",
    "Reranker",
    "Ceiling",
]


def retrieval_family(arm: str) -> str:
    if arm == leaderboard.MEMORY_OFF:
        return "Memory off"
    if arm == "harness-domain+none":
        return "Shipped ranking, no qualifier"
    if arm == "harness-domain":
        return "Shipped baseline"
    if arm == "harness-domain-oracle-scopes":
        return "Ceiling"
    if arm.startswith(("lexical-", "fts5-", "tfidf")):
        return "Lexical"
    if arm.startswith("harness-filenames+"):
        return "Shipped ranking + embedder check"
    if arm.startswith("harness-domain+"):
        return "Shipped ranking + qualifier"
    if arm.startswith("harness-"):
        return "Other shipped modes"
    if arm.startswith("hybrid-"):
        return "Hybrid BM25 + vector"
    if arm.startswith("rerank-"):
        return "Reranker"
    return "Vector"


def dev_pick(arms: list[str], dev_value) -> str:
    """Pick by the dev split, as the selection rules require. Break ties by the arm name."""
    return max(sorted(arms), key=dev_value)


def chars_per_exact(chars: float | None, exact: float | None) -> str:
    """Memory text per correct packet. Both values average over the same queries, so their ratio is exact."""
    if chars is None:
        return NOT_RECORDED
    return f"{chars / exact:,.0f}" if exact else "—"


NOT_RUN_LIVE = '<span class="muted-text">not run live</span>'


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


def scatter(points: list[tuple[str, float, float, int]], names: list[str]) -> str:
    """Plot dev against test exact. Points below the diagonal did worse on test than on dev."""
    left, top, size = 56, 10, 300
    lo = max(0.0, min(min(p[1], p[2]) for p in points) - 0.05)

    def sx(v: float) -> float:
        return left + (v - lo) / (1 - lo) * size

    def sy(v: float) -> float:
        return top + size - (v - lo) / (1 - lo) * size

    out = [svg_open(left + size + 20, top + size + 46)]
    for tick in [t / 10 for t in range(0, 11) if t / 10 >= lo]:
        out.append(
            f'<line x1="{left}" x2="{left + size}" y1="{sy(tick)}" y2="{sy(tick)}" stroke="var(--grid)"/>'
        )
        out.append(
            f'<text x="{left - 8}" y="{sy(tick) + 4}" text-anchor="end" class="muted">{tick:.0%}</text>'
        )
        if round(tick * 10) % 2 == 0:
            out.append(
                f'<text x="{sx(tick)}" y="{top + size + 18}" text-anchor="middle" class="muted">{tick:.0%}</text>'
            )
    out.append(
        f'<line x1="{sx(lo)}" y1="{sy(lo)}" x2="{sx(1)}" y2="{sy(1)}" stroke="var(--axis)"/>'
    )
    out.append(
        f'<text x="{left + size / 2}" y="{top + size + 40}" text-anchor="middle">Dev exact (tuning)</text>'
    )
    out.append(
        f'<text x="14" y="{top + size / 2}" transform="rotate(-90 14 {top + size / 2})" text-anchor="middle">Test exact</text>'
    )

    for name, dev, test, series in points:
        tip = f"{name}: dev {dev:.1%}, test {test:.1%}, gap {test - dev:+.1%}"
        out.append(
            f'<g data-tip="{esc(tip)}"><circle cx="{sx(dev):.1f}" cy="{sy(test):.1f}" r="10" fill="transparent"/>'
            f'<circle cx="{sx(dev):.1f}" cy="{sy(test):.1f}" r="4.5" fill="var({SERIES[series]})" '
            f'stroke="var(--surface)" stroke-width="2"/></g>'
        )

    return legend(names) + "".join(out) + "</svg>"


def interval_text(result: dict, unit: str = " pts") -> str:
    low, high = result["ci95"]
    return f"{result['difference'] * 100:+.1f}{unit} (95% {low * 100:+.1f} to {high * 100:+.1f})"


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


RESULT_BADGES = {
    "better": '<span class="badge ok">Better</span>',
    "worse": '<span class="badge worse">Worse</span>',
    "no clear difference": '<span class="badge even">No clear difference</span>',
}
QUALIFIER_NAMES = {
    "none": "No qualifier",
    "keywords": "Shipped keywords",
    "keywords-filenames": "Keywords + module names",
}


def qualifier_name(arm: str) -> str:
    return QUALIFIER_NAMES.get(arm, arm)


def best_by_dev(rows: list[dict], metric: str) -> dict | None:
    """Pick by the dev split, as the selection rules require. Break ties by the arm name."""
    rows = sorted(rows, key=lambda r: r["arm"])
    return max(
        rows,
        key=lambda r: (
            r["dev"][metric] or 0.0,
            -(r["dev"].get("extra_per_query") or 0.0),
        ),
        default=None,
    )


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


def effect_chart(steps: list[dict]) -> str:
    """Differences with 95% intervals, in points, one row per step that has an interval."""
    rows = [s for s in steps if s.get("result")]
    if not rows:
        return ""

    values = [
        v * 100 for s in rows for v in (*s["result"]["ci95"], s["result"]["difference"])
    ]
    lo = min(0.0, math.floor(min(values) / 10) * 10)
    hi = max(0.0, math.ceil(max(values) / 10) * 10)
    left, width, row_h = 300, 440, 28
    height = 34 + row_h * len(rows)

    def sx(v: float) -> float:
        return left + (v - lo) / ((hi - lo) or 1) * width

    out = [svg_open(left + width + 30, height + 22)]
    tick = lo
    while tick <= hi + 1e-9:
        x = sx(tick)
        out.append(
            f'<line x1="{x}" x2="{x}" y1="18" y2="{height}" stroke="var(--grid)"/>'
        )
        out.append(
            f'<text x="{x}" y="{height + 16}" text-anchor="middle" class="muted">{tick:+.0f}</text>'
        )
        tick += 10 if hi - lo <= 80 else 20

    out.append(
        f'<line x1="{sx(0)}" x2="{sx(0)}" y1="14" y2="{height}" stroke="var(--axis)" stroke-width="1.5"/>'
    )
    out.append(
        f'<text x="{sx(0)}" y="10" text-anchor="middle" class="muted">no change</text>'
    )

    for n, s in enumerate(rows):
        y = 34 + n * row_h
        r = s["result"]
        a, b = (v * 100 for v in r["ci95"])
        mid = r["difference"] * 100
        tip = f"{s['step']}: {s['with']} minus {s['without']}, {s['measure'].lower()}: {interval_text(r)}"
        out.append(
            f'<text x="{left - 12}" y="{y + 4}" text-anchor="end">{esc(s["step"])}</text>'
        )
        out.append(
            f'<g data-tip="{esc(tip)}"><rect x="{left}" y="{y - 12}" width="{width}" height="24" fill="transparent"/>'
            f'<line x1="{sx(a)}" x2="{sx(b)}" y1="{y}" y2="{y}" stroke="var(--s1)" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="{sx(mid)}" cy="{y}" r="5" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/>'
            f'<text x="{sx(b) + 8}" y="{y + 4}" class="ink halo">{mid:+.1f}</text></g>'
        )

    return "".join(out) + "</svg>"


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
        ranks, seen = [], {}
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


def total(rows: list[dict], key: str) -> str:
    """Sum a per-task field. A run that lacks the field for any task did not record it."""
    values = [r.get(key) for r in rows]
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

    codex = sum(agent)
    end_to_end = (
        NOT_RECORDED
        if any(m is None for m in memory)
        else f"{(codex + sum(memory)) / passed:,.1f}"
    )

    return [
        ("Codex seconds per correct result", f"{codex / passed:,.1f}"),
        ("End-to-end seconds per correct result", end_to_end),
    ]


def ratio_chart(
    rows: list[tuple[str, float, str]], reference: float, unit: str, better: str
) -> str:
    """Bars against a reference line at memory off. One series, so the title names it."""
    left, width, row_h = 200, 360, 26
    top_value = max(max(v for _, v, _ in rows), reference) * 1.15
    height = row_h * len(rows) + 34
    out = [svg_open(left + width + 110, height)]
    x_ref = left + reference / top_value * width

    # The reference line goes first, so bars and their labels sit on top of it.
    out.append(
        f'<line x1="{x_ref}" x2="{x_ref}" y1="0" y2="{height - 22}" stroke="var(--muted)"/>'
    )

    for n, (name, value, tip) in enumerate(rows):
        y = n * row_h + 8
        w = max(value / top_value * width, 0.5)
        out.append(
            f'<text x="{left - 10}" y="{y + 12}" text-anchor="end">{esc(name)}</text>'
        )
        out.append(
            f'<g data-tip="{esc(tip)}"><rect x="{left}" y="{y - 2}" width="{width}" height="22" fill="transparent"/>'
            f'<path d="M{left},{y + 1}h{max(w - 4, 0)}a4,4 0 0 1 4,4v10a4,4 0 0 1 -4,4h-{max(w - 4, 0)}z" fill="var(--s1)"/></g>'
        )
        out.append(
            f'<text x="{left + w + 6}" y="{y + 12}" class="ink halo">{esc(unit.format(value))}</text>'
        )

    out.append(
        f'<text x="{x_ref}" y="{height - 6}" text-anchor="middle" class="muted">memory off</text>'
    )
    out.append(
        f'<text x="{left + width + 100}" y="{height - 6}" text-anchor="end" class="muted">{esc(better)}</text>'
    )
    return "".join(out) + "</svg>"


def outcome_rows(rows: list[dict], passed_key: str = "pass") -> dict:
    """Compute correctness, token, and time outcomes for one configuration."""
    n = len(rows)
    passed = sum(bool(r[passed_key]) for r in rows)
    inp = sum(r["usage"]["input_tokens"] for r in rows)
    unc = sum(
        r["usage"]["input_tokens"] - r["usage"]["cached_input_tokens"] for r in rows
    )
    out = sum(r["usage"].get("output_tokens", 0) for r in rows)
    seconds = [r.get("seconds") for r in rows]
    memory = [
        (
            (r.get("labels") or {}).get("latency_ms")
            if "labels" in r
            else r.get("memory_ms")
        )
        for r in rows
    ]

    agent = sum(seconds) if None not in seconds else None
    overhead = sum(m or 0 for m in memory) / 1000 if None not in memory else None

    return {
        "tasks": n,
        "passed": passed,
        "rate": passed / n,
        "input_task": inp / n,
        "input_pass": inp / passed if passed else None,
        "uncached_pass": unc / passed if passed else None,
        "output_pass": out / passed if passed else None,
        "seconds_task": agent / n if agent is not None else None,
        "memory_ms": sorted(m or 0 for m in memory)[n // 2]
        if None not in memory
        else None,
        "e2e_pass": (agent + (overhead or 0)) / passed
        if agent is not None and passed
        else None,
    }


def impact_numbers(results: Path) -> list[tuple[str, dict]]:
    configs = []
    for mode, name in CODING_ARMS:
        paths = sorted((results / "coding").glob(f"*/{mode}/tasks.json"))
        if paths:
            configs.append(
                (
                    name,
                    outcome_rows([r for p in paths for r in json.loads(p.read_text())]),
                )
            )
    return configs


def impact_section(results: Path, live: list[Path]) -> str:
    configs = impact_numbers(results)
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
    for path in live:
        data = json.loads(path.read_text())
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
            paired += f'<p class="note">Paired run {esc(path.parent.name)}, {esc(data["presets"]["after"])} minus memory off: {esc("; ".join(parts))}.</p>'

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
    rows: list[tuple[str, float, float, float]],
    lo: float,
    hi: float,
    title: str,
    tick: Callable[[float], str] = lambda v: f"{v:+.2f}",
    tip: Callable[[str, float, float, float], str] = lambda name, mid, a, b: (
        f"{name}: {mid:+.3f} pass rate vs fixed, 95% interval {a:+.3f} to {b:+.3f}"
    ),
) -> str:
    """Draw each estimate with its 95% interval. The defaults label pass-rate changes."""

    # About 7 units per character at the page font. Long labels widen the label column.
    char = 7
    left = max(250, char * max((len(r[0]) for r in rows), default=0) + 20)
    width, row_h = 200, 26
    total = left + width + 32
    height = 30 + row_h * len(rows)

    def sx(v: float) -> float:
        return left + (v - lo) / (hi - lo) * width

    title_x = left if left + char * len(title) <= total else 8
    out = [
        svg_open(total, height + 18),
        f'<text x="{title_x}" y="12" class="ink">{esc(title)}</text>',
    ]

    for value in dict.fromkeys((lo, 0.0, hi)):
        # Leave out the zero label when it would overlap an end label. The zero line stays.
        if value == 0.0 and lo < 0 < hi and min(sx(0) - sx(lo), sx(hi) - sx(0)) < 52:
            continue
        out.append(
            f'<text x="{sx(value)}" y="{height + 12}" text-anchor="middle" class="muted">{esc(tick(value))}</text>'
        )
    out.append(
        f'<line x1="{sx(0)}" x2="{sx(0)}" y1="20" y2="{height}" stroke="var(--axis)"/>'
    )

    for n, (name, mid, a, b) in enumerate(rows):
        y = 30 + n * row_h
        out.append(
            f'<text x="{left - 10}" y="{y + 4}" text-anchor="end">{esc(name)}</text>'
        )
        out.append(
            f'<g data-tip="{esc(tip(name, mid, a, b))}"><rect x="{left}" y="{y - 10}" width="{width}" height="20" fill="transparent"/>'
            f'<line x1="{sx(a)}" x2="{sx(b)}" y1="{y}" y2="{y}" stroke="var(--s1)" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="{sx(mid)}" cy="{y}" r="4.5" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/></g>'
        )
    return "".join(out) + "</svg>"


def pending(title: str, why: str, command: str) -> str:
    return (
        f'<div class="card"><span class="badge pending">Pending</span> <strong>{esc(title)}</strong>'
        f"<p>{esc(why)}</p><pre>{esc(command)}</pre></div>"
    )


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


def live_section(paths: list[Path]) -> str:
    if not paths:
        return pending(
            "Paired live runs",
            "No paired Codex comparison exists yet.",
            "make compare BASELINE=learned CANDIDATE=<preset> SUITE=print ROUNDS=2",
        )

    cards = []
    for path in paths:
        data = json.loads(path.read_text())
        columns, measures = [], {}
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
            f'<div class="card"><h3>{esc(path.parent.name)} · {esc(", ".join(suites))} suite · '
            f"{data['scores']['before']['trials']} tasks per arm</h3>{measure_table(columns, list(measures.items()))}{note}</div>"
        )

    return (
        '<p><span class="badge part">Early evidence</span> These paired runs have few tasks per arm. They show the '
        "workflow and the direction of an effect, not its size. Phase 4 of the plan repeats them with at least two "
        "rounds per suite.</p>" + "".join(cards)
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


def external_section(paths: list[Path]) -> str:
    if not paths:
        return pending(
            "External comparison",
            "No VibeMemBench comparison exists yet.",
            "poetry run python benchmarks/vibemembench.py run runs/vibemembench-01 ...",
        )

    cards, skipped = [], []
    for path in paths:
        data = json.loads(path.read_text())
        arms = list(data["summary"])

        # An aborted run leaves arms with different cases. Its numbers compare nothing, so the report names it only.
        cases = [
            frozenset(r["case"] for r in data["results"] if r["arm"] == arm)
            for arm in arms
        ]
        if not cases or not cases[0] or len(set(cases)) > 1:
            skipped.append(path.parent.name)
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
            f'<div class="card"><h3>{esc(path.parent.name)}</h3>{measure_table(arms, rows_out)}</div>'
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


EMBEDDER_FAMILIES = (
    "Vector",
    "Hybrid BM25 + vector",
    "Shipped ranking + embedder check",
    "Reranker",
)


def chosen_rows(chosen: dict, ledger: dict | None) -> list[tuple[str, ...]]:
    """Rows from results/decisions.json. Dev, test, and seed-2027 values come from the ledger."""
    board = (
        {r["arm"]: r for r in leaderboard.ranked(ledger, "retrieval")} if ledger else {}
    )
    approved = chosen.get("status") == "approved"

    rows = []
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
    rows = [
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


def render(args: argparse.Namespace) -> str:
    results = args.results
    models = args.models if (args.models / "retrieval-screen.json").exists() else None

    retrieval_path = (
        models / "retrieval-screen.json"
        if models
        else results / "screen-retrieval.json"
    )
    qualifier_path = (
        models / "qualifier-screen.json"
        if models
        else results / "screen-qualifier.json"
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

    ledger = load(results / "leaderboard.json")
    chosen = load(results / "decisions.json")
    pooled = load(results / "live-summary.json")

    live = sorted(
        p
        for p in args.runs.glob("*/comparison.json")
        if "presets" in json.loads(p.read_text())
    )
    external = sorted(
        p
        for p in args.runs.glob("vibemembench-*/comparison.json")
        if not p.parent.name.startswith(
            ("vibemembench-stage-a-", "vibemembench-phase9-", "vibemembench-phase10-")
        )
    )
    stage_a = load(results / "stage-a-summary.json")
    phase7 = load(results / "phase7-summary.json")
    phase9 = load(results / "phase9-summary.json")
    phase10 = load(results / "phase10-summary.json")

    try:
        commit = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"

    def source(path: Path) -> str:
        return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)

    coding = (results / "coding").exists()
    stages = [
        (
            "Live coding evaluation",
            "ok" if coding else "pending",
            "5 configurations × 14 live Codex tasks, with memory off",
        ),
        ("Labeled fixture", "ok", "133 records, 352 queries, 150 prompts"),
        (
            "Model-free screens",
            "ok",
            "Lexical, FTS5, TF-IDF, shipped modes, module-name qualifier",
        ),
        (
            "Model screens",
            "ok" if models else "pending",
            "Embedders, hybrids, reranker, Laya, local LLM",
        ),
        (
            "Leaderboard",
            "ok" if ledger else "pending",
            "Every configuration tried, ranked on dev with guardrails",
        ),
        ("Vector indexes", "ok", "6 backends at 133, 10,000, and 50,000 records"),
        ("Policy simulation", "ok", "8 variants × 4 assumption sets × 10 seeds"),
        (
            "Paired live runs",
            "part" if live else "pending",
            f"{len(live)} early comparisons" if live else "Needs quota approval",
        ),
        (
            "Other memory systems",
            "part" if stage_a or external else "pending",
            f"Stage A: {len(stage_a['common_cases'])} VibeMemBench cases, arms {', '.join(stage_a['arms'])}"
            if stage_a
            else f"{len(external)} early VibeMemBench runs"
            if external
            else "After freeze",
        ),
    ]

    words = {"ok": "Done", "part": "Partial", "pending": "Pending"}
    status = "".join(
        f'<tr><td>{esc(a)}</td><td class="l"><span class="badge {b}">{words[b]}</span></td><td class="l">{esc(c)}</td></tr>'
        for a, b, c in stages
    )
    model_card = (
        ""
        if models
        else pending(
            "Model screens",
            "Embedders, the hybrid and reranker arms, Laya, and the local LLM run on the Mac. Their results replace the built-in tables in this section.",
            'make screen-models SCREEN_ARGS="--device mps --laya --laya-model .model --llm-url http://127.0.0.1:8080/v1"',
        )
    )

    sections = [
        ("impact", "Impact"),
        ("tools", "Tool effects"),
        ("status", "Status"),
        ("decisions", "Decisions"),
        ("leaderboard", "Leaderboard"),
        ("retrieval", "Retrieval"),
        ("qualifiers", "Qualifiers"),
        ("indexes", "Indexes"),
        ("policy", "Policy"),
        ("live", "Live runs"),
        ("external", "Other systems"),
        ("limits", "Limits"),
    ]
    nav = " · ".join(f'<a href="#{k}">{esc(v)}</a>' for k, v in sections)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Project memory: component study</title><style>{CSS}</style></head><body><div class="viz-root"><main>
<button class="toggle" id="theme" type="button">Light / dark</button>
<h1>Project memory: component study</h1>
<p class="meta">Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC · commit {esc(commit)} · fixture {esc(retrieval["protocol"]["fixture_sha256"][:12])}</p>
<p>This report tracks how the project memory system improves correctness, token cost, and speed for Codex, which
combination of store, embedder, qualifier, and policy does that best, and how it compares with other memory systems. Each
section names its source. Simulated results are labeled.</p>
<nav class="nav">{nav}</nav>
{impact_section(results, live)}
{tools_section(ledger, policy)}
<h2 id="status">Status</h2><div class="card"><table><thead><tr><th>Stage</th><th style="text-align:left">State</th>
<th style="text-align:left">Scope</th></tr></thead><tbody>{status}</tbody></table></div>
{decisions(ledger, indexes, policy, chosen)}
{leaderboard_section(ledger)}
<h2 id="evidence">Component evidence</h2>
<p>The sections below hold the detail behind the leaderboard: retrieval finalists and query types, qualifier
finalists, vector indexes, and the policy simulation.</p>
{retrieval_section(retrieval, source(retrieval_path), ledger, model_card)}
{qualifier_section(qualifier, retrieval, source(qualifier_path))}
{index_section(indexes)}
{policy_section(policy)}
<h2 id="live">Live run details</h2>
{live_summary_section(pooled)}
{f"<details><summary>Show the measure tables of each paired Codex run</summary>{live_section(live)}</details>" if live else live_section(live)}
<h2 id="external">Comparison with other memory systems</h2>{stage_a_section(stage_a)}
<h3>Phase 7: the notes with the frozen recall</h3>{phase7_section(phase7)}
<h3>Phase 9: notes from the git history</h3>{phase9_section(phase9)}
<h3>Phase 10: the git-notes-memory package</h3>{phase10_section(phase10)}
{f"<details><summary>Show the early VibeMemBench runs with Hindsight</summary>{external_section(external)}</details>" if external else ""}
<h2 id="limits">Method and limits</h2><ul>
<li>The live coding evaluation ran each task once per configuration. Paired intervals come from <code>results/coding/bootstrap.json</code>.</li>
<li>The fixture is synthetic. Its module names match domain IDs, which favors module-name evidence. Real repositories need a live check.</li>
<li>Offline differences are paired by query. Their 95% intervals come from a percentile bootstrap with 10,000 resamples.</li>
<li>Tuning uses the dev split. A configuration advances only after the test split and a second fixture seed confirm it.</li>
<li>Index timings come from the host that ran <code>vector_indexes.py</code>, with random vectors.</li>
<li>The policy results come from a model of the agent. Paired live runs must confirm them.</li>
<li>Stage A makes one attempt per case and arm. Its VibeMemBench bases have no domain catalog, so the frozen arm uses keyword recall and the policy only. The catalog arm adds a generated catalog that no person reviewed.</li>
<li>Stage A runs the containers without network, and the upstream evaluator uses the host network. Two cases need network and stay out.</li></ul>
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
