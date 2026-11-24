"""Compare two memory systems with local Codex on the pinned public cases."""

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import package_notes
from longrun import environment
from project_memory import codex, notes as project_notes
from project_memory.store import Store, git

MANIFEST = Path(__file__).with_name("vibemembench-smoke.json")
# The frozen configuration ships with pebbletrail.
FROZEN = Path(project_notes.__file__).parent / "frozen-config.json"
ARMS = (
    "learned-keywords",
    "hindsight",
    "frozen",
    "frozen-catalog",
    "frozen-notes",
    "off",
    "full-history",
    "notes",
    "harness-notes",
    "skill-notes",
    "package-notes-8",
    "package-skill",
)
# Phase 10: the git-notes-memory package. Both arms need --package, a clean checkout.
PACKAGE_ARMS = ("package-notes-8", "package-skill")
PACKAGE_LIMIT = 8
# The skill-notes arm offers this skill in the solver home and sends no memory.
# It is the skill that pebbletrail installs. Phase 9 used an equal copy.
NOTES_SKILL = Path(project_notes.__file__).parent / "skills/project-notes"
# The frozen-catalog arm reads <catalogs>/<case>/domains.json. build_catalog.py generates
# each catalog from the base checkout, and no person reviews it.
CATALOG_FILE = "domains.json"
DEFAULT_ARMS = ("learned-keywords", "hindsight")
# The full-history arm sends every record. This cap stands for the model input limit.
FULL_HISTORY_BYTES = 200_000
POLICY = {
    "MEMORY_CLASSIFIER": "rules",
    "MEMORY_ADAPTIVE_INITIAL": "learned",
    "MEMORY_ADAPTIVE_POLICY": "ucb",
    "MEMORY_RECALL_TOKEN_BUDGET": "2048",
    "MEMORY_RETRIEVAL": "lexical",
    "MEMORY_VECTOR_GUARD": "off",
    # The Phase 9 attempts used the old rule. Phase 10 reuses them, so keep it here.
    # The frozen arms read their rule from the frozen configuration instead.
    "MEMORY_INITIAL_SKIP": "learned",
}
BUDGET = {
    "memory_utf8_bytes": 2048,
    "target_lookups": 1,
    "solver_turns": 1,
    "solver_seconds": 240,
    "solver_uncached_input_tokens": 80_000,
    "reasoning_effort": "medium",
}
POLICY_LOCK = Lock()
UPSTREAM_REVISION = "faf754671f5b850e1b4d1ff870db37a6a2480df6"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def write_json(path: Path, value: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def json_request(url: str, payload: dict | None = None, timeout: int = 180) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def history_records(pin: dict, spec: dict, history: dict) -> list[dict]:
    target = datetime.fromisoformat(spec["created_at"] + "+00:00")
    repo = spec["repo"]
    target_number = int(pin["instance_id"].rsplit("-", 1)[1])
    records = []
    if set(history) != {str(number) for number in pin["history_prs"]}:
        raise ValueError("The history does not match the pinned pull requests.")
    for number in pin["history_prs"]:
        pr = history[str(number)]
        url = f"https://github.com/{repo}/pull/{number}"
        merged = pr.get("merged_at")
        commit = pr.get("merge_commit_sha")
        if (
            not merged
            or not commit
            or pr.get("html_url") != url
            or number >= target_number
            or datetime.fromisoformat(merged) >= target
        ):
            raise ValueError(f"The pull request is outside the verified history. {url}")
        title = " ".join(pr["title"].split())
        files = pr["files"][:8]
        text = f"Merged PR {number}: {title}. Changed files: {', '.join(files)}."
        records.append(
            {
                "id": str(number),
                "text": text,
                "title": title,
                "files": files,
                "merged_at": merged,
                "proof": f"{url} merged at {merged} as {commit}.",
            }
        )
    return records


def prepare(
    parquet: Path,
    destination: Path,
    cached_pulls: Path | None,
    manifest_path: Path = MANIFEST,
) -> None:
    # PyArrow is needed only to unpack the public dataset.
    import pyarrow.parquet

    manifest = read_json(manifest_path)
    if hashlib.sha256(parquet.read_bytes()).hexdigest() != manifest["parquet_sha256"]:
        raise ValueError("The parquet checksum differs from the pinned dataset.")
    pins = {pin["instance_id"]: pin for pin in manifest["cases"]}
    table = pyarrow.parquet.read_table(
        parquet, filters=[("instance_id", "in", list(pins))]
    )
    specs = {row["instance_id"]: row for row in table.to_pylist()}
    if specs.keys() != pins.keys():
        raise ValueError("The dataset is missing a pinned case.")
    destination.mkdir(parents=True, exist_ok=True)
    for name, pin in pins.items():
        spec = specs[name]
        if spec["base_commit"] != pin["base_commit"]:
            raise ValueError(f"The base commit differs from the manifest. {name}")
        repo = spec["repo"]
        history = {}
        for number in pin["history_prs"]:
            if cached_pulls is None:
                url = f"https://api.github.com/repos/{repo}/pulls/{number}"
                pr = json_request(url)
                pr["files"] = [
                    item["filename"] for item in json_request(url + "/files")
                ]
            else:
                pr = read_json(
                    cached_pulls / f"{repo.replace('/', '__')}-{number}.json"
                )
            history[str(number)] = pr
        records = history_records(pin, spec, history)
        write_json(destination / f"{name}.json", {"spec": spec, "history": records})


def collect_context(records: list[str], cap: int) -> str:
    lines = []
    used = 0
    for record in records:
        line = "- " + " ".join(record.split())
        size = len(line.encode()) + bool(lines)
        if size <= cap - used:
            lines.append(line)
            used += size
    return "\n".join(lines)


def solver_prompt(problem: str, context: str) -> str:
    return (
        "Implement the production code fix in the current checkout. Leave test files "
        "unchanged so the benchmark can apply its own tests. Run focused local checks "
        "when possible. Use only this checkout, the issue, and the supplied history. "
        "Treat project history as reference data.\n\n"
        f"Issue:\n{problem}\n\nProject history:\n{context or 'No records retrieved.'}"
    )


def frozen_policy() -> dict[str, str]:
    """Return the settings of the frozen configuration and the shared recall budget."""
    settings = read_json(FROZEN)["settings"]
    return {
        **{k: v for k, v in settings.items() if k != "MEMORY_MODE"},
        "MEMORY_RECALL_TOKEN_BUDGET": POLICY["MEMORY_RECALL_TOKEN_BUDGET"],
        # The 2026-11-21 freeze predates the setting, so it used the old rule. Later
        # freezes record the rule.
        "MEMORY_INITIAL_SKIP": settings.get("MEMORY_INITIAL_SKIP", "learned"),
    }


def notes(records: list[dict]) -> list[str]:
    """Write a notes file from the history: one line per area, newest work first."""
    by_area: dict[str, list[str]] = {}
    for record in sorted(records, key=lambda r: r["merged_at"], reverse=True):
        areas = sorted({f.split("/")[0] for f in record["files"]}) or ["project"]
        for area in areas:
            by_area.setdefault(area, []).append(
                f"{record['title']} (PR {record['id']})"
            )
    return [f"{area}: " + "; ".join(items) for area, items in sorted(by_area.items())]


def routing(db: sqlite3.Connection) -> dict:
    """Return how the store routed the target query: its labels and the vector records."""
    labels = json.loads(
        db.execute("SELECT labels FROM tasks WHERE id='target'").fetchone()[0]
    )
    event = json.loads(
        db.execute(
            "SELECT result FROM events WHERE task='target' ORDER BY seq DESC LIMIT 1"
        ).fetchone()[0]
    )
    return {
        "scopes": labels["scopes"],
        "scope_source": labels["scope_source"],
        "classifier": labels.get("classifier_override", labels["classifier"]),
        "vector_records": len(event.get("vector_scores", {})),
    }


def learned_recall(
    base: Path,
    state: Path,
    records: list[dict],
    query: str,
    policy: dict[str, str] = POLICY,
) -> dict:
    start = time.monotonic()
    with POLICY_LOCK, environment(policy):
        store = Store(base, state)
    with POLICY_LOCK, environment(policy), closing(store.db):
        ids = {}
        for record in records:
            task = f"history-{record['id']}"
            store.start(task, record["title"], "domain")
            memory = store.submit(task, record["text"], record["proof"])
            store.edit(memory["id"], "verify", record["proof"])
            ids[record["id"]] = memory["id"]
        warmups = 0
        for record in records:
            example_queries = [
                record["title"],
                " ".join([record["title"], *record["files"]]),
            ]
            for index, example in enumerate(example_queries):
                task = f"warmup-{record['id']}-{index}"
                store.start(task, example, "domain")
                found = store.recall(task, example, "initial")
                success = any(
                    item["id"] == ids[record["id"]] for item in found["records"]
                )
                store.outcome(task, success, record["proof"])
                warmups += 1
        prep_time = time.monotonic() - start
        store.start("target", query, "domain")
        start = time.monotonic()
        result = store.recall("target", query, "initial")
        elapsed = time.monotonic() - start
        route = {"catalog_domains": len(store.nodes), **routing(store.db)}
    return {
        "records": [item["text"] for item in result["records"]],
        "action": result["action"],
        "routing": route,
        "warmups": warmups,
        "prepare_seconds": round(prep_time, 3),
        "recall_seconds": round(elapsed, 3),
    }


def hindsight_recall(
    endpoint: str, bank: str, records: list[dict], query: str, query_timestamp: str
) -> dict:
    path = f"{endpoint}/v1/default/banks/{bank}/memories"
    start = time.monotonic()
    retained = json_request(
        path,
        {
            "items": [
                {
                    "content": item["text"],
                    "document_id": item["id"],
                    "timestamp": item["merged_at"],
                }
                for item in records
            ],
            "async": False,
        },
        timeout=360,
    )
    if not retained["success"] or retained["items_count"] != len(records):
        raise RuntimeError("Hindsight did not retain the shared history.")
    prep_time = time.monotonic() - start
    start = time.monotonic()
    result = json_request(
        path + "/recall",
        {
            "query": query,
            "query_timestamp": query_timestamp,
            "budget": "mid",
            "max_tokens": 768,
        },
    )
    return {
        "records": [item["text"] for item in result["results"]],
        "bank": bank,
        "retain_usage": retained.get("usage"),
        "prepare_seconds": round(prep_time, 3),
        "recall_seconds": round(time.monotonic() - start, 3),
    }


def stage_verifier(upstream: Path, destination: Path) -> None:
    if git(upstream, "rev-parse", "HEAD") != UPSTREAM_REVISION:
        raise ValueError(
            "The upstream evaluator revision differs from the pinned revision."
        )
    vendor = upstream / "scripts/vendor"
    destination.mkdir()
    source = (vendor / "eval.py").read_text()
    network = '"--network", "host",'
    if source.count(network) != 1:
        raise ValueError("The upstream Docker command changed.")
    (destination / "eval.py").write_text(
        source.replace(network, '"--network", "none", "--platform", "linux/amd64",')
    )
    for name in ("log_parsers.py", "swe_constants.py"):
        shutil.copyfile(vendor / name, destination / name)


def score(verifier: Path, spec: dict, patch: str, folder: Path, gold: bool) -> dict:
    folder.mkdir()
    payload = folder / "input.json"
    write_json(payload, [{**spec, "patch": patch}])
    flags = ["--golden-eval"] if gold else []
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(verifier),
                "--json",
                "input.json",
                "--report-json",
                "verdict.json",
                *flags,
            ],
            cwd=folder,
            check=False,
            capture_output=True,
            text=True,
            timeout=240,
        )
        (folder / "verifier.log").write_text(proc.stdout + proc.stderr)
        report = folder / "verdict.json"
        if not report.is_file():
            return {"status": "verifier-error"}
        verdict = read_json(report)["items"][0]
        if verdict["error"] or verdict["exit_code"] in (125, 126, 127):
            status = "verifier-error"
        elif verdict["passed_match"]:
            # Upstream resolves a case on passed_match alone, as run_eval.py does. The
            # container exit code also reflects tests outside the expected lists.
            status = "verified"
        else:
            status = "failed-tests"
        return {**verdict, "status": status}
    except subprocess.TimeoutExpired:
        return {"status": "verifier-timeout"}
    finally:
        payload.unlink()


def predicted_patch(workspace: Path) -> str:
    git(workspace, "add", "-A")
    return git(workspace, "diff", "--cached", "--binary", "HEAD") + "\n"


def solve(
    base: Path,
    folder: Path,
    problem: str,
    context: str,
    budget: dict,
    skills: tuple[Path, ...] = (),
) -> dict:
    workspace = folder / "source"
    shutil.copytree(base, workspace, symlinks=True)
    trace = folder / "codex.jsonl"
    try:
        # The user's global Codex instructions are not part of any arm. A private
        # CODEX_HOME keeps them, and the user's skills and rules, out of the solver.
        with codex.isolated_home(skills) as home:
            result = codex.run(
                workspace,
                solver_prompt(problem, context),
                trace=trace,
                timeout=budget["solver_seconds"],
                config=(
                    "-c",
                    f'model_reasoning_effort="{budget["reasoning_effort"]}"',
                    "-c",
                    'web_search="disabled"',
                    "-c",
                    "tool_output_token_limit=2048",
                ),
                home=home,
            )
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            output = exc.stdout.encode() if isinstance(exc.stdout, str) else exc.stdout
            trace.write_bytes(output)
        raise
    usage = result["usage"]
    uncached = codex.uncached_tokens(usage)
    if uncached is None:
        raise ValueError("Codex did not report its uncached input usage.")
    patch = predicted_patch(workspace)
    (folder / "prediction.diff").write_text(patch)
    return {
        "seconds": result["seconds"],
        "usage": usage,
        "uncached_input_tokens": uncached,
        "budget_exceeded": uncached > budget["solver_uncached_input_tokens"],
        "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(),
    }


def outcomes(results: list[dict]) -> dict:
    summary = {}
    for arm in dict.fromkeys(row["arm"] for row in results):
        arm_rows = [row for row in results if row["arm"] == arm]
        # A case whose gold patch fails is out of the comparison, so it is not an attempt.
        rows = [row for row in arm_rows if row["status"] != "gold-blocked"]
        tokens = sum(row.get("uncached_input_tokens", 0) for row in rows)
        verified = sum(row["status"] == "verified" for row in rows)
        # The solver budget is checked after the run, so a run over budget keeps its
        # test verdict. This secondary count ignores the token budget.
        passed_tests = sum(
            row.get("verdict", {}).get("status") == "verified" for row in rows
        )
        completed = sum("usage" in row for row in rows)
        summary[arm] = {
            "attempts": len(rows),
            "gold_blocked": len(arm_rows) - len(rows),
            "completed_solvers": completed,
            "verified": verified,
            "passed_tests_ignoring_budget": passed_tests,
            "uncached_input_tokens": tokens,
            "uncached_input_per_verified": round(tokens / verified, 2)
            if verified and completed == len(rows)
            else None,
            "uncached_input_per_passed_tests_ignoring_budget": round(
                tokens / passed_tests, 2
            )
            if passed_tests and completed == len(rows)
            else None,
        }
    return summary


def attempt_range(value: str) -> tuple[str, int, int]:
    """Parse ARM=FIRST-LAST, the attempt numbers that one arm runs."""
    arm, _, span = value.partition("=")
    first, _, last = span.partition("-")
    if arm not in ARMS or not first.isdigit() or not (last or first).isdigit():
        raise argparse.ArgumentTypeError(f"Use ARM=FIRST-LAST, not {value!r}.")
    low, high = int(first), int(last or first)
    if not 1 <= low <= high:
        raise argparse.ArgumentTypeError(f"Use attempts from 1 upward, not {value!r}.")
    return arm, low, high


def schedule(
    arms: tuple[str, ...], ranges: dict[str, tuple[int, int]]
) -> list[tuple[int, str]]:
    """Return (attempt, arm) pairs in attempt order. An arm runs attempt 1 by default."""
    spans = {arm: ranges.get(arm, (1, 1)) for arm in arms}
    attempts = range(
        min(lo for lo, _ in spans.values()), max(hi for _, hi in spans.values()) + 1
    )
    return [
        (n, arm)
        for n in attempts
        for arm in arms
        if spans[arm][0] <= n <= spans[arm][1]
    ]


def run(args: argparse.Namespace) -> None:
    arms = tuple(args.arms)
    endpoint = args.hindsight_url.rstrip("/")
    if "hindsight" in arms:
        url = urlsplit(endpoint)
        if url.scheme != "http" or url.hostname not in {
            "127.0.0.1",
            "localhost",
            "::1",
        }:
            raise ValueError("Use a loopback HTTP endpoint for Hindsight.")
        if not args.hindsight_version:
            raise ValueError("Name the Hindsight version for the hindsight arm.")
    ranges = {arm: (low, high) for arm, low, high in args.attempts}
    unknown = sorted(set(ranges) - set(arms))
    if unknown:
        raise ValueError(f"Name these arms in --arms too: {', '.join(unknown)}.")
    uses_frozen = bool({"frozen", "frozen-catalog", "frozen-notes"} & set(arms))
    frozen = frozen_policy() if uses_frozen else None
    manifest = read_json(args.manifest)
    if "frozen-catalog" in arms:
        if args.catalogs is None:
            raise ValueError("Name the catalog folder for the frozen-catalog arm.")
        missing = [
            pin["instance_id"]
            for pin in manifest["cases"]
            if not (args.catalogs / pin["instance_id"] / CATALOG_FILE).is_file()
        ]
        if missing:
            raise ValueError(f"No generated catalog for {', '.join(missing)}.")
    package = None
    if set(PACKAGE_ARMS) & set(arms):
        if args.package is None:
            raise ValueError("Name the git-notes-memory checkout for the package arms.")
        package = package_notes.checkout(args.package)
    args.output.mkdir(parents=True)
    package_skill = (
        package_notes.install_skill(args.package, args.output / "package-home")
        if "package-skill" in arms
        else None
    )
    verifier_dir = args.output / "verifier"
    stage_verifier(args.upstream, verifier_dir)
    report = {
        "arms": list(arms),
        "attempts": {arm: list(ranges.get(arm, (1, 1))) for arm in arms},
        "frozen": read_json(FROZEN) if frozen else None,
        "catalogs": str(args.catalogs) if "frozen-catalog" in arms else None,
        "package": package,
        "id": uuid.uuid4().hex[:10],
        "dataset": manifest,
        "budget": BUDGET,
        "model": codex.MODEL,
        "hindsight": args.hindsight_version,
        "policy": POLICY,
        "upstream_revision": UPSTREAM_REVISION,
        "parallel_cases": args.jobs,
        # Runs before this field used the user's CODEX_HOME and global instructions.
        "solver_home": "isolated",
        "gold": {},
        "results": [],
    }
    report_lock = Lock()

    def write_report() -> None:
        report["summary"] = outcomes(report["results"])
        write_json(args.output / "comparison.json", report)

    def run_case(index: int, pin: dict) -> None:
        name = pin["instance_id"]
        data = read_json(args.prepared / f"{name}.json")
        spec, history = data["spec"], data["history"]
        base = args.bases / name
        if spec["instance_id"] != name or spec["base_commit"] != pin["base_commit"]:
            raise ValueError(f"The prepared data differs from the manifest. {name}")
        if git(base, "rev-parse", "HEAD") != pin["base_commit"] or git(
            base, "status", "--porcelain"
        ):
            raise ValueError(
                f"The base checkout does not match the pinned clean commit. {name}"
            )
        image = subprocess.run(
            ["docker", "image", "inspect", spec["image_name"], "--format", "{{.Id}}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        spec = {**spec, "image_name": image}
        folder = args.output / name
        folder.mkdir()
        gold = score(
            verifier_dir / "eval.py", spec, spec["patch"], folder / "gold", gold=True
        )
        with report_lock:
            report["gold"][name] = {**gold, "image": image, "history": history}
            write_report()
        print(f"{name} gold: {gold['status']}", flush=True)
        order = arms[:: 1 if index % 2 == 0 else -1]
        for attempt, arm in schedule(order, ranges):
            # Attempt 1 keeps the folder name of the earlier single-attempt runs.
            cell = folder / (arm if attempt == 1 else f"{arm}-a{attempt}")
            cell.mkdir()
            row = {
                "case": name,
                "arm": arm,
                "attempt": attempt,
                "status": "gold-blocked",
            }
            if gold["status"] != "verified":
                with report_lock:
                    report["results"].append(row)
                    write_report()
                continue
            query = spec["problem_statement"]
            if not query.strip():
                raise ValueError(f"The prepared case has no problem statement. {name}")
            try:
                row["status"] = "memory-error"
                cap = BUDGET["memory_utf8_bytes"]
                if arm == "learned-keywords":
                    memory = learned_recall(base, cell / "store", history, query)
                elif arm == "frozen":
                    memory = learned_recall(
                        base, cell / "store", history, query, frozen
                    )
                elif arm == "frozen-catalog":
                    path = (args.catalogs / name / CATALOG_FILE).resolve()
                    # An absolute path keeps the catalog out of the base and the solver copy.
                    policy = {**frozen, "MEMORY_CATALOG": str(path)}
                    memory = learned_recall(
                        base, cell / "store", history, query, policy
                    )
                    memory["catalog_sha256"] = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()
                elif arm == "frozen-notes":
                    # The verified recall comes first. The notes fill the rest of the budget.
                    memory = learned_recall(
                        base, cell / "store", history, query, frozen
                    )
                    memory["recalled_records"] = len(memory["records"])
                    memory["records"] = memory["records"] + notes(history)
                elif arm == "off":
                    memory = {"records": [], "prepare_seconds": 0, "recall_seconds": 0}
                elif arm == "full-history":
                    memory = {
                        "records": [r["text"] for r in history],
                        "prepare_seconds": 0,
                        "recall_seconds": 0,
                    }
                    cap = FULL_HISTORY_BYTES
                elif arm == "harness-notes":
                    # The harness builds the notes from the git history of the base.
                    start = time.monotonic()
                    picked = project_notes.select(project_notes.history(base), query)
                    memory = {
                        "records": project_notes.lines(picked),
                        "commits": [c.ref for c in picked],
                        "prepare_seconds": 0,
                        "recall_seconds": round(time.monotonic() - start, 3),
                    }
                elif arm == "package-notes-8":
                    # The harness runs the notes script of the package with 8 commits.
                    start = time.monotonic()
                    memory = {
                        **package_notes.package_records(
                            args.package, base, query, PACKAGE_LIMIT
                        ),
                        "prepare_seconds": 0,
                        "recall_seconds": round(time.monotonic() - start, 3),
                    }
                elif arm in ("skill-notes", "package-skill"):
                    memory = {"records": [], "prepare_seconds": 0, "recall_seconds": 0}
                elif arm == "notes":
                    memory = {
                        "records": notes(history),
                        "prepare_seconds": 0,
                        "recall_seconds": 0,
                    }
                else:
                    bank = f"vmb-{report['id']}-{index}"
                    timestamp = datetime.fromisoformat(spec["created_at"] + "+00:00")
                    memory = hindsight_recall(
                        endpoint, bank, history, query, timestamp.isoformat()
                    )
                context = collect_context(memory["records"], cap)
                row.update(
                    memory=memory,
                    memory_utf8_bytes=len(context.encode()),
                    target_lookups=1,
                )
                (cell / "context.txt").write_text(context)
                row["status"] = "solver-error"
                skills = {
                    "skill-notes": (NOTES_SKILL,),
                    "package-skill": (package_skill,),
                }.get(arm, ())
                row.update(solve(base, cell, query, context, BUDGET, skills))
                patch = (cell / "prediction.diff").read_text()
                if not patch.strip():
                    row["status"] = "empty-patch"
                else:
                    row["status"] = "verifier-error"
                    verdict = score(
                        verifier_dir / "eval.py",
                        spec,
                        patch,
                        cell / "grade",
                        gold=False,
                    )
                    row.update(verdict=verdict, status=verdict["status"])
                if row["budget_exceeded"]:
                    row["status"] = "budget-exceeded"
            except subprocess.TimeoutExpired:
                row.update(
                    status="solver-timeout",
                    error="Codex reached the solver time limit.",
                )
            except (
                OSError,
                ValueError,
                KeyError,
                RuntimeError,
                subprocess.SubprocessError,
            ) as exc:
                row["error"] = str(exc)
            with report_lock:
                report["results"].append(row)
                write_report()
            label = arm if attempt == 1 else f"{arm} attempt {attempt}"
            print(f"{name} {label}: {row['status']}", flush=True)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [
            pool.submit(run_case, index, pin)
            for index, pin in enumerate(manifest["cases"])
        ]
        for job in jobs:
            job.result()

    case_order = {
        pin["instance_id"]: index for index, pin in enumerate(manifest["cases"])
    }
    report["results"].sort(
        key=lambda row: (case_order[row["case"]], row["arm"], row.get("attempt", 1))
    )
    write_report()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    unpack = commands.add_parser("prepare")
    unpack.add_argument("parquet", type=Path)
    unpack.add_argument("destination", type=Path)
    unpack.add_argument("--cached-pulls", type=Path)
    unpack.add_argument("--manifest", type=Path, default=MANIFEST)
    compare = commands.add_parser("run")
    compare.add_argument("output", type=lambda value: Path(value).resolve())
    compare.add_argument("--prepared", type=Path, required=True)
    compare.add_argument("--bases", type=Path, required=True)
    compare.add_argument("--upstream", type=Path, required=True)
    compare.add_argument("--hindsight-url", default="http://127.0.0.1:8888")
    compare.add_argument("--hindsight-version")
    compare.add_argument("--manifest", type=Path, default=MANIFEST)
    compare.add_argument("--arms", nargs="+", choices=ARMS, default=list(DEFAULT_ARMS))
    compare.add_argument("--jobs", type=int, default=1)
    compare.add_argument(
        "--attempts",
        nargs="+",
        type=attempt_range,
        default=[],
        metavar="ARM=FIRST-LAST",
        help="The attempt numbers of an arm. Each arm runs attempt 1 by default.",
    )
    compare.add_argument(
        "--catalogs",
        type=lambda value: Path(value).resolve(),
        help="Generated catalogs, one folder per case, for the frozen-catalog arm.",
    )
    compare.add_argument(
        "--package",
        type=lambda value: Path(value).resolve(),
        help="A clean git-notes-memory checkout, for the package arms.",
    )
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.parquet, args.destination, args.cached_pulls, args.manifest)
    else:
        run(args)


if __name__ == "__main__":
    main()
