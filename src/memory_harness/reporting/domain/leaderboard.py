"""Rank every memory configuration that the screens and live runs try.

The ledger keeps one entry per configuration with its first and last run, its commit, its
fixture, and a history with one line per changed result. Retrieval and qualifier entries
also keep one 0/1 outcome per query, so any two arms can be compared query by query. The
board ranks retrieval configurations by dev exact packets. Guardrails from the selection
rules decide which entries are eligible.
"""

import hashlib
import random
from typing import Any

from memory_harness.reporting.domain.sdebench_pooling import ALL_TASKS

# The first paragraph of the leaderboard script's description. A new ledger records it.
LEDGER_DESCRIPTION = "Keep a leaderboard of every memory configuration that the screens and live runs try."

BASELINE = "harness-domain"
CEILING = "harness-domain-oracle-scopes"
MEMORY_OFF = "memory-off"
# The outcome that each board compares query by query.
OUTCOME = {"retrieval": "exact", "qualifier": "both"}
BOOTSTRAP_SAMPLES = 10000
# These limits repeat the selection rules in docs/claude-code-plan.md, Phase 2.
COVERAGE_TYPES = ("id", "named", "alias")
COVERAGE_MARGIN = 0.02
MAX_EXTRA = 0.25
MAX_LATENCY_MS = 1000.0
METRIC_KEYS = (
    "exact",
    "complete",
    "extra_per_query",
    "records_per_query",
    "context_chars_per_query",
    "mrr",
)
TYPE_KEYS = (
    "id",
    "named",
    "alias",
    "paraphrase",
    "file",
    "multi",
    "none",
    "none_related",
)


def split_metrics(detail: dict) -> dict:
    """Keep the overall metrics and the per-type rates for one split."""
    out = {k: detail["all"].get(k) for k in METRIC_KEYS}
    for kind in TYPE_KEYS:
        if kind in detail:
            row = detail[kind]
            out[kind] = (
                row["none_abstained"] if kind.startswith("none") else row["complete"]
            )
    return out


def retrieval_entries(report: dict) -> list[dict]:
    fixture = report["protocol"]["fixture_sha256"]
    entries = []

    for arm, scores in report["scores"].items():
        latency = scores.get("median_lookup_ms")
        encode = scores.get("query_encode_ms")
        total = None if latency is None else latency + (encode or 0.0)
        entries.append(
            {
                "board": "retrieval",
                "arm": arm,
                "configuration": report["configurations"][arm],
                "fixture_sha256": fixture,
                "dev": split_metrics(report["detail"][arm]["dev"]),
                "test": split_metrics(report["detail"][arm]["test"]),
                "lookup_ms": total,
                **outcomes_of(report, arm),
            }
        )

    return entries


def outcomes_of(report: dict, arm: str) -> dict:
    """Return the per-query outcome strings of one arm, if the report has them."""
    found = report.get("outcomes", {}).get(arm)
    return {"outcomes": found} if found else {}


def qualifier_entries(report: dict, retrieval: dict | None) -> list[dict]:
    fixture = report["protocol"]["fixture_sha256"]
    entries = []

    for arm, scores in report["scores"].items():

        def split(name: str) -> dict:
            all_ = report["detail"][arm][name]["all"]
            styles = report["detail"][arm][name]
            return {
                "kind": all_["kind_accuracy"],
                "scope": all_["scope_accuracy"],
                "both": all_["both"],
                "implicit_kind": styles.get("kind_style=implicit", {}).get(
                    "kind_accuracy"
                ),
                "paraphrase_scope": styles.get("domain_style=paraphrase", {}).get(
                    "scope_accuracy"
                ),
                "file_scope": styles.get("domain_style=file", {}).get("scope_accuracy"),
            }

        downstream = {}
        if retrieval:
            key = BASELINE if arm == "keywords" else f"harness-domain+{arm}"
            if key in retrieval["detail"]:
                downstream = {
                    s: retrieval["detail"][key][s]["all"]["exact"]
                    for s in ("dev", "test")
                }

        entries.append(
            {
                "board": "qualifier",
                "arm": arm,
                "configuration": report["configurations"][arm],
                "fixture_sha256": fixture,
                "dev": {**split("dev"), "retrieval_exact": downstream.get("dev")},
                "test": {**split("test"), "retrieval_exact": downstream.get("test")},
                "lookup_ms": scores.get("median_label_ms"),
                **outcomes_of(report, arm),
            }
        )

    return entries


def index_entries(report: dict) -> list[dict]:
    """One entry per vector index. The vectors are seeded and random, so there is no fixture hash."""
    protocol = report["protocol"]
    fixture = f"random-vectors:dim={protocol['dim']}:k={protocol['k']}"
    sizes = sorted(report["sizes"], key=int)

    entries = []
    for backend in report["sizes"][sizes[0]]:
        per_size = {}
        for size in sizes:
            row = report["sizes"][size].get(backend)
            if not row:
                continue
            agree = next((v for k, v in row.items() if k.startswith("agreement")), None)
            per_size[size] = {
                "median_query_ms": row.get("median_query_ms"),
                "p95_query_ms": row.get("p95_query_ms"),
                "agreement": agree,
                "build_seconds": row.get("build_seconds"),
                "disk_bytes": row.get("disk_bytes"),
            }

        entries.append(
            {
                "board": "index",
                "arm": backend,
                "configuration": f"{backend} vector index",
                "fixture_sha256": fixture,
                "exact_search": report["sizes"][sizes[0]][backend].get("exact_search"),
                "index": per_size,
            }
        )

    return entries


POLICY_KEYS = (
    "pass_rate",
    "mean_uncached",
    "uncached_per_success",
    "required_at_start",
    "followups_per_task",
    "records_per_task",
)


def policy_entries(report: dict) -> list[dict]:
    """One entry per policy variant and assumption set. These results are simulated."""
    entries = []

    for assumptions, config in report["configurations"].items():
        for variant, result in config["variants"].items():
            versus = config["versus_baseline"].get(variant, {})
            entries.append(
                {
                    "board": "policy",
                    "arm": variant,
                    "configuration": f"{variant} under {assumptions} assumptions",
                    "fixture_sha256": f"simulation:{assumptions}",
                    "simulated": True,
                    "baseline": config["baseline"],
                    "policy": {k: result.get(k) for k in POLICY_KEYS},
                    "versus_baseline": versus,
                }
            )

    return entries


def live_entries(comparison: dict, source: str) -> list[dict]:
    entries = []

    for side in ("before", "after"):
        scores = comparison["scores"][side]
        cases = [c for pair in comparison["pairs"] for c in pair[side]["cases"]]
        suites = sorted({pair[side]["suite"] for pair in comparison["pairs"]})

        entries.append(
            {
                "board": "live",
                "arm": comparison["presets"][side],
                "configuration": f"Preset {comparison['presets'][side]} on {', '.join(suites)}",
                "fixture_sha256": ",".join(
                    sorted(
                        {pair[side]["fixture_sha256"] for pair in comparison["pairs"]}
                    )
                ),
                "source": source,
                "live": {
                    "trials": scores["trials"],
                    "passed": scores["passed"],
                    "uncached_input_tokens": scores["uncached_input_tokens"],
                    "input_tokens": scores.get("input_tokens"),
                    "output_tokens": scores.get("output_tokens"),
                    "uncached_input_per_success": scores.get(
                        "uncached_input_per_success"
                    ),
                    "recalls_after_rules": scores.get("recalls_after_rules"),
                    "records_at_start": sum(len(c["initial"]) for c in cases),
                    # Older comparisons lack wall time. Rank them by tokens alone.
                    "seconds_per_success": (
                        (
                            sum(c["seconds"] for c in cases)
                            + sum(c.get("memory_ms") or 0 for c in cases) / 1000
                        )
                        / scores["passed"]
                        if scores["passed"]
                        and all(c.get("seconds") is not None for c in cases)
                        else None
                    ),
                },
            }
        )

    return entries


# The values that an sde-bench entry keeps from the all-tasks row of its summary.
SDEBENCH_KEYS = (
    "tasks",
    "attempts",
    "solved",
    "corrections_per_task",
    "corrections_per_task_ci95",
    "uncached_input_per_task",
    "seconds_per_task",
)


def sdebench_entries(summary: dict, source: str) -> list[dict]:
    """Return one entry per arm of an sde-bench summary. The source names its session.

    The task set is the fixture, so only summaries of the same tasks rank together.
    """
    tasks = "\n".join(sorted(summary["common_tasks"]))
    fixture = hashlib.sha256(tasks.encode()).hexdigest()
    entries = []
    for arm in summary["arms"]:
        row = summary["summary"][ALL_TASKS][arm]
        entries.append(
            {
                "board": "sdebench",
                "arm": arm,
                "configuration": f"{arm} in {source}",
                "fixture_sha256": fixture,
                "source": source,
                "sdebench": {k: row.get(k) for k in SDEBENCH_KEYS},
            }
        )
    return entries


def live_suite(entry: dict) -> str:
    """Return the suites of a live entry. Its configuration ends with them."""
    return entry["configuration"].rpartition(" on ")[2]


def key(entry: dict) -> str:
    return "|".join(
        [
            entry["board"],
            entry["arm"],
            entry["configuration"],
            entry["fixture_sha256"],
            entry.get("source", ""),
        ]
    )


def changed(old: object, new: object) -> bool:
    """Compare results. A field that the old entry lacks is a schema addition, not a new result."""
    if isinstance(old, dict) and isinstance(new, dict):
        return any(
            key in old and changed(old[key], value) for key, value in new.items()
        )
    return old != new


def headline(entry: dict) -> dict:
    """The few numbers that the history keeps for each run of an entry."""
    board = entry["board"]

    if board in ("retrieval", "qualifier"):
        metric = "exact" if board == "retrieval" else "both"
        out = {
            "dev": entry["dev"].get(metric),
            "test": entry["test"].get(metric),
            "lookup_ms": entry.get("lookup_ms"),
        }
        if board == "retrieval":
            out["chars_per_query"] = entry["test"].get("context_chars_per_query")
        return out
    if board == "live":
        live = entry["live"]
        return {
            "passed": live["passed"],
            "trials": live["trials"],
            "uncached_per_success": live.get("uncached_input_per_success"),
            "seconds_per_success": live.get("seconds_per_success"),
        }
    if board == "sdebench":
        run = entry["sdebench"]
        return {
            "solved": run["solved"],
            "attempts": run["attempts"],
            "corrections_per_task": run["corrections_per_task"],
            "uncached_per_task": run["uncached_input_per_task"],
        }
    if board == "index":
        largest = max(entry["index"], key=int)
        row = entry["index"][largest]
        return {
            "records": int(largest),
            "median_query_ms": row["median_query_ms"],
            "agreement": row["agreement"],
        }

    policy = entry["policy"]
    return {
        "pass_rate": policy.get("pass_rate"),
        "uncached_per_success": policy.get("uncached_per_success"),
    }


def snapshot(entry: dict, stamp: str, run_commit: str) -> dict:
    return {"seen": stamp, "commit": run_commit, **headline(entry)}


def merge(ledger: dict, entries: list[dict], run_commit: str, stamp: str) -> int:
    """Insert new configurations and refresh existing ones. Return the number of new entries.

    stamp is the time of the run. A changed result appends one line to the entry's
    history, so earlier runs stay on record.
    """
    added = 0
    index = {key(e): e for e in ledger["entries"]}

    for entry in entries:
        existing = index.get(key(entry))
        if existing is None:
            entry.update(first_seen=stamp, last_seen=stamp, commit=run_commit, runs=1)
            entry["history"] = [snapshot(entry, stamp, run_commit)]
            ledger["entries"].append(entry)
            index[key(entry)] = entry
            added += 1
            continue

        if "history" not in existing:
            # Entries from before the history field start it with their last recorded run.
            existing["history"] = [
                snapshot(existing, existing["last_seen"], existing["commit"])
            ]
        if changed(existing, entry):
            runs = existing["runs"] + 1
            existing.update(entry)
            existing.update(last_seen=stamp, commit=run_commit, runs=runs)
            existing["history"].append(snapshot(existing, stamp, run_commit))
        else:
            # Re-adding an unchanged report is not a new attempt. New fields fill in without a new run.
            existing.update(entry)

    return added


def guardrails(entry: dict, baseline: dict | None) -> list[str]:
    """Return the failed selection rules. An empty list means the entry is eligible."""
    failed = []
    dev = entry["dev"]

    if baseline:
        for kind in COVERAGE_TYPES:
            if (
                kind in dev
                and kind in baseline["dev"]
                and dev[kind] < baseline["dev"][kind] - COVERAGE_MARGIN
            ):
                failed.append(
                    f"{kind} coverage {dev[kind]:.0%} < baseline {baseline['dev'][kind]:.0%} - 2 pts"
                )
    if dev["extra_per_query"] is not None and dev["extra_per_query"] > MAX_EXTRA:
        failed.append(
            f"{dev['extra_per_query']:.2f} extra records per query > {MAX_EXTRA}"
        )
    if entry.get("lookup_ms") is not None and entry["lookup_ms"] > MAX_LATENCY_MS:
        failed.append(f"lookup {entry['lookup_ms']:.0f} ms > {MAX_LATENCY_MS:.0f} ms")

    return failed


def primary_fixture(ledger: dict) -> str | None:
    """The main fixture is the one with the shipped baseline from the earliest run."""
    rows = sorted(
        (
            e
            for e in ledger["entries"]
            if e["board"] == "retrieval" and e["arm"] == BASELINE
        ),
        key=lambda e: e["first_seen"],
    )
    return rows[0]["fixture_sha256"] if rows else None


def ranked(ledger: dict, board: str) -> list[dict]:
    """Rank one board on its main fixture. Attach guardrails and the confirmation result."""
    main = primary_fixture(ledger)
    entries = [
        e
        for e in ledger["entries"]
        if e["board"] == board and (board == "live" or e["fixture_sha256"] == main)
    ]

    if board == "index":
        # Exact indexes first, then agreement with exact search and speed on the largest store.
        def index_order(e: dict) -> tuple:
            row = e["index"][max(e["index"], key=int)]
            return (-(row["agreement"] or 0), row["median_query_ms"] or float("inf"))

        return sorted(
            (e for e in ledger["entries"] if e["board"] == "index"), key=index_order
        )
    if board == "policy":
        return sorted(
            (e for e in ledger["entries"] if e["board"] == "policy"),
            key=lambda e: (
                e["fixture_sha256"],
                -(e["policy"]["pass_rate"] or 0),
                e["policy"]["uncached_per_success"] or float("inf"),
            ),
        )
    if board == "sdebench":
        # Fewer corrections first. Summaries of other task sets rank on their own.
        return sorted(
            (e for e in ledger["entries"] if e["board"] == "sdebench"),
            key=lambda e: (
                e["fixture_sha256"],
                e["sdebench"]["corrections_per_task"],
                e["sdebench"]["uncached_input_per_task"],
            ),
        )
    if board == "live":
        # Different suites have different tasks, so rank each suite on its own.
        return sorted(
            entries,
            key=lambda e: (
                live_suite(e),
                -e["live"]["passed"] / e["live"]["trials"],
                e["live"]["uncached_input_per_success"] or float("inf"),
                e["live"].get("seconds_per_success") or float("inf"),
            ),
        )

    others = [
        e
        for e in ledger["entries"]
        if e["board"] == board and e["fixture_sha256"] != main
    ]
    baseline = (
        next((e for e in entries if e["arm"] == BASELINE), None)
        if board == "retrieval"
        else None
    )

    rows = []
    for entry in entries:
        row = dict(entry)
        row["failed"] = (
            []
            if entry["arm"] == CEILING
            else guardrails(entry, baseline)
            if board == "retrieval"
            else []
        )
        row["ceiling"] = entry["arm"] == CEILING

        # A tuned arm re-tunes its thresholds on the dev split of the other fixture, so its
        # configuration text names other values there. Prefer the same text, else the latest
        # run of the same arm.
        same_arm = sorted(
            (o for o in others if o["arm"] == entry["arm"]),
            key=lambda o: o["last_seen"],
        )
        same_text = [
            o for o in same_arm if o["configuration"] == entry["configuration"]
        ]
        confirm = same_text or same_arm
        metric = "exact" if board == "retrieval" else "both"
        row["confirmation"] = confirm[-1]["test"][metric] if confirm else None
        rows.append(row)

    metric = "exact" if board == "retrieval" else "both"

    def order(row: dict) -> tuple:
        extra = row["dev"].get("extra_per_query") or 0.0
        return (
            row["ceiling"],
            bool(row["failed"]),
            -(row["dev"][metric] or 0.0),
            extra,
            row["arm"],
        )

    return sorted(rows, key=order)


def paired(
    before: str, after: str, samples: int = BOOTSTRAP_SAMPLES, seed: int = 0
) -> dict | None:
    """Compare two outcome strings for the same queries: after minus before.

    The interval is a paired percentile bootstrap over queries. Each query contributes
    -1, 0, or +1, so one resample needs only the counts of lost and gained queries. The
    function draws those counts directly, which equals resampling the queries.
    """
    if not before or len(before) != len(after):
        return None

    n = len(before)
    gained = sum(a == "0" and b == "1" for a, b in zip(before, after))
    lost = sum(a == "1" and b == "0" for a, b in zip(before, after))
    rng = random.Random(seed)
    p_lost = lost / n
    p_gained = gained / (n - lost) if n > lost else 0.0

    values = []
    for _ in range(samples):
        down = rng.binomialvariate(n, p_lost)
        up = rng.binomialvariate(n - down, p_gained)
        values.append((up - down) / n)
    values.sort()

    return {
        "before": before.count("1") / n,
        "after": after.count("1") / n,
        "difference": (gained - lost) / n,
        "ci95": [
            values[int(0.025 * (samples - 1))],
            values[int(0.975 * (samples - 1))],
        ],
        "queries": n,
        "gained": gained,
        "lost": lost,
    }


def verdict(result: dict | None) -> str:
    """Name the effect from the interval: better, worse, or no clear difference."""
    if not result:
        return "not recorded"
    low, high = result["ci95"]
    if low > 0:
        return "better"
    if high < 0:
        return "worse"
    return "no clear difference"


def compare(
    without: dict, with_: dict, split: str = "test", metric: str | None = None
) -> dict | None:
    """Paired difference of two ledger entries on one split: with minus without."""
    metric = metric or OUTCOME.get(without["board"])
    if (
        metric is None
        or without["fixture_sha256"] != with_["fixture_sha256"]
        or "outcomes" not in without
        or "outcomes" not in with_
    ):
        return None
    try:
        return paired(
            without["outcomes"][metric][split], with_["outcomes"][metric][split]
        )
    except KeyError:
        return None


def find(ledger: dict, board: str, arm: str, fixture: str | None = None) -> dict | None:
    """Return the entry for one arm on the main fixture, or on the given fixture."""
    fixture = fixture or primary_fixture(ledger)
    return next(
        (
            e
            for e in ledger["entries"]
            if e["board"] == board
            and e["arm"] == arm
            and (board not in OUTCOME or e["fixture_sha256"] == fixture)
        ),
        None,
    )


def live_outcomes(ledger: dict) -> dict[str, dict]:
    """Combine every live run of a preset. Offline rows join these by exact name only."""
    out: dict[str, dict] = {}

    for entry in ledger["entries"]:
        if entry["board"] != "live":
            continue
        live = entry["live"]
        row = out.setdefault(
            entry["arm"],
            {"trials": 0, "passed": 0, "uncached": 0, "seconds": 0.0, "timed": True},
        )
        row["trials"] += live["trials"]
        row["passed"] += live["passed"]
        row["uncached"] += live["uncached_input_tokens"]
        if live.get("seconds_per_success") is None:
            row["timed"] = False
        else:
            row["seconds"] += live["seconds_per_success"] * live["passed"]

    for row in out.values():
        passed = row["passed"]
        row["uncached_per_correct"] = row["uncached"] / passed if passed else None
        row["seconds_per_correct"] = (
            row["seconds"] / passed if passed and row["timed"] else None
        )

    return out


def new_ledger() -> dict[str, Any]:
    return {"version": 1, "description": LEDGER_DESCRIPTION, "entries": []}


def sort_entries(ledger: dict) -> None:
    """Order the entries by board, fixture, arm, and first run, as the ledger file keeps them."""
    ledger["entries"].sort(
        key=lambda e: (e["board"], e["fixture_sha256"], e["arm"], e["first_seen"])
    )
