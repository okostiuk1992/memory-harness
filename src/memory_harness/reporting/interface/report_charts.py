"""Inline SVG charts of the final report."""

import math
from collections.abc import Callable

from memory_harness.reporting.interface.report_html import (
    SERIES,
    esc,
    interval_text,
    legend,
    svg_open,
    wrap,
)
from memory_harness.reporting.interface.report_labels import label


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
