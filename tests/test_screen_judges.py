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

    def test_the_gate_asks_the_judge_only_about_weak_matches(self):
        answers = {"q1": {"1": 0.1, "2": 0.1}}
        shares = {"q1": {"1": 0.2, "2": 0.6}}
        asked = screen_judges.gated(answers, shares, 0.5)
        self.assertEqual(asked, {"q1": {"1": 0.1, "2": None}})
        self.assertEqual(screen_judges.judged(asked, [{"id": "q1"}]), 1)
        # A record that the gate passes stays, as an abstention does.
        self.assertEqual(screen_judges.keep({"q1": [1, 2]}, asked, 0.5), {"q1": [2]})

    def test_gate_tuning_prefers_fewer_judge_calls_at_equal_dev_value(self):
        dev = [{"id": "q1", "expected": [1]}, {"id": "q2", "expected": []}]
        delivered = {"q1": [1], "q2": [2]}
        answers = {"q1": {"1": 0.9}, "q2": {"2": 0.1}}
        # Only the wrong record is a weak match, so a gate above 0.1 and up to 0.8 judges it alone.
        shares = {"q1": {"1": 0.8}, "q2": {"2": 0.1}}
        gate, cutoff = screen_judges.tune_gate(dev, delivered, answers, shares)
        self.assertEqual(gate, 0.15)
        self.assertEqual(cutoff, 0.125)
        asked = screen_judges.gated(answers, shares, gate)
        self.assertEqual(
            screen_judges.keep(delivered, asked, cutoff), {"q1": [1], "q2": []}
        )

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

    def test_selector_prompt_uses_letters_and_parses_at_most_two_picks(self):
        prompt = screen_judges.select_prompt("Task one.", ["Rule one.", "Rule two."])
        self.assertIn("A. Rule one.\nB. Rule two.", prompt)
        self.assertIn("at most two", prompt)
        parse = screen_judges.parse_selection
        self.assertEqual(parse('{"rules": ["B", "a"]}', 2), [1, 0])
        self.assertEqual(parse('{"rules": ["A", "B", "C"]}', 3), [0, 1])
        self.assertEqual(parse('{"rules": ["Z", "A", "A"]}', 2), [0])
        self.assertEqual(parse('{"rules": []}', 2), [])
        self.assertEqual(parse("no JSON here", 2), [])
        self.assertEqual(parse('{"rules": "A"}', 2), [])

    def test_pools_keep_the_arm_records_first_without_duplicates(self):
        delivered = {"q1": [5], "q2": []}
        top = {"q1": [7, 5, 8], "q2": [1, 2, 3]}
        self.assertEqual(
            screen_judges.pools(delivered, top, 2), {"q1": [5, 7], "q2": [1, 2]}
        )

    def test_selections_map_letters_to_records_and_reuse_the_cache(self):
        fixture = {
            "fixture_sha256": "abc",
            "records": [
                {"id": 4, "text": "Rule four.", "example": ""},
                {"id": 9, "text": "Rule nine.", "example": ""},
            ],
            "queries": [
                {"id": "q1", "text": "Task one.", "split": "dev"},
                {"id": "q2", "text": "Task two.", "split": "test"},
            ],
        }
        calls = []

        def select(task, rules):
            calls.append(rules)
            return [1]

        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "select.json"
            pool = {"q1": [4, 9], "q2": [4]}
            # Only the named splits call the selector.
            chosen, _ = screen_judges.selections(fixture, pool, select, cache, ("dev",))
            again, _ = screen_judges.selections(fixture, pool, select, cache, ("dev",))
        self.assertEqual(chosen, {"q1": [9]})
        self.assertEqual(again, chosen)
        self.assertEqual(calls, [["Rule four.", "Rule nine."]])

    def test_the_codex_selector_runs_a_read_only_turn_and_records_the_input(self):
        seen = {}

        def run(cwd, prompt, **options):
            seen.update(options, prompt=prompt, git=(Path(cwd) / ".git").is_dir())
            usage = {"input_tokens": 120, "cached_input_tokens": 100}
            return {"answer": '{"rules": ["B"]}', "usage": usage}

        usage = []
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(screen_judges.codex, "run", run),
            patch.object(screen_judges.codex, "isolated_home") as home,
        ):
            home.return_value.__enter__.return_value = Path(folder)
            select = screen_judges.codex_select(Path(folder) / "traces", usage)
            self.assertEqual(select("Task one.", ["Rule one.", "Rule two."]), [1])
        self.assertEqual(seen["sandbox"], "read-only")
        self.assertTrue(seen["git"])
        self.assertIn("Do not run commands", seen["prompt"])
        self.assertEqual(usage, [20])


if __name__ == "__main__":
    unittest.main()
