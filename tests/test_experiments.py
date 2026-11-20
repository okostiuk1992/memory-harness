import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import experiment_report  # noqa: E402
import qualifier_eval  # noqa: E402
import rank_eval  # noqa: E402


class ExperimentTests(unittest.TestCase):
    def test_report_links_to_preceding_run_and_hides_incompatible_deltas(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "ranking.json"
            data = {
                "suite": "initial-ranking",
                "protocol": {"limit": 3},
                "scores": {"<scan>": {"trials": 2, "exact": 1}},
            }
            source.write_text(json.dumps(data))
            first = experiment_report.publish(source, root)
            data["scores"]["<scan>"]["exact"] = 2
            source.write_text(json.dumps(data))
            second = experiment_report.publish(source, root)
            html = second.read_text()
            previous = re.search(r'rel="prev" href="([^"]+)"', html).group(1)
            self.assertEqual((second.parent / previous).resolve(), first.resolve())
            self.assertIn("&lt;scan&gt;", html)
            self.assertIn("<td>2</td><td>1</td><td>+1</td>", html)

            data["protocol"]["limit"] = 1
            source.write_text(json.dumps(data))
            third = experiment_report.publish(source, root).read_text()
            self.assertIn("Previous experiment", third)
            self.assertIn("different conditions", third)
            self.assertNotIn("<td>+1</td>", third)

    def test_ranker_import_checks_fixture_and_rejects_superseded_records(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "queries.json"
            original = rank_eval.run(3, 1, [], fixture)
            exported = json.loads(fixture.read_text())
            self.assertNotIn("4", exported["records"])
            ranked = {
                row["task"]: row["ranked_ids"]
                for row in original["cases"]["sqlite-fts5"]
            }
            data = {
                "fixture_sha256": exported["fixture_sha256"],
                "limit": exported["limit"],
                "ranked_ids": ranked,
                "configuration": "Replayed SQLite BM25 results",
            }
            predictions = Path(folder) / "predictions.json"
            predictions.write_text(json.dumps(data))
            scores = rank_eval.run(3, 1, [f"replay={predictions}"])["scores"]
            self.assertEqual(scores["replay"]["exact"], scores["sqlite-fts5"]["exact"])
            self.assertIsNone(scores["replay"]["median_lookup_us"])
            data["fixture_sha256"] = "old"
            predictions.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "fixture"):
                rank_eval.run(3, 1, [f"replay={predictions}"])

        with self.assertRaisesRegex(ValueError, "invalid record"):
            rank_eval.metrics({"alarm": [8]}, {"alarm": [4]}, rank_eval.corpus(), 3)

    def test_qualifier_scores_class_domain_and_abstention_separately(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "cases.json"
            baseline = qualifier_eval.evaluate([], fixture)
            exported = json.loads(fixture.read_text())
            self.assertNotIn("expected", exported)
            labels = {
                row["case"]: {
                    "kind": row["expected_kind"],
                    "scopes": row["expected_scopes"],
                }
                for row in baseline["cases"]["keywords"]
            }
            labels["1"].update(kind=None, scopes=[], fallback=True)
            predictions = Path(folder) / "labels.json"
            predictions.write_text(
                json.dumps(
                    {
                        "fixture_sha256": exported["fixture_sha256"],
                        "configuration": "Fixture label replay",
                        "labels": labels,
                    }
                )
            )
            report = qualifier_eval.evaluate([f"replay={predictions}"], None)
            scores = report["scores"]["replay"]
            self.assertEqual(scores["task_class_correct"], scores["trials"] - 1)
            self.assertEqual(scores["domain_labels_correct"], scores["trials"] - 1)
            self.assertEqual(scores["task_class_abstentions"], 1)
            self.assertIsNone(scores["fallbacks"])
