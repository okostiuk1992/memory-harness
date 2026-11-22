import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import selector_bounds  # noqa: E402


def case(query: str, kind: str, delivered: list[int], expected: list[int]) -> dict:
    return {
        "query": query,
        "type": kind,
        "split": "dev",
        "delivered": delivered,
        "expected": expected,
        "exact": set(delivered) == set(expected),
    }


class SelectorBoundsTests(unittest.TestCase):
    def test_verifier_drops_extras_and_selector_reads_the_pool(self):
        cases = [
            case("q1", "named", [1], [1]),
            # A verifier fixes an extra record. A selector fixes it too.
            case("q2", "multi", [2, 3], [2]),
            # Only the embedder pool holds the expected record.
            case("q3", "paraphrase", [4], [5]),
            # A related no-memory query gets the embedder's own top record.
            case("q4", "none_related", [6], []),
            # Neither the arm nor the pool holds the expected record.
            case("q5", "paraphrase", [], [9]),
        ]
        top3 = {
            "e": {
                "q1": [1, 2, 3],
                "q2": [2, 7, 8],
                "q3": [5, 1, 2],
                "q4": [6, 1, 2],
                "q5": [1, 2, 3],
            }
        }
        r = selector_bounds.bounds(cases, top3)
        self.assertEqual(r["exact"], 1)
        self.assertEqual(
            r["failures"], {"multi": 1, "paraphrase": 2, "none_related": 1}
        )
        # q1, q2, and q4 (an empty expected set) pass a perfect verifier.
        self.assertEqual(r["perfect_verifier_exact"], 3)
        e = r["selector"]["e"]
        self.assertEqual(e["perfect_selector_exact"], 4)
        self.assertEqual((e["paraphrase_top3_hits"], e["paraphrases"]), (1, 2))
        self.assertEqual(e["related_top1_agrees"], 1)
        self.assertEqual(r["related_no_memory_with_a_record"], 1)


if __name__ == "__main__":
    unittest.main()
