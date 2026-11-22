import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import screen_judges  # noqa: E402


class ScreenJudgeTests(unittest.TestCase):
    def test_keep_uses_the_cutoff_and_keeps_abstentions(self):
        delivered = {"q1": [1, 2], "q2": [3], "q3": []}
        answers = {"q1": {"1": 0.9, "2": 0.1}, "q2": {"3": None}, "q3": {}}
        self.assertEqual(
            screen_judges.keep(delivered, answers, 0.5),
            {"q1": [1], "q2": [3], "q3": []},
        )
        self.assertEqual(screen_judges.keep(delivered, answers, 0.0), delivered)

    def test_tuning_reads_dev_only_and_prefers_the_lowest_cutoff(self):
        dev = [
            {"id": "q1", "expected": [1]},
            {"id": "q2", "expected": []},
        ]
        delivered = {"q1": [1], "q2": [2]}
        # Any cutoff above 0.2 and up to 0.8 drops the wrong record and keeps the right one.
        answers = {"q1": {"1": 0.8}, "q2": {"2": 0.2}}
        self.assertEqual(screen_judges.tune(dev, delivered, answers), 0.225)

    def test_the_llm_judge_reads_the_answer_probabilities(self):
        reply = {
            "choices": [
                {
                    "logprobs": {
                        "content": [
                            {
                                "top_logprobs": [
                                    {"token": "A", "logprob": math.log(0.6)},
                                    {"token": " B", "logprob": math.log(0.2)},
                                    {"token": "C", "logprob": math.log(0.2)},
                                ]
                            }
                        ]
                    }
                }
            ]
        }
        with patch.object(
            screen_judges.urllib.request,
            "urlopen",
            return_value=io.BytesIO(json.dumps(reply).encode()),
        ) as opened:
            score = screen_judges.llm_judge("http://127.0.0.1:1/v1", "m")(
                "task", "rule"
            )
        self.assertAlmostEqual(score, 0.75)
        body = json.loads(opened.call_args.args[0].data)
        self.assertTrue(body["logprobs"])
        self.assertIn(
            "Does this rule govern the requested work?", body["messages"][0]["content"]
        )

    def test_judgments_reuse_the_cache_and_check_the_fixture(self):
        fixture = {
            "fixture_sha256": "abc",
            "records": [{"id": 1, "text": "Rule one.", "example": ""}],
            "queries": [{"id": "q1", "text": "Task one."}],
        }
        calls = []

        def judge(task, rule):
            calls.append((task, rule))
            return 0.7

        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "judgments.json"
            answers, _ = screen_judges.judgments(fixture, {"q1": [1]}, judge, cache)
            again, _ = screen_judges.judgments(fixture, {"q1": [1]}, judge, cache)
            self.assertEqual(answers, {"q1": {"1": 0.7}})
            self.assertEqual(again, answers)
            self.assertEqual(calls, [("Task one.", "Rule one.")])
            with self.assertRaisesRegex(ValueError, "another fixture"):
                screen_judges.judgments(
                    {**fixture, "fixture_sha256": "xyz"}, {"q1": [1]}, judge, cache
                )


if __name__ == "__main__":
    unittest.main()
