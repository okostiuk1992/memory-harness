"""Screen task qualifiers on the labeled memory world without invoking Codex.

A qualifier returns a task class and domain labels for a prompt. The screen scores both
on held-out prompts. It reports results by prompt style, so a qualifier that only reads
explicit verbs or domain names shows its limit. The export contains dev labels only.

Built-in arms need no model. Model arms, such as Laya, another typed decision model, a
local language model, or an embedding classifier, write a label file. The same file can
also label retrieval queries. ``screen_retrieval.py --qualifier`` then measures the
effect of those labels on retrieval.
"""

import argparse
import hashlib
import json
import os
import re
import statistics
import time
from pathlib import Path

import memory_world
from longrun import environment

from project_memory.catalog import KINDS, classify


def nodes(catalog: dict) -> dict:
    return {d["id"]: d for d in catalog["domains"]}


def export(fixture: dict) -> dict:
    """Return the predictor input for prompts and retrieval queries. Only dev labels appear."""
    prompts = []
    for p in fixture["prompts"]:
        row = {k: p[k] for k in ("id", "project", "text", "split")}
        if p["split"] == "dev":
            row |= {
                "expected_kind": p["expected_kind"],
                "expected_scopes": p["expected_scopes"],
            }
        prompts.append(row)
    return {
        "fixture_sha256": fixture["fixture_sha256"],
        "kinds": list(KINDS),
        "catalogs": fixture["catalogs"],
        "prompts": prompts,
        "queries": [
            {k: q[k] for k in ("id", "project", "text", "split")}
            for q in fixture["queries"]
        ],
    }


def keyword_labels(text: str, catalog: dict) -> dict:
    with environment({"MEMORY_CLASSIFIER": "rules"}):
        labels = classify(text, nodes(catalog), "domain")
    return {"kind": labels["kind"], "scopes": labels["scopes"]}


def filename_labels(text: str, catalog: dict) -> dict:
    """Use keywords first. Use a module name that matches a domain only when keywords find none."""
    labels = keyword_labels(text, catalog)
    if labels["scopes"] == ["unknown"]:
        names = {}
        for d in catalog["domains"]:
            for alias in [d["id"], d["name"], *d.get("aliases", [])]:
                names[alias.casefold()] = d["id"]
        found = sorted(
            {
                names[m.casefold()]
                for m in re.findall(r"([\w-]+)\.py\b", text)
                if m.casefold() in names
            }
        )
        if found:
            labels["scopes"] = found
    return labels


def builtin_labels(fixture: dict, rows: list[dict]) -> dict[str, dict[str, dict]]:
    catalogs = fixture["catalogs"]
    return {
        "none": {r["id"]: {"kind": None, "scopes": ["unknown"]} for r in rows},
        "keywords": {
            r["id"]: keyword_labels(r["text"], catalogs[r["project"]]) for r in rows
        },
        "keywords-filenames": {
            r["id"]: filename_labels(r["text"], catalogs[r["project"]]) for r in rows
        },
    }


def validate(name: str, labels: dict, fixture: dict, rows: list[dict]) -> None:
    if labels.keys() != {r["id"] for r in rows}:
        raise ValueError(f"{name} must label every case exactly once.")
    for r in rows:
        value = labels[r["id"]]
        domains = set(nodes(fixture["catalogs"][r["project"]]))
        kind, scopes = value.get("kind"), value.get("scopes")
        if kind is not None and kind not in KINDS:
            raise ValueError(f"{name} returned an invalid task class for {r['id']}.")
        if (
            not isinstance(scopes, list)
            or not scopes
            or len(set(scopes)) != len(scopes)
            or any(s not in domains | {"unknown"} for s in scopes)
            or ("unknown" in scopes and len(scopes) > 1)
        ):
            raise ValueError(f"{name} returned invalid domain labels for {r['id']}.")


def score_prompts(fixture: dict, labels: dict) -> dict:
    out: dict = {}
    for split in ("dev", "test"):
        part = [p for p in fixture["prompts"] if p["split"] == split]
        groups = {"all": part}
        for key in ("kind_style", "domain_style"):
            for value in sorted({p[key] for p in part}):
                groups[f"{key}={value}"] = [p for p in part if p[key] == value]
        out[split] = {}
        for group, subset in groups.items():
            kind_ok = [labels[p["id"]]["kind"] == p["expected_kind"] for p in subset]
            scope_ok = [
                sorted(labels[p["id"]]["scopes"]) == sorted(p["expected_scopes"])
                for p in subset
            ]
            out[split][group] = {
                "prompts": len(subset),
                "kind_accuracy": round(statistics.fmean(kind_ok), 4),
                "scope_accuracy": round(statistics.fmean(scope_ok), 4),
                "both": round(
                    statistics.fmean(a and b for a, b in zip(kind_ok, scope_ok)), 4
                ),
                "scope_abstentions": sum(
                    labels[p["id"]]["scopes"] == ["unknown"] for p in subset
                ),
            }
    return out


def prompt_outcomes(fixture: dict, labels: dict) -> dict[str, dict[str, str]]:
    """Encode per-prompt results as strings of 0 and 1, in prompt ID order, per split."""
    out: dict[str, dict[str, str]] = {"kind": {}, "scope": {}, "both": {}}
    for split in ("dev", "test"):
        part = sorted(
            (p for p in fixture["prompts"] if p["split"] == split),
            key=lambda p: p["id"],
        )
        kind = [labels[p["id"]]["kind"] == p["expected_kind"] for p in part]
        scope = [
            sorted(labels[p["id"]]["scopes"]) == sorted(p["expected_scopes"])
            for p in part
        ]
        for name, values in (
            ("kind", kind),
            ("scope", scope),
            ("both", [a and b for a, b in zip(kind, scope)]),
        ):
            out[name][split] = "".join("1" if v else "0" for v in values)
    return out


def run(
    predictions: list[str], export_path: Path | None, seed: int = memory_world.SEED
) -> dict:
    fixture = memory_world.build(seed)
    if export_path:
        export_path.parent.mkdir(parents=True, exist_ok=True)
        export_path.write_text(json.dumps(export(fixture), indent=2) + "\n")
    prompts = fixture["prompts"]
    report = {
        "suite": "qualifier-screen",
        "protocol": {
            "fixture_sha256": fixture["fixture_sha256"],
            "world_version": memory_world.VERSION,
            "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "configurations": {
            "none": "No qualifier. Every prompt has an unknown class and scope.",
            "keywords": "Shipped keyword rules. Filenames do not count.",
            "keywords-filenames": "Shipped keyword rules, then a module name that matches a domain",
        },
        "scores": {},
        "detail": {},
        "labels": {},
        "outcomes": {},
    }

    def add(name: str, labels: dict, latency: float | None = None) -> None:
        validate(name, labels, fixture, prompts)
        detail = score_prompts(fixture, labels)
        report["detail"][name] = detail
        report["labels"][name] = labels
        report["outcomes"][name] = prompt_outcomes(fixture, labels)
        test = detail["test"]
        report["scores"][name] = {
            "test_kind_accuracy": test["all"]["kind_accuracy"],
            "test_scope_accuracy": test["all"]["scope_accuracy"],
            "test_both": test["all"]["both"],
            "test_implicit_kind_accuracy": test["kind_style=implicit"]["kind_accuracy"],
            "test_paraphrase_scope_accuracy": test["domain_style=paraphrase"][
                "scope_accuracy"
            ],
            "test_file_scope_accuracy": test["domain_style=file"]["scope_accuracy"],
            "median_label_ms": latency,
        }

    catalogs = fixture["catalogs"]
    for name, labels in builtin_labels(fixture, prompts).items():
        timer = {"keywords": keyword_labels, "keywords-filenames": filename_labels}.get(
            name
        )
        latency = None
        if timer:
            times = []
            for r in prompts:
                start = time.perf_counter()
                timer(r["text"], catalogs[r["project"]])
                times.append((time.perf_counter() - start) * 1000)
            latency = round(statistics.median(times), 3)
        add(name, labels, latency)
    for spec in predictions:
        name, separator, path = spec.partition("=")
        if not separator or not name or name in report["scores"]:
            raise ValueError("Give each label file a distinct NAME=PATH.")
        data = json.loads(Path(path).read_text())
        if data.get("fixture_sha256") != fixture["fixture_sha256"]:
            raise ValueError(f"The fixture differs for {name}.")
        if (
            not isinstance(data.get("configuration"), str)
            or not data["configuration"].strip()
        ):
            raise ValueError(f"Supply a configuration description for {name}.")
        report["configurations"][name] = data["configuration"]
        add(name, data["prompt_labels"], data.get("median_label_ms"))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--export", type=Path, help="Write the predictor input with dev labels only."
    )
    parser.add_argument(
        "--predictions", metavar="NAME=PATH", action="append", default=[]
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=memory_world.SEED,
        help="Fixture seed. Use another seed to confirm a selection on a fresh fixture.",
    )
    args = parser.parse_args()
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    try:
        result = run(args.predictions, args.export, args.seed)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    width = max(map(len, result["scores"]))
    print(
        f"{'arm':{width}}  kind   scope  both   implicit-kind  para-scope  file-scope"
    )
    for name, s in result["scores"].items():
        print(
            f"{name:{width}}  {s['test_kind_accuracy']:.3f}  {s['test_scope_accuracy']:.3f}  {s['test_both']:.3f}  "
            f"{s['test_implicit_kind_accuracy']:.3f}          {s['test_paraphrase_scope_accuracy']:.3f}       {s['test_file_scope_accuracy']:.3f}"
        )
