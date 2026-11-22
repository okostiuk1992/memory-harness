"""Compare `project-memory notes` with the notes script of the git-notes-memory package.

Phase 10, step 2. Run no model. For each case, build both notes from the base checkout and
the issue text. Record the bytes, the lines, the commit mentions, and the selected commits.
Check if 8 commits fit within the budget, for the optional arm `package-notes-8`.
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

from project_memory import notes

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "src/git_notes_memory/skills/project-notes/scripts/notes.py"
MENTION = re.compile(r"\((?:PR \d+|commit [0-9a-f]{7})\)")
WIDE_LIMIT = 8
# A cap that no note reaches, so the output shows each line that the selection makes.
NO_CAP = 1_000_000


def package_notes(script: Path, base: Path, task: str, limit: int, cap: int) -> dict:
    # -I keeps the package folder and the checkout off the import path.
    out = subprocess.check_output(
        [
            sys.executable,
            "-I",
            str(script),
            "--json",
            "--repo",
            str(base),
            "--task",
            task,
            "--limit",
            str(limit),
            "--bytes",
            str(cap),
        ],
        text=True,
    )
    data = json.loads(out)
    if not isinstance(data.get("notes"), str) or not isinstance(
        data.get("changes"), list
    ):
        raise ValueError(f"{script} printed JSON without notes and changes.")
    return data


def checkout(package: Path) -> dict:
    """Return the commit and the exact tag of a clean package checkout."""
    if git_output(package, "status", "--porcelain"):
        raise ValueError(f"The package checkout {package} has changes.")
    tag = subprocess.run(
        ["git", "-C", str(package), "describe", "--tags", "--exact-match"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    return {
        "path": str(package),
        "commit": git_output(package, "rev-parse", "HEAD"),
        "tag": tag or None,
    }


def git_output(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def package_records(package: Path, base: Path, task: str, limit: int) -> dict:
    """Return the package notes as records for the benchmark context, and their commits."""
    data = package_notes(package / SCRIPT, base, task, limit, notes.NOTES_BYTES)
    # The benchmark adds the "- " of each line again when it builds the context.
    records = [line.removeprefix("- ") for line in data["notes"].splitlines()]
    return {"records": records, "commits": [c["ref"] for c in data["changes"]]}


def install_skill(package: Path, home: Path) -> Path:
    """Install the project-notes skill with the package installer into a Codex home.

    Return the installed skill folder. The benchmark copies it into each solver home.
    """
    subprocess.run(
        [
            sys.executable,
            "-m",
            "git_notes_memory.cli",
            "install",
            "--global",
            "--agent",
            "codex",
            "--skill",
            "project-notes",
        ],
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "CODEX_HOME": str(home),
            "PYTHONPATH": str(package / "src"),
        },
    )
    folder = home / "skills/project-notes"
    if not (folder / "SKILL.md").is_file():
        raise ValueError(f"The package installer made no skill in {folder}.")
    return folder


def measure(text: str, commits: list[str]) -> dict:
    return {
        "bytes": len(text.encode()),
        "lines": len(text.splitlines()),
        "mentions": len(MENTION.findall(text)),
        "commits": commits,
    }


def compare(script: Path, base: Path, task: str) -> dict:
    picked = notes.select(notes.history(base), task)
    own = notes.render(notes.lines(picked))
    package = package_notes(script, base, task, notes.LIMIT, notes.NOTES_BYTES)
    wide = package_notes(script, base, task, WIDE_LIMIT, notes.NOTES_BYTES)
    whole = package_notes(script, base, task, WIDE_LIMIT, NO_CAP)
    return {
        "harness": measure(own, [c.ref for c in picked]),
        "package": measure(package["notes"], [c["ref"] for c in package["changes"]]),
        "package_8": {
            **measure(wide["notes"], [c["ref"] for c in wide["changes"]]),
            "fits": len(wide["changes"]) == WIDE_LIMIT
            and wide["notes"] == whole["notes"],
        },
        "text_differs": own != package["notes"],
        "commits_differ": [c.ref for c in picked]
        != [c["ref"] for c in package["changes"]],
    }


def summarize(rows: list[dict], commit: str, tag: str) -> dict:
    def spread(arm: str, key: str) -> dict:
        values = [r[arm][key] for r in rows]
        return {
            "median": statistics.median(values),
            "max": max(values),
            "total": sum(values),
        }

    return {
        "package_tag": tag,
        "package_commit": commit,
        "cases": len(rows),
        "text_differs": sum(r["text_differs"] for r in rows),
        "commits_differ": sum(r["commits_differ"] for r in rows),
        "package_8_fits": sum(r["package_8"]["fits"] for r in rows),
        "measures": {
            arm: {k: spread(arm, k) for k in ("bytes", "lines", "mentions")}
            for arm in ("harness", "package", "package_8")
        },
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--package", type=Path, required=True, help="A checkout of git-notes-memory."
    )
    parser.add_argument("--tag", default="v0.3.0")
    parser.add_argument(
        "--cases", type=Path, default=ROOT / "results/phase9-summary.json"
    )
    parser.add_argument("--vmb", type=Path, default=ROOT / "runs/vmb")
    a = parser.parse_args(argv)
    script = a.package / SCRIPT
    commit = subprocess.check_output(
        ["git", "-C", str(a.package), "rev-parse", "HEAD"], text=True
    ).strip()
    tagged = subprocess.check_output(
        ["git", "-C", str(a.package), "rev-list", "-n1", a.tag], text=True
    ).strip()
    if commit != tagged:
        parser.error(f"The package checkout is at {commit[:7]}, not at {a.tag}.")
    rows = []
    for case in json.loads(a.cases.read_text())["common_cases"]:
        spec = json.loads((a.vmb / "prepared" / f"{case}.json").read_text())["spec"]
        row = compare(script, a.vmb / "bases" / case, spec["problem_statement"])
        rows.append({"case": case, **row})
    summary = summarize(rows, commit, a.tag)
    a.output.write_text(json.dumps(summary, indent=1) + "\n")
    print(
        f"{summary['text_differs']} of {len(rows)} cases differ in text, "
        f"{summary['commits_differ']} in commits. 8 commits fit on "
        f"{summary['package_8_fits']}. Wrote {a.output}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
