import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import memory_world  # noqa: E402
import screen_retrieval  # noqa: E402
from mem_construct.classification.infrastructure.catalog_files import (  # noqa: E402
    catalog,
)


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

    def test_exports_hold_dev_labels_only(self):
        rows = screen_retrieval.export(self.world)["queries"]
        self.assertTrue(all(("expected" in q) == (q["split"] == "dev") for q in rows))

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


if __name__ == "__main__":
    unittest.main()
