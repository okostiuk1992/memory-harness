import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory_harness.reporting.application.sdebench_summary import (
    summarize_sdebench_runs,
)
from memory_harness.reporting.infrastructure.sdebench_runs import result_files
from memory_harness.shared.paths import REPOSITORY_ROOT

SCRIPT = REPOSITORY_ROOT / "benchmarks" / "sdebench_summary.py"
SOURCES = {
    "h1": "history",
    "h2": "history",
    "c1": "conversation",
    "c2": "conversation-amended",
}


def task_row(
    task: str, corrections: int | None, solved: bool = True, cached: int = 900
) -> dict:
    meta = {"source": SOURCES[task], "solved": solved, "wall_s": 30.0}
    if corrections is not None:
        meta.update(
            interventions=corrections,
            capped=not solved and corrections >= 5,
            tokens={
                "input": 1000 * (corrections + 1),
                "cache_read": cached,
                "output": 10,
            },
        )
    else:
        meta["final_pytest"] = "docker: no such image"
    return {"query_id": task, "meta": meta}


def write_run(folder: Path, name: str, arm: str, rows: list[dict]) -> Path:
    path = folder / name / "coding" / "boltons.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "dataset": "sdebench",
                "mode": "coding",
                "memory_provider": arm,
                "run_name": name,
                "answer_llm": "codex:gpt-6.2-sol",
                "results": rows,
            }
        )
    )
    return path


def two_attempts(folder: Path) -> list[Path]:
    """Memory needs fewer corrections than vanilla on the conversation tasks."""
    paths = []
    for attempt in (1, 2):
        paths.append(
            write_run(
                folder,
                f"t2-a{attempt}-vanilla",
                "vanilla",
                [
                    task_row("h1", 0),
                    task_row("h2", 1),
                    task_row("c1", 2),
                    task_row("c2", 5, solved=False),
                ],
            )
        )
        paths.append(
            write_run(
                folder,
                f"t2-a{attempt}-project-memory",
                "project-memory",
                [
                    task_row("h1", 0),
                    task_row("h2", 1),
                    task_row("c1", 0),
                    task_row("c2", 1),
                ],
            )
        )
    return paths


class SdebenchSummaryTest(unittest.TestCase):
    def test_pools_attempts_and_splits_the_decision_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = summarize_sdebench_runs(two_attempts(Path(tmp)))

        self.assertEqual(
            summary["attempts"], {"project-memory": [1, 2], "vanilla": [1, 2]}
        )
        self.assertFalse(summary["partial"])
        vanilla = summary["summary"]["all"]["vanilla"]
        self.assertEqual(
            (vanilla["attempts"], vanilla["solved"], vanilla["capped"]), (8, 6, 2)
        )
        self.assertEqual(vanilla["corrections_per_task"], 2.0)
        # Uncached input is input minus cache-read: (1000 + 2000 + 3000 + 6000) / 4 - 900.
        self.assertEqual(vanilla["uncached_input_per_task"], 2100.0)
        self.assertEqual(summary["summary"]["history"]["vanilla"]["tasks"], 2)
        self.assertEqual(summary["summary"]["conversation"]["vanilla"]["tasks"], 2)
        self.assertEqual(
            summary["tasks"]["c2"]["decision_source"], "conversation-amended"
        )

        (pair,) = summary["pairs"]["all"]
        self.assertEqual(
            (pair["baseline"], pair["candidate"]), ("vanilla", "project-memory")
        )
        self.assertEqual(pair["corrections_per_task"]["difference"], -1.5)
        self.assertEqual((pair["fewer_corrections"], pair["more_corrections"]), (2, 0))
        self.assertEqual((pair["candidate_better"], pair["baseline_better"]), (1, 0))
        (history,) = summary["pairs"]["history"]
        self.assertEqual(history["corrections_per_task"]["difference"], 0.0)
        self.assertFalse(history["corrections_per_task"]["ci_excludes_zero"])

    def test_reports_a_run_that_failed_before_grading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            paths = [
                write_run(
                    folder,
                    "t2-a1-vanilla",
                    "vanilla",
                    [task_row("h1", 0), task_row("c1", 2)],
                ),
                write_run(
                    folder,
                    "t2-a1-project-memory",
                    "project-memory",
                    [task_row("h1", 0), task_row("c1", None, solved=False)],
                ),
            ]
            summary = summarize_sdebench_runs(paths)

        self.assertTrue(summary["partial"])
        (error,) = summary["errors"]
        self.assertEqual((error["task"], error["arm"]), ("c1", "project-memory"))
        self.assertIn("no such image", error["error"])
        memory = summary["summary"]["all"]["project-memory"]
        self.assertEqual(
            (memory["attempts"], memory["errors"], memory["graded_tasks"]), (2, 1, 1)
        )
        (pair,) = summary["pairs"]["all"]
        self.assertEqual((pair["tasks"], pair["left_out_tasks"]), (1, ["c1"]))

    def test_a_retry_run_replaces_only_a_failed_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            first = write_run(
                folder,
                "t2-a1-project-memory",
                "project-memory",
                [task_row("h1", 0), task_row("c1", None, solved=False)],
            )
            retry = write_run(
                folder,
                "t2-a1-project-memory-retry",
                "project-memory",
                [task_row("c1", 1)],
            )
            # The retry run comes first in the list, and the summary still pools it last.
            summary = summarize_sdebench_runs([retry, first])

            self.assertFalse(summary["partial"])
            self.assertEqual(summary["errors"], [])
            (retried,) = summary["retried"]
            self.assertEqual(
                (retried["task"], retried["arm"], retried["attempt"]),
                ("c1", "project-memory", 1),
            )
            self.assertIn("no such image", retried["error"])
            self.assertIn("-retry", retried["retry_source"])
            (attempt,) = summary["tasks"]["c1"]["project-memory"]
            self.assertEqual(attempt["corrections"], 1)

            graded = write_run(folder, "t2-a1-vanilla", "vanilla", [task_row("h1", 0)])
            again = write_run(
                folder, "t2-a1-vanilla-retry", "vanilla", [task_row("h1", 2)]
            )
            with self.assertRaisesRegex(ValueError, "no run reports that attempt"):
                summarize_sdebench_runs([graded, again])
            alone = write_run(folder, "t2-a2-bm25-retry", "bm25", [task_row("h1", 0)])
            with self.assertRaisesRegex(ValueError, "no run reports that attempt"):
                summarize_sdebench_runs([alone])

    def test_refuses_runs_that_disagree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            first = write_run(folder, "t2-a1-vanilla", "vanilla", [task_row("h1", 0)])
            again = write_run(
                folder, "t2-a1-vanilla-again", "vanilla", [task_row("h1", 1)]
            )
            with self.assertRaisesRegex(
                ValueError, "Two runs report vanilla attempt 1"
            ):
                summarize_sdebench_runs([first, again])

            moved = task_row("h1", 0)
            moved["meta"]["source"] = "conversation"
            other = write_run(folder, "t2-a1-bm25", "bm25", [moved])
            with self.assertRaisesRegex(ValueError, "gives h1 the source conversation"):
                summarize_sdebench_runs([first, other])

    def test_checks_each_result_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pilot = write_run(folder, "pilot-vanilla", "vanilla", [task_row("h1", 0)])
            with self.assertRaisesRegex(ValueError, "has no attempt"):
                summarize_sdebench_runs([pilot])

            unknown = task_row("h1", 0)
            unknown["meta"]["source"] = "slack"
            path = write_run(folder, "t2-a1-bm25", "bm25", [unknown])
            with self.assertRaisesRegex(ValueError, "unknown decision source 'slack'"):
                summarize_sdebench_runs([path])

            cached = write_run(
                folder, "t2-a1-vanilla", "vanilla", [task_row("h1", 0, cached=5000)]
            )
            with self.assertRaisesRegex(ValueError, "more cached than input"):
                summarize_sdebench_runs([cached])

            with self.assertRaisesRegex(ValueError, "No sde-bench result files"):
                summarize_sdebench_runs(result_files(folder, "t3-*"))

    def test_cli_pools_the_matching_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            two_attempts(folder)
            write_run(folder, "pilot-vanilla", "vanilla", [task_row("h1", 0)])
            output = folder / "summary.json"
            done = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    str(output),
                    "--runs",
                    str(folder),
                    "--glob",
                    "t2-a*",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            summary = json.loads(output.read_text())

        self.assertIn(
            "4 common tasks, arms project-memory, vanilla, 0 errors.", done.stdout
        )
        self.assertIn("vanilla: 6 of 8 solved, 2.0 corrections per task.", done.stdout)
        self.assertEqual(len(summary["sources"]), 4)

    def test_cli_rejects_a_bad_pair(self) -> None:
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "out.json", "--pair", "vanilla"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Use BASELINE:CANDIDATE", done.stderr)


if __name__ == "__main__":
    unittest.main()
