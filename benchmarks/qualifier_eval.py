"""Compare task and domain labels on the held-out classifier fixture."""

import argparse
import hashlib
import json
from pathlib import Path

from classification import NODES, SUITES, keyword_labels, scope_correct

from project_memory.catalog import KINDS


def evaluate(predictions: list[str], export: Path | None) -> dict:
    fixture = {
        "domains": NODES,
        "kinds": list(KINDS),
        "prompts": {
            str(index): text for index, (text, _, _) in enumerate(SUITES["heldout"], 1)
        },
    }
    expected = {
        str(index): {"expected_kind": kind, "expected_scopes": scopes}
        for index, (_, kind, scopes) in enumerate(SUITES["heldout"], 1)
    }
    digest = hashlib.sha256(
        json.dumps([fixture, expected], sort_keys=True).encode()
    ).hexdigest()
    if export:
        export.write_text(
            json.dumps({**fixture, "fixture_sha256": digest}, indent=2) + "\n"
        )
    report = {
        "suite": "qualifier-heldout",
        "protocol": {"fixture_sha256": digest},
        "configurations": {"keywords": "Built-in keyword classifier"},
        "scores": {},
        "cases": {},
    }

    def score(name: str, answers: dict) -> None:
        if answers.keys() != expected.keys():
            raise ValueError(f"{name} must provide labels for every held-out case.")
        rows = []
        for key, labels in answers.items():
            kind, scopes = labels["kind"], labels["scopes"]
            if kind is not None and kind not in KINDS:
                raise ValueError(
                    f"{name} returned an invalid task class for case {key}."
                )
            if (
                not isinstance(scopes, list)
                or any(scope not in {*NODES, "unknown"} for scope in scopes)
                or len(scopes) != len(set(scopes))
                or ("unknown" in scopes and len(scopes) > 1)
            ):
                raise ValueError(
                    f"{name} returned invalid domain labels for case {key}."
                )
            fallback = labels.get("fallback")
            if fallback is not None and type(fallback) is not bool:
                raise ValueError(
                    f"{name} must report fallback as a boolean for case {key}."
                )
            row = {
                **expected[key],
                "case": key,
                "kind": kind,
                "scopes": scopes or ["unknown"],
                "fallback": fallback,
            }
            rows.append(row)
        report["cases"][name] = rows
        report["scores"][name] = {
            "trials": len(rows),
            "task_class_correct": sum(
                row["kind"] == row["expected_kind"] for row in rows
            ),
            "domain_labels_correct": sum(scope_correct(row) for row in rows),
            "both_correct": sum(
                row["kind"] == row["expected_kind"] and scope_correct(row)
                for row in rows
            ),
            "task_class_abstentions": sum(row["kind"] is None for row in rows),
            "domain_abstentions": sum(row["scopes"] == ["unknown"] for row in rows),
            "fallbacks": sum(row["fallback"] is True for row in rows)
            if all(row["fallback"] is not None for row in rows)
            else None,
        }

    score(
        "keywords",
        {
            key: {**keyword_labels(text, "domain"), "fallback": False}
            for key, text in fixture["prompts"].items()
        },
    )
    for spec in predictions:
        name, separator, path = spec.partition("=")
        if not separator or not name or name in report["scores"]:
            raise ValueError("Give each prediction file a distinct NAME=PATH.")
        data = json.loads(Path(path).read_text())
        if data["fixture_sha256"] != digest:
            raise ValueError(f"The fixture differs for {name}.")
        if (
            not isinstance(data["configuration"], str)
            or not data["configuration"].strip()
        ):
            raise ValueError(f"Supply a configuration description for {name}.")
        report["configurations"][name] = data["configuration"]
        score(name, data["labels"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--export-cases", type=Path)
    parser.add_argument(
        "--predictions", metavar="NAME=PATH", action="append", default=[]
    )
    args = parser.parse_args()
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        report = evaluate(args.predictions, args.export_cases)
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
