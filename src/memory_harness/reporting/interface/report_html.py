"""HTML building blocks of the final report: escaping, number formats, tables, and the page style."""

import html

SERIES = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6"]


NOT_RECORDED = '<span class="muted-text">not recorded</span>'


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


NOT_RUN_LIVE = '<span class="muted-text">not run live</span>'


def interval_text(result: dict, unit: str = " pts") -> str:
    low, high = result["ci95"]
    return f"{result['difference'] * 100:+.1f}{unit} (95% {low * 100:+.1f} to {high * 100:+.1f})"


def legend(names: list[str]) -> str:
    return (
        '<div class="legend">'
        + "".join(
            f'<span><i style="background:var({SERIES[n]})"></i>{esc(name)}</span>'
            for n, name in enumerate(names)
        )
        + "</div>"
    )


def pending(title: str, why: str, command: str) -> str:
    return (
        f'<div class="card"><span class="badge pending">Pending</span> <strong>{esc(title)}</strong>'
        f"<p>{esc(why)}</p><pre>{esc(command)}</pre></div>"
    )
