import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mem_construct.classification.infrastructure.catalog_files import catalog

from memory_harness.retrieval.domain import screen_scoring
from memory_harness.retrieval.domain.memory_world import RANK_TWO_VERSION
from memory_harness.retrieval.infrastructure.screen_stores import seeded_stores
from memory_harness.retrieval.infrastructure.world_words import (
    build_world,
    informative,
)


class MemoryWorldTests(unittest.TestCase):
    def setUp(self):
        self.world = build_world()

    def test_fixture_is_deterministic_and_labeled(self):
        self.assertEqual(build_world()["fixture_sha256"], self.world["fixture_sha256"])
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
                text = screen_scoring.record_text(records[target])
                verb = q["text"].split()[0].lower()
                shared = informative(q["text"]) & informative(text)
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


class RankTwoWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = build_world()
        cls.world = build_world(version=RANK_TWO_VERSION)

    def test_version_two_keeps_version_one_and_adds_cases(self):
        self.assertEqual(self.base["version"], 1)
        self.assertEqual(self.world["version"], RANK_TWO_VERSION)
        count = len(self.base["records"])
        self.assertEqual(self.world["records"][:count], self.base["records"])
        self.assertEqual(
            self.world["queries"][: len(self.base["queries"])], self.base["queries"]
        )
        added = self.world["queries"][len(self.base["queries"]) :]
        domains = sum(len(c["domains"]) for c in self.world["catalogs"].values())
        types = [q["type"] for q in added]
        self.assertEqual(types.count("rank_two"), domains)
        self.assertEqual(types.count("split"), domains)

    def test_an_unknown_version_is_refused(self):
        with self.assertRaises(ValueError):
            build_world(version=3)

    def test_the_store_ranks_the_needed_record_second(self):
        # Turn off the score margin of the first lookup to see ranks 1 to 3.
        store_module = "mem_construct.memory.application.store.FIRST_LOOKUP_MARGIN"
        added = self.world["queries"][len(self.base["queries"]) :]
        with (
            mock.patch(store_module, math.inf),
            seeded_stores(self.world) as (
                stores,
                mapping,
            ),
        ):
            for q in added:
                store = stores[q["project"]]
                store.start(q["id"], q["text"])
                result = store.recall(q["id"], q["text"], "initial")
                ids = [mapping[(q["project"], r["id"])] for r in result["records"]]
                if q["type"] == "rank_two":
                    self.assertEqual(ids.index(q["expected"][0]), 1, q["text"])
                else:
                    self.assertEqual(set(ids[:2]), set(q["expected"]), q["text"])


class ScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = build_world()

    def test_exports_hold_dev_labels_only(self):
        rows = screen_scoring.export(self.world)["queries"]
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
                screen_scoring.score(
                    self.world, {**delivered, self.world["queries"][0]["id"]: bad}
                )
        with self.assertRaises(ValueError):
            screen_scoring.score(self.world, {})


if __name__ == "__main__":
    unittest.main()
