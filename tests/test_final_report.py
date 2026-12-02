import json
import tempfile
import unittest
from pathlib import Path

from memory_harness.reporting.application.final_report import collect_report_inputs
from memory_harness.reporting.application.live_summary import summarize_live_runs
from memory_harness.reporting.domain import leaderboard, report_boards, report_picks
from memory_harness.reporting.domain.external_runs import external_runs
from memory_harness.reporting.infrastructure.report_files import (
    read_coding_tasks,
    read_run_reports,
)
from memory_harness.reporting.interface import (
    external_sections,
    leaderboard_sections,
    live_sections,
    report_html,
    report_labels,
    screen_sections,
    tool_sections,
)
from memory_harness.reporting.interface.final_report_page import render
from memory_harness.shared.paths import REPOSITORY_ROOT

STAMP = "2026-01-01T00:00:00Z"


class FinalReportTests(unittest.TestCase):
    def render(self, runs):
        import html.parser

        inputs = collect_report_inputs(
            REPOSITORY_ROOT / "results", runs / "models", runs
        )
        page = render(inputs)
        html.parser.HTMLParser().feed(page)
        return page

    def test_report_renders_sections_and_marks_missing_stages_pending(self):
        with tempfile.TemporaryDirectory() as folder:
            page = self.render(Path(folder))
        for heading in (
            "Retrieval",
            "Qualifiers",
            "Vector indexes",
            "Retrieval policy (simulation)",
            "Impact of memory",
            "Decisions so far",
            "Leaderboard for tuning",
            "Live run details",
            "Comparison with other memory systems",
        ):
            self.assertIn(heading, page)
        # These parts repeated other sections and were removed.
        for removed in (
            "Offline screens at a glance",
            "Current candidates",
            "Coding evaluation (live Codex)",
            "all arms</h3>",
            "What the labels do for retrieval",
            "all qualifiers</h3>",
        ):
            self.assertNotIn(removed, page)
        # Two stages have no input: the status table and a pending card each mark them.
        # The tracked Stage A summary fills the comparison with other memory systems.
        self.assertEqual(
            page.count('<div class="card"><span class="badge pending">'), 2
        )
        self.assertIn("Stage A runs the frozen configuration", page)
        self.assertNotIn("nan", page.replace("nano", ""))
        self.assertIn("data-tip=", page)
        self.assertIn("<details><summary>Table view", page)

    def test_tool_section_compares_with_and_without_each_tool(self):
        root = REPOSITORY_ROOT / "results"
        ledger = json.loads((root / "leaderboard.json").read_text())
        policy = json.loads((root / "policy-simulation.json").read_text())
        steps = {
            s["step"]: s
            for s in tool_sections.tool_step_rows(
                report_boards.tool_steps(ledger, policy)
            )
        }
        memory = steps["Memory"]
        self.assertEqual(
            (memory["without"], memory["with"]), ("Memory off", "Shipped domain mode")
        )
        self.assertEqual(leaderboard.verdict(memory["result"]), "better")
        # The tracked ledger gains vector arms once the model screen runs.
        embedder = steps["Embedder instead of lexical search"]
        has_vectors = any(
            report_picks.retrieval_family(e["arm"]) == "Vector"
            for e in ledger["entries"]
            if e["board"] == "retrieval"
        )
        if has_vectors:
            low, high = embedder["result"]["ci95"]
            self.assertLessEqual(low, high)
            self.assertGreater(embedder["result"]["queries"], 0)
        else:
            self.assertIn("pending", embedder)
        self.assertGreater(steps["Memory policy"]["result"]["difference"], 0)
        with tempfile.TemporaryDirectory() as folder:
            page = self.render(Path(folder))
        self.assertIn('id="tools"', page)
        self.assertIn('class="matrix"', page)
        self.assertIn("Row minus column", page)

    def test_offline_finalists_are_picked_on_dev_and_shown_with_test_values(self):
        root = REPOSITORY_ROOT / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        page = screen_sections.retrieval_finalists(report)
        for family in ("Shipped baseline", "Lexical", "Ceiling"):
            self.assertIn(family, page)
        lexical = [
            a for a in report["scores"] if report_picks.retrieval_family(a) == "Lexical"
        ]
        pick = max(
            sorted(lexical),
            key=lambda a: (
                report["detail"][a]["dev"]["all"]["exact"],
                -report["detail"][a]["dev"]["all"]["extra_per_query"],
            ),
        )
        self.assertIn(report_labels.label(pick), page)
        self.assertIn(report_html.pct(report["scores"][pick]["test_exact"]), page)
        qualifiers = json.loads((root / "screen-qualifier.json").read_text())
        table = screen_sections.qualifier_finalists(qualifiers, report)
        self.assertIn("Retrieval exact with these labels", table)
        # The arm without a qualifier is the first column; the others show changes against it.
        first = table.index("<th>", table.index("<th>Measure</th>") + 1)
        self.assertTrue(table.startswith("<th>No qualifier<br>", first))
        self.assertIn("pts)</span>", table)

    def test_decisions_file_supplies_picks_and_the_ledger_supplies_values(self):
        root = REPOSITORY_ROOT / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        ledger = {"entries": []}
        for fixture in ("main", "fresh"):
            report["protocol"]["fixture_sha256"] = fixture
            leaderboard.merge(
                ledger, leaderboard.retrieval_entries(report), "abc", STAMP
            )
        arm = "harness-domain+keywords-filenames"
        chosen = {
            "status": "proposed",
            "decisions": [
                {
                    "component": "Qualifier",
                    "pick": "keywords-filenames",
                    "arm": arm,
                    "result": "Best downstream exact.",
                    "outcome": "advance",
                },
                {
                    "component": "Abstention",
                    "pick": "No cutoff",
                    "arm": None,
                    "result": "No arm abstains.",
                    "outcome": "unmet",
                },
            ],
        }
        indexes = json.loads((root / "screen-indexes.json").read_text())
        policy = json.loads((root / "policy-simulation.json").read_text())
        page = leaderboard_sections.decisions(
            report_boards.report_boards(ledger, policy),
            report_boards.decision_picks(indexes, policy),
            chosen,
        )
        detail = report["detail"][arm]
        self.assertIn(report_html.pct(detail["dev"]["all"]["exact"]), page)
        # The second fixture fills the seed-2027 column with its test value.
        self.assertGreaterEqual(
            page.count(report_html.pct(detail["test"]["all"]["exact"])), 2
        )
        self.assertIn('class="badge pending">No cutoff', page)
        self.assertIn("Proposed", page)
        self.assertNotIn("Shares a transaction with the store", page)

    def test_impact_compares_each_configuration_with_memory_off(self):
        root = REPOSITORY_ROOT / "results"
        configs = dict(report_picks.impact_numbers(read_coding_tasks(root)))
        off, fixed = configs["Memory off"], configs["Fixed retrieval"]
        self.assertEqual((off["passed"], fixed["passed"]), (8, 14))
        self.assertAlmostEqual(off["uncached_pass"], 390080 / 8)
        self.assertAlmostEqual(fixed["uncached_pass"], 390385 / 14)
        # The classifier runs before Codex, so end-to-end time includes it.
        laya = configs["MemCon + Laya"]
        self.assertGreater(laya["e2e_pass"], laya["seconds_task"] * 14 / laya["passed"])
        with tempfile.TemporaryDirectory() as folder:
            page = self.render(Path(folder))
        impact = page[page.index('id="impact"') : page.index('id="status"')]
        for text in (
            "+43 pts",
            "-46%",
            "-23%",
            "End-to-end seconds per correct result",
            "8/14",
        ):
            self.assertIn(text, impact)

    def test_external_runs_with_unequal_cases_are_named_but_not_tabled(self):
        with tempfile.TemporaryDirectory() as folder:

            def write(name, rows):
                run = Path(folder) / name
                run.mkdir()
                summary = {
                    a: {"completed_solvers": 1, "verified": 1}
                    for a in ("mine", "theirs")
                }
                (run / "comparison.json").write_text(
                    json.dumps({"summary": summary, "results": rows})
                )
                return run / "comparison.json"

            usage = {"input_tokens": 10, "cached_input_tokens": 4}
            full = [
                {"case": "c1", "arm": a, "usage": usage, "memory": {}}
                for a in ("mine", "theirs")
            ]
            partial = [{"case": "c1", "arm": "mine", "usage": usage, "memory": {}}]
            reports = read_run_reports(
                [write("complete", full), write("aborted", partial)]
            )
            page = external_sections.external_section(
                external_runs([(r.folder, r.data) for r in reports])
            )
        self.assertIn("<h3>complete</h3>", page)
        self.assertNotIn("<h3>aborted</h3>", page)
        self.assertIn(
            "Skipped incomplete runs, where the arms did not run the same cases: aborted.",
            page,
        )

    def test_rows_per_correct_result_count_failed_attempts_and_missing_time(self):
        rows = [
            {
                "usage": {
                    "input_tokens": 100,
                    "cached_input_tokens": 40,
                    "output_tokens": 10,
                }
            },
            {
                "usage": {
                    "input_tokens": 50,
                    "cached_input_tokens": 0,
                    "output_tokens": 6,
                }
            },
        ]
        values = dict(live_sections.usage_rows(rows, 1))
        self.assertEqual(values["Uncached input per correct result"], "110")
        self.assertEqual(values["Total input per correct result"], "150")
        self.assertEqual(values["Output tokens per correct result"], "16")
        timed = dict(live_sections.time_rows([30.0, 20.0], [1.5, 0.5], 2))
        self.assertEqual(timed["Codex seconds per correct result"], "25.0")
        self.assertEqual(timed["End-to-end seconds per correct result"], "26.0")
        missing = dict(live_sections.time_rows([30.0, None], [0, 0], 2))
        self.assertIn("not recorded", missing["Codex seconds per correct result"])

    def test_offline_rows_join_live_outcomes_by_exact_name(self):
        def live(arm, passed, uncached, seconds):
            return {
                "board": "live",
                "arm": arm,
                "live": {
                    "trials": 4,
                    "passed": passed,
                    "uncached_input_tokens": uncached,
                    "seconds_per_success": seconds,
                },
            }

        ledger = {
            "entries": [
                live("harness-domain", 4, 80000, 30.0),
                live("harness-domain", 2, 40000, 45.0),
                live("learned", 4, 70000, None),
            ]
        }
        outcomes = leaderboard.live_outcomes(ledger)
        self.assertEqual(outcomes["harness-domain"]["uncached_per_correct"], 20000)
        self.assertEqual(outcomes["harness-domain"]["seconds_per_correct"], 35.0)
        self.assertIsNone(outcomes["learned"]["seconds_per_correct"])
        self.assertEqual(
            screen_sections.live_cells(outcomes, "harness-domain"), ("20,000", "35.0")
        )
        self.assertIn(
            "not run live", screen_sections.live_cells(outcomes, "harness-fixed")[0]
        )
        self.assertEqual(screen_sections.chars_per_exact(64.8, 0.697), "93")

    def test_new_ledger_fields_do_not_count_as_new_runs(self):
        old = {"board": "live", "live": {"passed": 4}, "runs": 1}
        self.assertFalse(
            leaderboard.changed(
                old, {"board": "live", "live": {"passed": 4, "input_tokens": 9}}
            )
        )
        self.assertTrue(
            leaderboard.changed(old, {"board": "live", "live": {"passed": 3}})
        )

    def test_live_tables_use_recorded_characters_when_present(self):
        rows = [{"initial_context_chars": 700}, {"initial_context_chars": 584}]
        self.assertEqual(live_sections.total(rows, "initial_context_chars"), "1,284")
        self.assertIn(
            "not recorded", live_sections.total(rows + [{}], "initial_context_chars")
        )

    def test_model_screen_results_replace_the_built_in_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            models = Path(folder) / "models"
            models.mkdir()
            root = REPOSITORY_ROOT / "results"
            retrieval = json.loads((root / "screen-retrieval.json").read_text())
            retrieval["scores"]["bge-small-top1"] = {
                **retrieval["scores"]["harness-domain"],
                "test_paraphrase_complete": 0.5,
            }
            retrieval["detail"]["bge-small-top1"] = retrieval["detail"][
                "harness-domain"
            ]
            (models / "retrieval-screen.json").write_text(json.dumps(retrieval))
            (models / "qualifier-screen.json").write_text(
                (root / "screen-qualifier.json").read_text()
            )
            page = self.render(Path(folder))
        self.assertIn("bge-small-top1", page)


class LiveSummaryTests(unittest.TestCase):
    def write_round(self, folder: Path, costs: dict[str, tuple[bool, int]]):
        for arm, (passed, cost) in costs.items():
            (folder / arm).mkdir(parents=True)
            cases = [
                {
                    "case": key,
                    "passed": passed if key == "parcel" else True,
                    "usage": {
                        "input_tokens": cost,
                        "cached_input_tokens": 0,
                        "output_tokens": 1,
                    },
                    "event_ids": [[1]] if arm == "after" else [[], [1]],
                }
                for key in ("module", "parcel", "refund", "tally")
            ]
            (folder / arm / "report.json").write_text(
                json.dumps({"suite": "transfer", "cases": cases})
            )

    def test_runs_of_one_preset_pair_pool_and_render_with_a_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = Path(folder)
            for name in ("first", "second"):
                (runs / name).mkdir()
                presets = {
                    "before": "learned",
                    "after": "harness-domain+keywords-filenames",
                }
                (runs / name / "comparison.json").write_text(
                    json.dumps({"presets": presets})
                )
                for n in (1, 2):
                    self.write_round(
                        runs / name / f"r{n}-fixed-transfer",
                        {"before": (False, 30000), "after": (True, 20000)},
                    )
            summary = summarize_live_runs(runs)
        (c,) = summary["comparisons"]
        self.assertEqual((c["rounds"], c["trials_per_arm"], c["tasks"]), (4, 16, 4))
        self.assertEqual(c["lookups_per_task"], {"baseline": 2.0, "candidate": 1.0})
        self.assertLess(c["difference"]["uncached_input_per_success"]["ci95"][1], 0)
        self.assertEqual(live_sections.live_gate(c)[0], "ok")
        page = live_sections.live_summary_section(summary)
        self.assertIn("Module names vs Shipped domain mode (n=16)", page)
        self.assertIn("data-tip=", page)
        self.assertIn("Table view", page)
        self.assertIn("Passes: the interval excludes any increase", page)

    def test_the_phase7_gate_needs_fixes_and_a_bounded_cost(self):
        pair = {
            "pass_rate": {"difference": -0.05},
            "uncached_input_per_verified": {"ci95": [0.004, 0.46]},
        }
        self.assertEqual(
            external_sections.phase7_gate(pair),
            (
                "pending",
                "Fails: fewer verified fixes than the notes alone, "
                "and the cost interval is above zero",
            ),
        )
        pair["pass_rate"]["difference"] = 0.0
        pair["uncached_input_per_verified"]["ci95"] = [-0.2, 0.08]
        self.assertEqual(external_sections.phase7_gate(pair)[0], "ok")
        pair["uncached_input_per_verified"]["ci95"] = [-0.2, 0.15]
        self.assertEqual(external_sections.phase7_gate(pair)[0], "part")
        pair["uncached_input_per_verified"] = None
        self.assertEqual(external_sections.phase7_gate(pair)[0], "part")
        self.assertIn("make phase7-summary", external_sections.phase7_section(None))
        self.assertIn("make phase9-summary", external_sections.phase9_section(None))
        self.assertIn("make phase10-summary", external_sections.phase10_section(None))
        pair["pass_rate"]["difference"] = -0.01
        self.assertEqual(
            external_sections.phase7_gate(pair, "the keyword rules with UCB")[1],
            "Fails: fewer verified fixes than the keyword rules with UCB",
        )

    def test_the_gate_names_a_loss_of_accuracy(self):
        c = {
            "baseline_stats": {"passed": 8},
            "candidate_stats": {"passed": 7},
            "difference": {"uncached_input_per_success": {"ci95": [-0.3, -0.1]}},
        }
        self.assertEqual(
            live_sections.live_gate(c), ("pending", "Fails: fewer tasks passed")
        )
        c["candidate_stats"]["passed"] = 8
        c["difference"]["uncached_input_per_success"]["ci95"] = [-0.3, 0.2]
        self.assertEqual(live_sections.live_gate(c)[0], "part")
        # An interval entirely above zero shows harm.
        c["difference"]["uncached_input_per_success"]["ci95"] = [0.05, 0.3]
        self.assertEqual(
            live_sections.live_gate(c),
            ("pending", "Fails: the interval shows an increase"),
        )

    def test_the_live_board_ranks_each_suite_on_its_own(self):
        def entry(preset, suite, passed):
            return {
                "board": "live",
                "arm": preset,
                "configuration": f"Preset {preset} on {suite}",
                "live": {
                    "passed": passed,
                    "trials": 4,
                    "uncached_input_per_success": 1,
                },
            }

        ledger = {
            "entries": [
                entry("a", "transfer", 2),
                entry("b", "print", 4),
                entry("c", "transfer", 4),
            ]
        }
        ranked = [r["arm"] for r in leaderboard.ranked(ledger, "live")]
        self.assertEqual(ranked, ["b", "c", "a"])

    def test_the_sdebench_section_shows_the_board_and_the_b2_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = Path(folder)
            inputs = collect_report_inputs(
                REPOSITORY_ROOT / "results", runs / "models", runs
            )
        section = render(inputs).split("<h3>sde-bench:")[1]
        self.assertIn("Show every sde-bench arm", section)
        self.assertIn("results/b2-2026-12-01.md", section)
        self.assertIn("Hindsight 1.3.0", section)
        self.assertIn("MemConstruct, freeze of 2026-11-29, 8 KB ceiling", section)
        # The B2 pair has one row for each task scope.
        b2 = section.split("Show the B2 comparison")[1]
        for scope in (
            "All tasks, 61",
            "Conversation tasks, 33",
            "Git-history tasks, 28",
        ):
            self.assertIn(scope, b2)

    def test_the_sdebench_section_is_pending_without_board_rows(self):
        html = external_sections.sdebench_section([], None)
        self.assertIn("badge pending", html)


if __name__ == "__main__":
    unittest.main()
