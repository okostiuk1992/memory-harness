"""Publish local experiment results with links to the preceding run."""

import argparse
import fcntl
import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from rule_reuse import SUITE_TASKS

LIVE_METRICS = (
    "trials",
    "passed",
    "uncached_input_tokens",
    "uncached_input_per_success",
    "recalls_after_rules",
    "cached_fraction",
)


def read(path: Path) -> dict:
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return data


def normalize(data: dict) -> tuple[str, dict, dict]:
    if data.get("suite") in (
        "initial-ranking",
        "qualifier-heldout",
        "retrieval-screen",
        "qualifier-screen",
    ):
        return data["suite"], data["protocol"], data["scores"]
    if "fixture_sha256" in data and isinstance(data.get("runs"), dict):
        scores = {}
        for arm, rows in data["runs"].items():
            scores[arm] = {
                "trials": len(rows),
                "exact": sum(row["exact"] for row in rows),
                "missing_records": sum(row["missing_records"] for row in rows),
                "extra_records": sum(row["extra_records"] for row in rows),
                "initial_context_bytes": sum(
                    row["initial_context_bytes"] for row in rows
                ),
                "classifier_fallbacks": sum(bool(row["fallback"]) for row in rows),
            }
        return "retrieval", {"fixture": data["fixture_sha256"]}, scores
    if "pairs" in data and "presets" in data:
        cases = [pair["before"] for pair in data["pairs"]]
        suite = cases[0]["suite"]
        if suite not in SUITE_TASKS:
            raise ValueError("The live experiment has an unsupported suite.")
        protocol = {
            "fixtures": sorted({case["fixture_sha256"] for case in cases}),
            "models": sorted({case["model"] for case in cases}),
            "codex": sorted({case["codex"] for case in cases}),
        }
        scores = {
            f"{arm} ({data['presets'][arm]})": {
                metric: values[metric] for metric in LIVE_METRICS
            }
            for arm, values in data["scores"].items()
        }
        return f"codex-{suite}", protocol, scores
    raise ValueError(
        "Supply an internal ranking, qualifier, retrieval, or paired Codex report."
    )


def number(value: int | float | None) -> str:
    return "—" if value is None else f"{value:,.4f}".rstrip("0").rstrip(".")


def table(scores: dict, old_scores: dict) -> str:
    rows = []
    for arm, metrics in scores.items():
        previous = old_scores.get(arm, {})
        same_count = metrics.get("trials") == previous.get("trials")
        for metric, value in metrics.items():
            old = previous.get(metric) if same_count else None
            delta = value - old if value is not None and old is not None else None
            change = (
                ("+" if delta > 0 else "") + number(delta) if delta is not None else "—"
            )
            label = f"{arm} · {metric.replace('_', ' ')}"
            rows.append(
                f'<tr><th scope="row">{escape(label)}</th><td>{number(value)}</td>'
                f"<td>{number(old)}</td><td>{change}</td></tr>"
            )
    return "\n".join(rows)


def render(run: dict, previous: dict | None, previous_dir: str | None) -> str:
    title = escape(run["track"].replace("-", " ").capitalize())
    link = (
        f'<a rel="prev" href="../{escape(previous_dir, quote=True)}/index.html">Previous experiment</a> · '
        if previous_dir
        else ""
    )
    compatible = previous is not None and previous["protocol"] == run["protocol"]
    note = (
        "Previous values use matching arms and trial counts."
        if compatible
        else "The previous experiment used different conditions."
        if previous
        else "This is the first experiment in this series."
    )
    old_scores = previous["scores"] if compatible else {}
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Experiment report</title>
<style>
:root {{ color-scheme: light dark; font: 1rem/1.5 system-ui, sans-serif; }}
body {{ max-inline-size: 64rem; margin: 2rem auto; padding-inline: 1rem; }}
.results {{ overflow: auto; }}
table {{ inline-size: 100%; border-collapse: collapse; }}
caption {{ text-align: start; font-weight: bold; padding-block: .5rem; }}
th, td {{ text-align: start; padding: .35rem .65rem; border-block-end: 1px solid GrayText; }}
td {{ text-align: end; font-variant-numeric: tabular-nums; white-space: nowrap; }}
</style>
<main>
<h1>{title}</h1>
<p><time datetime="{escape(run["created"])}">{escape(run["created"])}</time></p>
<nav aria-label="Experiment files">{link}<a href="result.json">Raw results</a></nav>
<p>{note}</p>
<div class="results" tabindex="0" role="region" aria-labelledby="results">
<table><caption id="results">Experiment metrics</caption>
<thead><tr><th scope="col">Arm and metric</th><th scope="col">Current</th>
<th scope="col">Previous</th><th scope="col">Change</th></tr></thead>
<tbody>{table(run["scores"], old_scores)}</tbody>
</table>
</div>
</main>
</html>
"""


def publish(source: Path, root: Path) -> Path:
    raw = source.read_text()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Supply a JSON report object.")
    track, protocol, scores = normalize(data)
    series = root / track
    series.mkdir(parents=True, exist_ok=True)
    with (series / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        history = sorted(series.glob("*/experiment.json"))
        previous_file = history[-1] if history else None
        previous = read(previous_file) if previous_file else None
        previous_dir = previous_file.parent.name if previous_file else None
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%S.%fZ")
        # The next directory sorts after its predecessor even if the clock moves back.
        name = max(stamp, previous_dir + "a") if previous_dir else stamp
        run = {
            "track": track,
            "created": now.isoformat(),
            "previous": previous_dir,
            "protocol": protocol,
            "scores": scores,
        }
        output = series / name
        with TemporaryDirectory(dir=series, prefix=".report-") as temp:
            stage = Path(temp)
            (stage / "result.json").write_text(raw)
            (stage / "experiment.json").write_text(json.dumps(run, indent=2) + "\n")
            (stage / "index.html").write_text(render(run, previous, previous_dir))
            stage.rename(output)
    return output / "index.html"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--root", type=Path, default=Path("runs/experiments"))
    args = parser.parse_args()
    try:
        print(publish(args.report, args.root).resolve())
    except (
        AttributeError,
        IndexError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
    ) as exc:
        parser.error(str(exc))
