"""Select VibeMemBench targets, check out their bases, and pin their history pull requests.

The selection keeps Python cases and takes one case from each repository. It keeps the
smoke cases and fills the rest with a seeded sample. For each target, the history is the
four latest pull requests merged before the base commit that changed a file of the gold
patch. When fewer than four exist, the latest merged pull requests fill the rest. GitHub
supplies the metadata through the gh CLI. The cache uses the format that
``vibemembench.py prepare --cached-pulls`` reads.
"""

import argparse
import json
import random
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = Path(__file__).with_name("vibemembench-smoke.json")
HISTORY = 4
PR_NUMBER = re.compile(r"(?:\(#(\d+)\)\s*$|^Merge pull request #(\d+))")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout


def gh(path: str) -> object:
    return json.loads(
        subprocess.run(
            ["gh", "api", "--paginate", "--slurp", path],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )


def select(rows: list[dict], seed: int) -> list[dict]:
    """Return one Python case per repository: the smoke cases, then a seeded order."""
    smoke = {c["instance_id"] for c in json.loads(SMOKE.read_text())["cases"]}
    by_repo: dict[str, list[dict]] = {}
    for row in sorted(rows, key=lambda r: r["instance_id"]):
        if row["language"] == "python":
            by_repo.setdefault(row["repo"], []).append(row)
    rng = random.Random(seed)
    chosen = []
    for repo, cases in sorted(by_repo.items()):
        pinned = [c for c in cases if c["instance_id"] in smoke]
        chosen.append(pinned[0] if pinned else rng.choice(cases))
    first = [c for c in chosen if c["instance_id"] in smoke]
    rest = [c for c in chosen if c["instance_id"] not in smoke]
    rng.shuffle(rest)
    return first + rest


def patch_files(patch: str) -> list[str]:
    return sorted(set(re.findall(r"^diff --git a/(\S+) b/", patch, re.M)))


def candidates(clone: Path, base: str, files: list[str], target: int) -> list[int]:
    """Return pull request numbers from the history before base, newest first."""
    found: list[int] = []
    for paths in (files, []):
        log = git("-C", str(clone), "log", "--format=%s", base, "--", *paths)
        for subject in log.splitlines():
            match = PR_NUMBER.search(subject)
            if match:
                number = int(match.group(1) or match.group(2))
                if number < target and number not in found:
                    found.append(number)
    return found


def pull(repo: str, number: int, cache: Path) -> dict | None:
    """Fetch and cache one pull request. Return None if it was not merged."""
    path = cache / f"{repo.replace('/', '__')}-{number}.json"
    if path.exists():
        return json.loads(path.read_text())

    try:
        (pr,) = gh(f"repos/{repo}/pulls/{number}")
    except subprocess.CalledProcessError as exc:
        # A commit subject can cite an issue number. GitHub then has no such pull request.
        if "HTTP 404" in exc.stderr:
            return None
        raise

    if not pr.get("merged_at") or not pr.get("merge_commit_sha"):
        return None

    pages = gh(f"repos/{repo}/pulls/{number}/files?per_page=100")
    value = {
        key: pr[key]
        for key in ("number", "title", "html_url", "merged_at", "merge_commit_sha")
    }
    value["files"] = [item["filename"] for page in pages for item in page]
    path.write_text(json.dumps(value, indent=2) + "\n")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("parquet", type=Path)
    parser.add_argument("manifest", type=Path, help="The manifest to write.")
    parser.add_argument("--work", type=Path, default=ROOT / "runs/vmb")
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--seed", type=int, default=2026)

    args = parser.parse_args()
    # PyArrow is needed only to read the public dataset.
    import pyarrow.parquet

    rows = pyarrow.parquet.read_table(args.parquet).to_pylist()
    smoke = json.loads(SMOKE.read_text())
    cache = args.work / "pulls"
    cache.mkdir(parents=True, exist_ok=True)

    cases = []
    for spec in select(rows, args.seed):
        if len(cases) == args.count:
            break
        repo, name = spec["repo"], spec["instance_id"]
        clone = args.work / "repos" / repo.replace("/", "__")
        if not clone.exists():
            git(
                "clone",
                "-q",
                "--filter=blob:none",
                "--no-checkout",
                f"https://github.com/{repo}.git",
                str(clone),
            )

        base = args.work / "bases" / name
        if not base.exists():
            # A standalone clone, not a worktree. The runner copies the base for each
            # arm, and a copied worktree would share its index and HEAD with the base.
            git(
                "clone",
                "-q",
                "--filter=blob:none",
                "--no-checkout",
                f"https://github.com/{repo}.git",
                str(base),
            )
            git("-C", str(base), "checkout", "-q", "--detach", spec["base_commit"])

        target = int(name.rsplit("-", 1)[1])
        created = datetime.fromisoformat(spec["created_at"] + "+00:00")
        history, renamed = [], False
        for number in candidates(
            clone, spec["base_commit"], patch_files(spec["patch"]), target
        ):
            pr = pull(repo, number, cache)
            if pr and pr["html_url"] != f"https://github.com/{repo}/pull/{number}":
                # GitHub reports a renamed repository. The history check needs the name
                # that the dataset uses, so leave this case out.
                renamed = True
                break
            if pr and datetime.fromisoformat(pr["merged_at"]) < created:
                history.append(number)
            if len(history) == HISTORY:
                break

        if renamed:
            print(
                f"SKIP {name}: GitHub reports the repository under another name",
                flush=True,
            )
            continue
        if len(history) < HISTORY:
            print(f"SKIP {name}: only {len(history)} merged pull requests", flush=True)
            continue

        cases.append(
            {
                "instance_id": name,
                "base_commit": spec["base_commit"],
                "history_prs": sorted(history),
            }
        )
        print(f"{name}: history {sorted(history)}", flush=True)

    manifest = {
        key: smoke[key] for key in ("dataset", "revision", "split", "parquet_sha256")
    }
    manifest["selection"] = (
        f"Python cases, one per repository, the smoke cases first, then seed {args.seed}. "
        f"History: the {HISTORY} latest pull requests merged before the base commit that "
        "changed a gold-patch file, then the latest merged pull requests."
    )
    manifest["cases"] = cases
    args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{len(cases)} cases written to {args.manifest}")


if __name__ == "__main__":
    main()
