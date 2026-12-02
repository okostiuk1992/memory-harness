import json
import unittest

from memory_harness.reporting.domain import leaderboard
from memory_harness.shared.paths import REPOSITORY_ROOT

# The merge time of every test run. The ranking tests do not depend on it.
STAMP = "2026-11-25T00:00:00Z"


class LeaderboardTests(unittest.TestCase):
    def entries(self, fixture="f1"):
        root = REPOSITORY_ROOT / "results"
        report = json.loads((root / "screen-retrieval.json").read_text())
        report["protocol"]["fixture_sha256"] = fixture
        qualifiers = json.loads((root / "screen-qualifier.json").read_text())
        qualifiers["protocol"]["fixture_sha256"] = fixture
        return leaderboard.retrieval_entries(report) + leaderboard.qualifier_entries(
            qualifiers, report
        )

    def test_only_changed_results_count_as_new_runs(self):
        ledger = {"entries": []}
        first = leaderboard.merge(ledger, self.entries(), "abc", STAMP)
        self.assertEqual(leaderboard.merge(ledger, self.entries(), "def", STAMP), 0)
        self.assertEqual(len(ledger["entries"]), first)
        # An unchanged report is not a new attempt.
        self.assertTrue(
            all(e["runs"] == 1 and e["commit"] == "abc" for e in ledger["entries"])
        )
        changed = self.entries()
        changed[0]["dev"]["exact"] += 0.01
        leaderboard.merge(ledger, changed, "def", STAMP)
        bumped = [(e["arm"], e["commit"]) for e in ledger["entries"] if e["runs"] == 2]
        self.assertEqual(bumped, [(changed[0]["arm"], "def")])

    def test_history_keeps_one_line_per_changed_run(self):
        ledger = {"entries": []}
        leaderboard.merge(ledger, self.entries(), "abc", STAMP)
        leaderboard.merge(ledger, self.entries(), "abc", STAMP)
        entry = ledger["entries"][0]
        self.assertEqual(len(entry["history"]), 1)
        changed = self.entries()
        changed[0]["dev"]["exact"] += 0.01
        leaderboard.merge(ledger, changed, "def", STAMP)
        history = entry["history"]
        self.assertEqual([h["commit"] for h in history], ["abc", "def"])
        self.assertAlmostEqual(history[1]["dev"] - history[0]["dev"], 0.01)
        # An entry from before the history field starts it from its last run.
        old = self.entries()[1]
        old.update(first_seen="t0", last_seen="t0", commit="old", runs=1)
        ledger = {"entries": [old]}
        leaderboard.merge(ledger, self.entries()[1:2], "new", STAMP)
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
        leaderboard.merge(ledger, self.entries("f1") + self.entries("f2"), "abc", STAMP)
        off = leaderboard.find(ledger, "retrieval", leaderboard.MEMORY_OFF, "f1")
        shipped = leaderboard.find(ledger, "retrieval", leaderboard.BASELINE, "f1")
        other = leaderboard.find(ledger, "retrieval", leaderboard.BASELINE, "f2")
        result = leaderboard.compare(off, shipped)
        self.assertEqual(leaderboard.verdict(result), "better")
        self.assertIsNone(leaderboard.compare(off, other))
        self.assertIsNone(leaderboard.compare({**off, "outcomes": {}}, shipped))

    def test_index_and_policy_screens_record_every_arm(self):
        root = REPOSITORY_ROOT / "results"
        indexes = json.loads((root / "screen-indexes.json").read_text())
        policy = json.loads((root / "policy-simulation.json").read_text())
        ledger = {"entries": []}
        leaderboard.merge(ledger, leaderboard.index_entries(indexes), "abc", STAMP)
        leaderboard.merge(ledger, leaderboard.policy_entries(policy), "abc", STAMP)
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
        leaderboard.merge(ledger, self.entries(), "abc", STAMP)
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
        leaderboard.merge(ledger, self.entries("f1"), "abc", STAMP)
        leaderboard.merge(ledger, self.entries("f2"), "abc", STAMP)
        rows = leaderboard.ranked(ledger, "retrieval")
        self.assertEqual(len(rows), len({r["arm"] for r in rows}))
        self.assertTrue(all(r["confirmation"] is not None for r in rows))

        # A tuned arm names other thresholds on the second fixture. It still confirms.
        retuned_ledger = {"entries": []}
        leaderboard.merge(retuned_ledger, self.entries("f1"), "abc", STAMP)
        retuned = self.entries("f3")
        for entry in retuned:
            if entry["arm"] == "tfidf-cutoff":
                entry["configuration"] += " (retuned)"
                entry["test"]["exact"] = 0.123
        leaderboard.merge(retuned_ledger, retuned, "abc", STAMP)
        rows = {r["arm"]: r for r in leaderboard.ranked(retuned_ledger, "retrieval")}
        self.assertEqual(rows["tfidf-cutoff"]["confirmation"], 0.123)
        qrows = leaderboard.ranked(ledger, "qualifier")
        self.assertEqual(qrows[0]["arm"], "keywords-filenames")

    def test_sdebench_entries_keep_each_session_apart_and_rank_by_corrections(self):
        root = REPOSITORY_ROOT / "results"
        ledger = {"entries": []}
        for session in ("c1", "b2"):
            summary = json.loads((root / f"{session}-summary.json").read_text())
            entries = leaderboard.sdebench_entries(summary, session)
            leaderboard.merge(ledger, entries, "abc", STAMP)
        # The same arm in two sessions makes two entries.
        names = sorted(e["configuration"] for e in ledger["entries"])
        self.assertIn("project-memory in b2", names)
        self.assertIn("project-memory in c1", names)
        self.assertEqual(len(names), 4)

        rows = leaderboard.ranked(ledger, "sdebench")
        corrections = [r["sdebench"]["corrections_per_task"] for r in rows]
        self.assertEqual(corrections, sorted(corrections))
        self.assertEqual(rows[-1]["arm"], "vanilla")
        # A second merge of the same summaries is not a new run.
        summary = json.loads((root / "b2-summary.json").read_text())
        leaderboard.merge(
            ledger, leaderboard.sdebench_entries(summary, "b2"), "abc", STAMP
        )
        self.assertTrue(all(e["runs"] == 1 for e in ledger["entries"]))

    def test_live_entries_come_from_paired_comparisons(self):
        root = REPOSITORY_ROOT / "runs"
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
                STAMP,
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


if __name__ == "__main__":
    unittest.main()
