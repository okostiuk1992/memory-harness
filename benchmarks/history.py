"""Measure warm project-store operations as verified task history grows."""

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from project_memory.store import Store


def measure(rules, tasks):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        os.environ["MEMORY_SOCKET"] = str(root / "absent.sock")
        db = Store(root, root / "state")
        db.start("seed", "Load fixture rules.", "fixed")
        with db.db:
            db.db.executemany(
                """INSERT INTO memories(task,text,evidence,revision,scopes,kind,status)
                VALUES('seed',?,'Fixture owner','fixture','["project"]','fact','active')""",
                [(f"Catalogue token K{i:05d} uses policy {i}.",) for i in range(rules)],
            )
            db.db.execute("INSERT INTO search(rowid,text) SELECT id,text FROM memories")
        timings = {"recall": [], "outcome": []}
        for i in range(tasks):
            key = (i * 137) % rules
            task = f"task-{i}"
            query = f"K{key:05d}"
            db.start(task, query, mode="laya")
            start = time.perf_counter_ns()
            result = db.recall(task, query, "initial")
            end = time.perf_counter_ns()
            assert [r["id"] for r in result["records"]] == [key + 1]
            db.outcome(task, True, "Independent fixture lookup passed.", 1100 + i)
            finish = time.perf_counter_ns()
            timings["recall"].append((end - start) / 1e6)
            timings["outcome"].append((finish - end) / 1e6)
        db.db.close()
    return {
        op: {
            "median_ms": statistics.median(values),
            "p95_ms": sorted(values)[int(0.95 * (tasks - 1))],
            "last_quarter_median_ms": statistics.median(values[-max(1, tasks // 4) :]),
        }
        for op, values in timings.items()
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--rules", type=int, default=2000)
    p.add_argument("--tasks", type=int, default=240)
    args = p.parse_args()
    if min(args.rules, args.tasks) < 1:
        p.error("Supply positive rule and task counts.")
    print(
        json.dumps(
            {
                "rules": args.rules,
                "tasks": args.tasks,
                "timings": measure(args.rules, args.tasks),
            },
            indent=2,
        )
    )
