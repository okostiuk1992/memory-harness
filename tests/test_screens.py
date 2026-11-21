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
import memory_world  # noqa: E402
import screen_models  # noqa: E402
import screen_qualifier  # noqa: E402
import screen_retrieval  # noqa: E402

from project_memory.catalog import catalog  # noqa: E402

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
                "harness-domain+centroid-hash",
            ):
                self.assertIn(arm, retrieval)
            self.assertIn(
                "centroid-hash",
                json.loads((out / "qualifier-screen.json").read_text())["scores"],
            )
            self.assertEqual((out / "indexes-hash.json").exists(), HAS_NUMPY)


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
            "Live Codex checks",
            "Comparison with other memory systems",
        ):
            self.assertIn(heading, page)
        # Three stages have no input: the status table and a pending card each mark them.
        self.assertEqual(
            page.count('<div class="card"><span class="badge pending">'), 3
        )
        self.assertNotIn("nan", page.replace("nano", ""))
        self.assertIn("data-tip=", page)
        self.assertIn("<details><summary>Table view", page)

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
        self.assertIn("Includes embedders", page)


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
