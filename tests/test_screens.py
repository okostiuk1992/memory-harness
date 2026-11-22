import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import experiment_report  # noqa: E402
import final_report  # noqa: E402
import followup  # noqa: E402
import leaderboard  # noqa: E402
import live_deliveries  # noqa: E402
import live_summary  # noqa: E402
import memory_world  # noqa: E402
import screen_models  # noqa: E402
import screen_qualifier  # noqa: E402
import screen_retrieval  # noqa: E402

from project_memory import codex  # noqa: E402
from project_memory.catalog import catalog  # noqa: E402
from project_memory.store import informative_words  # noqa: E402

HAS_NUMPY = importlib.util.find_spec("numpy") is not None


class MemoryWorldTests(unittest.TestCase):
    def setUp(self):
        self.world = memory_world.build()

    def test_fixture_is_deterministic_and_labeled(self):
        self.assertEqual(
            memory_world.build()["fixture_sha256"], self.world["fixture_sha256"]
        )
        records = {r["id"]: r for r in self.world["records"]}
        types = {q["type"] for q in self.world["queries"]}
        self.assertTrue(
            {
                "id",
                "named",
                "alias",
                "paraphrase",
                "file",
                "multi",
                "none",
                "none_related",
            }
            <= types
        )
        for q in self.world["queries"]:
            self.assertTrue(
                all(records[i]["project"] == q["project"] for i in q["expected"])
            )
            self.assertIn(q["split"], ("dev", "test"))

    def test_paraphrases_share_no_informative_word_with_their_records(self):
        records = {r["id"]: r for r in self.world["records"]}
        for q in self.world["queries"]:
            if q["type"] == "paraphrase":
                (target,) = q["expected"]
                text = screen_retrieval.record_text(records[target])
                verb = q["text"].split()[0].lower()
                shared = memory_world.informative(q["text"]) & memory_world.informative(
                    text
                )
                self.assertEqual(shared - {verb}, set(), q["text"])

    def test_queries_for_one_record_stay_in_one_split(self):
        splits = {}
        for q in self.world["queries"]:
            if q["type"] not in ("multi", "none", "none_related"):
                splits.setdefault(q["expected"][0], set()).add(q["split"])
        self.assertTrue(all(len(s) == 1 for s in splits.values()))

    def test_catalogs_load_with_the_harness_validator(self):
        for name, data in self.world["catalogs"].items():
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / ".memory").mkdir()
                (root / ".memory/domains.json").write_text(json.dumps(data))
                self.assertEqual(len(catalog(root)), len(data["domains"]), name)


class ScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = memory_world.build()
        cls.retrieval = screen_retrieval.run([], None)
        cls.qualifier = screen_qualifier.run([], None)

    def test_exports_hold_dev_labels_only(self):
        rows = screen_retrieval.export(self.world)["queries"]
        self.assertTrue(all(("expected" in q) == (q["split"] == "dev") for q in rows))
        prompts = screen_qualifier.export(self.world)["prompts"]
        self.assertTrue(
            all(("expected_kind" in p) == (p["split"] == "dev") for p in prompts)
        )

    def test_scoring_rejects_invalid_deliveries(self):
        delivered = {q["id"]: [] for q in self.world["queries"]}
        other = next(
            r
            for r in self.world["records"]
            if r["project"] != self.world["queries"][0]["project"]
        )
        for bad in ([other["id"]], [1, 1], [10**6], [1, 2, 3, 4]):
            with self.assertRaises(ValueError):
                screen_retrieval.score(
                    self.world, {**delivered, self.world["queries"][0]["id"]: bad}
                )
        with self.assertRaises(ValueError):
            screen_retrieval.score(self.world, {})

    def test_builtin_arms_and_qualifier_ceiling(self):
        scores = self.retrieval["scores"]
        for arm in (
            "fts5-bm25-top1",
            "harness-domain",
            "harness-domain-oracle-scopes",
            "tfidf-cutoff",
        ):
            self.assertIn(arm, scores)
        self.assertGreaterEqual(
            scores["harness-domain-oracle-scopes"]["test_exact"],
            scores["harness-domain"]["test_exact"],
        )
        # Lexical arms cannot match a paraphrase that shares no informative word.
        self.assertEqual(scores["fts5-bm25-top1"]["test_paraphrase_complete"], 0.0)

    def test_without_tool_arms_and_outcome_strings_match_the_scores(self):
        scores, detail = self.retrieval["scores"], self.retrieval["detail"]
        off = detail[leaderboard.MEMORY_OFF]["test"]
        self.assertEqual(off["all"]["records_per_query"], 0)
        # With memory off, only the queries that need no memory are exact.
        empty = sum(off[t]["queries"] for t in ("none", "none_related") if t in off)
        self.assertAlmostEqual(
            off["all"]["exact"], round(empty / off["all"]["queries"], 4)
        )
        self.assertLess(
            scores["harness-domain+none"]["test_exact"],
            scores["harness-domain"]["test_exact"],
        )
        for arm, outcome in self.retrieval["outcomes"].items():
            for split in ("dev", "test"):
                bits = outcome["exact"][split]
                self.assertEqual(len(bits), detail[arm][split]["all"]["queries"])
                self.assertAlmostEqual(
                    bits.count("1") / len(bits),
                    detail[arm][split]["all"]["exact"],
                    places=4,
                )
        for arm, outcome in self.qualifier["outcomes"].items():
            bits = outcome["both"]["test"]
            self.assertAlmostEqual(
                bits.count("1") / len(bits),
                self.qualifier["scores"][arm]["test_both"],
                places=4,
            )
        tracked = screen_retrieval.compact(self.retrieval)
        self.assertNotIn("cases", tracked)
        self.assertEqual(tracked["outcomes"], self.retrieval["outcomes"])

    def test_qualifier_labels_feed_retrieval(self):
        labels = self.qualifier["labels"]["keywords-filenames"]
        self.assertEqual(labels.keys(), {p["id"] for p in self.world["prompts"]})
        self.assertGreater(
            self.qualifier["scores"]["keywords-filenames"]["test_file_scope_accuracy"],
            self.qualifier["scores"]["keywords"]["test_file_scope_accuracy"],
        )
        catalog_data = self.world["catalogs"]["commerce"]
        self.assertEqual(
            screen_qualifier.filename_labels("Check `x()` in `rma.py`.", catalog_data)[
                "scopes"
            ],
            ["returns"],
        )
        self.assertEqual(
            screen_qualifier.filename_labels("Check `x()` in `misc.py`.", catalog_data)[
                "scopes"
            ],
            ["unknown"],
        )

    def test_invalid_qualifier_labels_are_rejected(self):
        prompts = self.world["prompts"]
        good = {p["id"]: {"kind": "fix", "scopes": ["unknown"]} for p in prompts}
        screen_qualifier.validate("ok", good, self.world, prompts)
        first = prompts[0]["id"]
        for value in (
            {"kind": "chore", "scopes": ["unknown"]},
            {"kind": None, "scopes": []},
            {"kind": None, "scopes": ["unknown", "billing"]},
            {"kind": None, "scopes": ["nowhere"]},
        ):
            with self.assertRaises(ValueError):
                screen_qualifier.validate(
                    "bad", {**good, first: value}, self.world, prompts
                )

    def test_reports_publish_as_experiments(self):
        with tempfile.TemporaryDirectory() as folder:
            for report in (self.retrieval, self.qualifier):
                source = Path(folder) / (report["suite"] + ".json")
                source.write_text(json.dumps(report))
                page = experiment_report.publish(source, Path(folder) / "site")
                self.assertTrue(page.exists())


class ModelRunnerTests(unittest.TestCase):
    def test_hash_embedder_runs_every_arm_and_scores_predictions(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "models"
            run = subprocess.run(
                [
                    sys.executable,
                    str(Path(screen_models.__file__)),
                    str(out),
                    "--embedders",
                    "hash",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            retrieval = json.loads((out / "retrieval-screen.json").read_text())[
                "scores"
            ]
            for arm in (
                "hash-top1",
                "hash-cutoff",
                "hybrid-rrf-hash",
                "harness-filenames+hash-checked",
                "harness-filenames+hash-fill",
                "harness-filenames+hash-supplement",
                "harness-filenames+hash-scoped",
                "harness-filenames+hash-guarded",
                "harness-domain+centroid-hash",
            ):
                self.assertIn(arm, retrieval)
            self.assertIn(
                "centroid-hash",
                json.loads((out / "qualifier-screen.json").read_text())["scores"],
            )
            self.assertEqual((out / "indexes-hash.json").exists(), HAS_NUMPY)

            # A prediction from the default seed must not score against another seed.
            mixed = subprocess.run(
                [
                    sys.executable,
                    str(Path(screen_retrieval.__file__)),
                    str(Path(folder) / "mixed.json"),
                    "--seed",
                    "2027",
                    "--predictions",
                    f"hash-top1={out / 'retrieval-hash-top1.json'}",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(mixed.returncode, 2)
            self.assertIn("The fixture differs for hash-top1.", mixed.stderr)

            # A label file for the scoped arms must come from the same fixture.
            labels = subprocess.run(
                [
                    sys.executable,
                    str(Path(screen_models.__file__)),
                    str(Path(folder) / "other"),
                    "--embedders",
                    "hash",
                    "--seed",
                    "2027",
                    "--labels",
                    f"centroid={out / 'labels-centroid-hash.json'}",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(labels.returncode, 2)
            self.assertIn("The fixture differs for centroid.", labels.stderr)

    def test_seed_option_builds_a_fresh_fixture(self):
        fresh = memory_world.build(2027)["fixture_sha256"]
        self.assertNotEqual(fresh, memory_world.build()["fixture_sha256"])
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "models"
            run = subprocess.run(
                [
                    sys.executable,
                    str(Path(screen_models.__file__)),
                    str(out),
                    "--embedders",
                    "hash",
                    "--seed",
                    "2027",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            for name in ("retrieval-screen.json", "qualifier-screen.json"):
                report = json.loads((out / name).read_text())
                self.assertEqual(report["protocol"]["fixture_sha256"], fresh)


class FinalReportTests(unittest.TestCase):
    def render(self, runs):
        import argparse
        import html.parser

        root = Path(final_report.__file__).resolve().parents[1]
        args = argparse.Namespace(
            results=root / "results", models=runs / "models", runs=runs
        )
        page = final_report.render(args)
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
        root = Path(final_report.__file__).resolve().parents[1] / "results"
        ledger = json.loads((root / "leaderboard.json").read_text())
        policy = json.loads((root / "policy-simulation.json").read_text())
        steps = {s["step"]: s for s in final_report.tool_steps(ledger, policy)}
        memory = steps["Memory"]
        self.assertEqual(
            (memory["without"], memory["with"]), ("Memory off", "Shipped domain mode")
        )
        self.assertEqual(leaderboard.verdict(memory["result"]), "better")
        # The tracked ledger gains vector arms once the model screen runs.
        embedder = steps["Embedder instead of lexical search"]
        has_vectors = any(
            final_report.retrieval_family(e["arm"]) == "Vector"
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
        root = Path(final_report.__file__).resolve().parents[1] / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        page = final_report.retrieval_finalists(report)
        for family in ("Shipped baseline", "Lexical", "Ceiling"):
            self.assertIn(family, page)
        lexical = [
            a for a in report["scores"] if final_report.retrieval_family(a) == "Lexical"
        ]
        pick = max(
            sorted(lexical),
            key=lambda a: (
                report["detail"][a]["dev"]["all"]["exact"],
                -report["detail"][a]["dev"]["all"]["extra_per_query"],
            ),
        )
        self.assertIn(final_report.label(pick), page)
        self.assertIn(final_report.pct(report["scores"][pick]["test_exact"]), page)
        qualifiers = json.loads((root / "screen-qualifier.json").read_text())
        table = final_report.qualifier_finalists(qualifiers, report)
        self.assertIn("Retrieval exact with these labels", table)
        # The arm without a qualifier is the first column; the others show changes against it.
        first = table.index("<th>", table.index("<th>Measure</th>") + 1)
        self.assertTrue(table.startswith("<th>No qualifier<br>", first))
        self.assertIn("pts)</span>", table)

    def test_decisions_file_supplies_picks_and_the_ledger_supplies_values(self):
        root = Path(final_report.__file__).resolve().parents[1] / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        ledger = {"entries": []}
        for fixture in ("main", "fresh"):
            report["protocol"]["fixture_sha256"] = fixture
            leaderboard.merge(ledger, leaderboard.retrieval_entries(report), "abc")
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
        page = final_report.decisions(ledger, indexes, policy, chosen)
        detail = report["detail"][arm]
        self.assertIn(final_report.pct(detail["dev"]["all"]["exact"]), page)
        # The second fixture fills the seed-2027 column with its test value.
        self.assertGreaterEqual(
            page.count(final_report.pct(detail["test"]["all"]["exact"])), 2
        )
        self.assertIn('class="badge pending">No cutoff', page)
        self.assertIn("Proposed", page)
        self.assertNotIn("Shares a transaction with the store", page)

    def test_impact_compares_each_configuration_with_memory_off(self):
        root = Path(final_report.__file__).resolve().parents[1] / "results"
        configs = dict(final_report.impact_numbers(root))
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
            page = final_report.external_section(
                [write("complete", full), write("aborted", partial)]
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
        values = dict(final_report.usage_rows(rows, 1))
        self.assertEqual(values["Uncached input per correct result"], "110")
        self.assertEqual(values["Total input per correct result"], "150")
        self.assertEqual(values["Output tokens per correct result"], "16")
        timed = dict(final_report.time_rows([30.0, 20.0], [1.5, 0.5], 2))
        self.assertEqual(timed["Codex seconds per correct result"], "25.0")
        self.assertEqual(timed["End-to-end seconds per correct result"], "26.0")
        missing = dict(final_report.time_rows([30.0, None], [0, 0], 2))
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
            final_report.live_cells(outcomes, "harness-domain"), ("20,000", "35.0")
        )
        self.assertIn(
            "not run live", final_report.live_cells(outcomes, "harness-fixed")[0]
        )
        self.assertEqual(final_report.chars_per_exact(64.8, 0.697), "93")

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
        self.assertEqual(final_report.total(rows, "initial_context_chars"), "1,284")
        self.assertIn(
            "not recorded", final_report.total(rows + [{}], "initial_context_chars")
        )

    def test_model_screen_results_replace_the_built_in_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            models = Path(folder) / "models"
            models.mkdir()
            root = Path(final_report.__file__).resolve().parents[1] / "results"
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
            summary = live_summary.summarize(runs)
        (c,) = summary["comparisons"]
        self.assertEqual((c["rounds"], c["trials_per_arm"], c["tasks"]), (4, 16, 4))
        self.assertEqual(c["lookups_per_task"], {"baseline": 2.0, "candidate": 1.0})
        self.assertLess(c["difference"]["uncached_input_per_success"]["ci95"][1], 0)
        self.assertEqual(final_report.live_gate(c)[0], "ok")
        page = final_report.live_summary_section(summary)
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
            final_report.phase7_gate(pair),
            (
                "pending",
                "Fails: fewer verified fixes than the notes alone, "
                "and the cost interval is above zero",
            ),
        )
        pair["pass_rate"]["difference"] = 0.0
        pair["uncached_input_per_verified"]["ci95"] = [-0.2, 0.08]
        self.assertEqual(final_report.phase7_gate(pair)[0], "ok")
        pair["uncached_input_per_verified"]["ci95"] = [-0.2, 0.15]
        self.assertEqual(final_report.phase7_gate(pair)[0], "part")
        pair["uncached_input_per_verified"] = None
        self.assertEqual(final_report.phase7_gate(pair)[0], "part")
        self.assertIn("make phase7-summary", final_report.phase7_section(None))
        self.assertIn("make phase9-summary", final_report.phase9_section(None))
        self.assertIn("make phase10-summary", final_report.phase10_section(None))
        pair["pass_rate"]["difference"] = -0.01
        self.assertEqual(
            final_report.phase7_gate(pair, "the keyword rules with UCB")[1],
            "Fails: fewer verified fixes than the keyword rules with UCB",
        )

    def test_the_gate_names_a_loss_of_accuracy(self):
        c = {
            "baseline_stats": {"passed": 8},
            "candidate_stats": {"passed": 7},
            "difference": {"uncached_input_per_success": {"ci95": [-0.3, -0.1]}},
        }
        self.assertEqual(
            final_report.live_gate(c), ("pending", "Fails: fewer tasks passed")
        )
        c["candidate_stats"]["passed"] = 8
        c["difference"]["uncached_input_per_success"]["ci95"] = [-0.3, 0.2]
        self.assertEqual(final_report.live_gate(c)[0], "part")
        # An interval entirely above zero shows harm.
        c["difference"]["uncached_input_per_success"]["ci95"] = [0.05, 0.3]
        self.assertEqual(
            final_report.live_gate(c),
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


class NeedMemoryGuardTests(unittest.TestCase):
    def test_only_informative_words_count_as_lexical_evidence(self):
        vocabulary = {"courier", "parcel", "weight", "kilogram", "the"}

        def shares(text):
            return bool(informative_words(text) & vocabulary)

        # A related task names a record topic, in the singular or the plural.
        self.assertTrue(shares("Implement parcel_tally(parcels)."))
        self.assertTrue(shares("Count the couriers."))
        # Stop words, instruction words, and file names carry no evidence.
        self.assertFalse(
            shares("Implement the function. Preserve the supplied integer unchanged.")
        )
        self.assertFalse(shares("Edit parcel.py to return the chargeable mass."))


class LiveDeliveryTests(unittest.TestCase):
    def test_the_replay_records_first_deliveries_and_starts_no_codex_task(self):
        def no_codex(*args, **kwargs):
            raise AssertionError("The replay must not start a Codex task.")

        with (
            tempfile.TemporaryDirectory() as folder,
            unittest.mock.patch.object(codex, "run", no_codex),
        ):
            root = Path(folder)
            learned = live_deliveries.deliveries(root, "print", "learned")
            modules = live_deliveries.deliveries(
                root, "print", "harness-domain+keywords-filenames"
            )
            off = live_deliveries.deliveries(root, "print", "off")
        self.assertEqual(len(learned), 4)
        self.assertEqual(
            [c["delivered"] for c in learned], [c["delivered"] for c in modules]
        )
        self.assertTrue(all(c["delivered"] == [] for c in off))
        self.assertTrue(any(c["delivered"] for c in learned))

    def test_module_names_find_the_rule_that_the_transfer_suite_hides(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            learned = live_deliveries.deliveries(root, "transfer", "learned")
            modules = live_deliveries.deliveries(
                root, "transfer", "harness-domain+keywords-filenames"
            )
        by_case = {c["case"]: c for c in modules}
        self.assertEqual(by_case["module"]["delivered"], [1])
        self.assertEqual(by_case["module"]["scope_source"], "module_name")
        self.assertNotEqual(learned[0]["delivered"], [1])
        # The paraphrase and abstention cases share no informative word with a rule.
        for case in learned[1:]:
            self.assertEqual(case["delivered"], [], case["case"])

    def test_transfer_oracles_need_the_rule(self):
        reference = {
            "serial": "lambda i: 500 + 7 * i",
            "billable": "lambda grams: -(-grams // 500) * 500",
            "payback": "lambda amount: max(amount - 35, 0)",
            "parcel_tally": "lambda parcels: parcels",
        }
        for _, _, _, name, expression, _ in followup.TRANSFER_CASES:
            f = eval(reference[name])
            for n in (*range(211), 791, 10005):
                self.assertEqual(f(n), eval(expression, {"n": n}), name)
            # Without the rule, the plain identity fails every case that needs memory.
            if name != "parcel_tally":
                self.assertFalse(
                    all(n == eval(expression, {"n": n}) for n in range(211))
                )


class LeaderboardTests(unittest.TestCase):
    def entries(self, fixture="f1"):
        root = Path(leaderboard.__file__).resolve().parents[1] / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        report["protocol"]["fixture_sha256"] = fixture
        qualifiers = json.loads((root / "screen-qualifier.json").read_text())
        qualifiers["protocol"]["fixture_sha256"] = fixture
        return leaderboard.retrieval_entries(report) + leaderboard.qualifier_entries(
            qualifiers, report
        )

    def test_only_changed_results_count_as_new_runs(self):
        ledger = {"entries": []}
        first = leaderboard.merge(ledger, self.entries(), "abc")
        self.assertEqual(leaderboard.merge(ledger, self.entries(), "def"), 0)
        self.assertEqual(len(ledger["entries"]), first)
        # An unchanged report is not a new attempt.
        self.assertTrue(
            all(e["runs"] == 1 and e["commit"] == "abc" for e in ledger["entries"])
        )
        changed = self.entries()
        changed[0]["dev"]["exact"] += 0.01
        leaderboard.merge(ledger, changed, "def")
        bumped = [(e["arm"], e["commit"]) for e in ledger["entries"] if e["runs"] == 2]
        self.assertEqual(bumped, [(changed[0]["arm"], "def")])

    def test_history_keeps_one_line_per_changed_run(self):
        ledger = {"entries": []}
        leaderboard.merge(ledger, self.entries(), "abc")
        leaderboard.merge(ledger, self.entries(), "abc")
        entry = ledger["entries"][0]
        self.assertEqual(len(entry["history"]), 1)
        changed = self.entries()
        changed[0]["dev"]["exact"] += 0.01
        leaderboard.merge(ledger, changed, "def")
        history = entry["history"]
        self.assertEqual([h["commit"] for h in history], ["abc", "def"])
        self.assertAlmostEqual(history[1]["dev"] - history[0]["dev"], 0.01)
        # An entry from before the history field starts it from its last run.
        old = self.entries()[1]
        old.update(first_seen="t0", last_seen="t0", commit="old", runs=1)
        ledger = {"entries": [old]}
        leaderboard.merge(ledger, self.entries()[1:2], "new")
        self.assertEqual(old["history"][0]["commit"], "old")

    def test_paired_difference_counts_gained_and_lost_queries(self):
        same = leaderboard.paired("0011", "0110")
        self.assertEqual((same["gained"], same["lost"], same["difference"]), (1, 1, 0))
        self.assertEqual(leaderboard.verdict(same), "no clear difference")
        better = leaderboard.paired("0" * 40, "1" * 30 + "0" * 10)
        self.assertGreater(better["ci95"][0], 0)
        self.assertEqual(leaderboard.verdict(better), "better")
        self.assertEqual(
            leaderboard.verdict(leaderboard.paired("1" * 40, "0" * 40)), "worse"
        )
        self.assertIsNone(leaderboard.paired("01", "011"))

    def test_count_bootstrap_matches_resampling_queries(self):
        import random

        rng = random.Random(4)
        before = "".join(rng.choice("01") for _ in range(200))
        after = "".join(b if rng.random() < 0.7 else rng.choice("01") for b in before)
        fast = leaderboard.paired(before, after, samples=4000)
        pairs = list(zip(before, after))
        slow = sorted(
            sum(int(b) - int(a) for a, b in rng.choices(pairs, k=len(pairs)))
            / len(pairs)
            for _ in range(4000)
        )
        self.assertAlmostEqual(fast["ci95"][0], slow[int(0.025 * 3999)], delta=0.015)
        self.assertAlmostEqual(fast["ci95"][1], slow[int(0.975 * 3999)], delta=0.015)

    def test_compare_needs_the_same_fixture_and_outcomes(self):
        ledger = {"entries": []}
        leaderboard.merge(ledger, self.entries("f1") + self.entries("f2"), "abc")
        off = leaderboard.find(ledger, "retrieval", leaderboard.MEMORY_OFF, "f1")
        shipped = leaderboard.find(ledger, "retrieval", leaderboard.BASELINE, "f1")
        other = leaderboard.find(ledger, "retrieval", leaderboard.BASELINE, "f2")
        result = leaderboard.compare(off, shipped)
        self.assertEqual(leaderboard.verdict(result), "better")
        self.assertIsNone(leaderboard.compare(off, other))
        self.assertIsNone(leaderboard.compare({**off, "outcomes": {}}, shipped))

    def test_index_and_policy_screens_record_every_arm(self):
        root = Path(leaderboard.__file__).resolve().parents[1] / "results"
        indexes = json.loads((root / "screen-indexes.json").read_text())
        policy = json.loads((root / "policy-simulation.json").read_text())
        ledger = {"entries": []}
        leaderboard.merge(ledger, leaderboard.index_entries(indexes), "abc")
        leaderboard.merge(ledger, leaderboard.policy_entries(policy), "abc")
        backends = set(next(iter(indexes["sizes"].values())))
        self.assertEqual(
            {r["arm"] for r in leaderboard.ranked(ledger, "index")}, backends
        )
        rows = leaderboard.ranked(ledger, "policy")
        expected = sum(len(c["variants"]) for c in policy["configurations"].values())
        self.assertEqual(len(rows), expected)
        self.assertTrue(all(r["simulated"] and r["history"] for r in rows))

    def test_ranking_applies_guardrails_and_keeps_the_ceiling_last(self):
        ledger = {"entries": []}
        leaderboard.merge(ledger, self.entries(), "abc")
        rows = leaderboard.ranked(ledger, "retrieval")
        self.assertEqual(rows[-1]["arm"], leaderboard.CEILING)
        states = [bool(r["failed"]) for r in rows[:-1]]
        self.assertEqual(
            states, sorted(states), "Eligible entries come before failed entries."
        )
        eligible = [r for r in rows if not r["failed"] and not r["ceiling"]]
        self.assertIn(leaderboard.BASELINE, [r["arm"] for r in eligible])
        devs = [r["dev"]["exact"] for r in eligible]
        self.assertEqual(devs, sorted(devs, reverse=True))
        top3 = next(r for r in rows if r["arm"] == "fts5-bm25-top3")
        self.assertTrue(any("extra records" in f for f in top3["failed"]))

    def test_a_second_fixture_confirms_without_joining_the_ranking(self):
        ledger = {"entries": []}
        leaderboard.merge(ledger, self.entries("f1"), "abc")
        leaderboard.merge(ledger, self.entries("f2"), "abc")
        rows = leaderboard.ranked(ledger, "retrieval")
        self.assertEqual(len(rows), len({r["arm"] for r in rows}))
        self.assertTrue(all(r["confirmation"] is not None for r in rows))

        # A tuned arm names other thresholds on the second fixture. It still confirms.
        retuned_ledger = {"entries": []}
        leaderboard.merge(retuned_ledger, self.entries("f1"), "abc")
        retuned = self.entries("f3")
        for entry in retuned:
            if entry["arm"] == "tfidf-cutoff":
                entry["configuration"] += " (retuned)"
                entry["test"]["exact"] = 0.123
        leaderboard.merge(retuned_ledger, retuned, "abc")
        rows = {r["arm"]: r for r in leaderboard.ranked(retuned_ledger, "retrieval")}
        self.assertEqual(rows["tfidf-cutoff"]["confirmation"], 0.123)
        qrows = leaderboard.ranked(ledger, "qualifier")
        self.assertEqual(qrows[0]["arm"], "keywords-filenames")

    def test_live_entries_come_from_paired_comparisons(self):
        root = Path(leaderboard.__file__).resolve().parents[1] / "runs"
        paths = [
            p
            for p in sorted(root.glob("*/comparison.json"))
            if "presets" in json.loads(p.read_text())
        ]
        if not paths:
            self.skipTest("No paired comparison exists in this checkout.")
        ledger = {"entries": []}
        for path in paths:
            leaderboard.merge(
                ledger,
                leaderboard.live_entries(
                    json.loads(path.read_text()), path.parent.name
                ),
                "abc",
            )
        rows = leaderboard.ranked(ledger, "live")
        # The board ranks each suite on its own. Within a suite, pass rates fall.
        for suite in {leaderboard.live_suite(r) for r in rows}:
            rates = [
                r["live"]["passed"] / r["live"]["trials"]
                for r in rows
                if leaderboard.live_suite(r) == suite
            ]
            self.assertEqual(rates, sorted(rates, reverse=True), suite)


class FakeLaya:
    """Answer like Laya: pick the first option and match domain names in the text."""

    def __init__(self):
        self.questions = []

    def load(self, *args, **kwargs):
        return self

    def predict(self, text, questions):
        self.questions.append(questions)
        answers = {}
        for name, question in questions.items():
            if question["type"] == "noul":
                answers[name] = {
                    "noul": float(
                        question["instructions"].split("? ")[1].split()[0] in text
                    )
                }
            else:
                keys = list(question["criteria"])
                named = [
                    k for k, v in question["criteria"].items() if v.split()[0] in text
                ]
                answers[name] = {
                    "choice": (named or keys[-1:])[0] if name == "sub" else keys[0]
                }
        return {"answers": answers}


class LayaArmTests(unittest.TestCase):
    def test_neutral_labels_map_back_to_task_classes_and_domains(self):
        world = memory_world.build()
        fake = FakeLaya()
        with tempfile.TemporaryDirectory() as folder:
            with unittest.mock.patch.dict(sys.modules, {"laya": fake}):
                neutral = screen_models.laya_direct_qualifier(
                    world, Path(folder), "cpu", True
                )
                named = screen_models.laya_direct_qualifier(
                    world, Path(folder), "cpu", False
                )
        kinds = [q["kind"]["criteria"] for q in fake.questions if "kind" in q]
        self.assertEqual(list(kinds[0]), list("ABCDEF"))
        self.assertEqual(list(kinds[-1]), list(screen_models.KIND_TEXT))
        for result in (neutral, named):
            screen_qualifier.validate(
                "laya", result["prompt_labels"], world, world["prompts"]
            )
            screen_qualifier.validate(
                "laya", result["query_labels"], world, world["queries"]
            )
            self.assertEqual(
                {v["kind"] for v in result["prompt_labels"].values()}, {"fix"}
            )
        prompt = next(
            p
            for p in world["prompts"]
            if p["text"] == "Fix the batch size for Billing."
        )
        self.assertEqual(neutral["prompt_labels"][prompt["id"]]["scopes"], ["billing"])


if __name__ == "__main__":
    unittest.main()
