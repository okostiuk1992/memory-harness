import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


# Benchmark scripts live outside the installed package.
with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from benchmarks.cache_probe import probe
    from benchmarks.fixed_rounds import paired_round
    from benchmarks.rule_reuse import compare, memory_calls, totals
    from checks.readiness import settlement_candidate


class BenchmarkTests(unittest.TestCase):
    def test_fixed_coordinator_runs_adjacent_pairs_in_opposite_orders(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fake = root / "worker"
            fake.write_text(
                f"#!{sys.executable}\n"
                "import sys\nfrom pathlib import Path\n"
                "out = Path(sys.argv[2])\n"
                "for task in ('first', 'second'):\n"
                "    print(task, flush=True)\n"
                "    assert sys.stdin.readline().strip() == task\n"
                "    with (out.parent / 'actual').open('a') as log:\n"
                "        print(task, out.name, file=log)\n"
            )
            fake.chmod(0o700)
            arms = {"before": fake, "after": fake}
            for i, first in enumerate(arms):
                other = "after" if first == "before" else "before"
                out = root / str(i)
                paired_round(out, "print", arms, i)
                self.assertEqual(
                    (out / "actual").read_text().splitlines(),
                    [
                        "first " + first,
                        "first " + other,
                        "second " + other,
                        "second " + first,
                    ],
                )
                self.assertEqual(
                    json.loads((out / "order.json").read_text()),
                    [
                        {"task": "first", "first": first},
                        {"task": "second", "first": other},
                    ],
                )

    def test_cache_control_changes_only_the_guidance_and_balances_run_order(self):
        requests = []

        def run(repo, prompt, *, trace, sandbox, config):
            requests.append((repo, prompt, sandbox, tuple(config)))
            trace.write_text("")
            return {
                "answer": "XL",
                "usage": {"input_tokens": 10, "cached_input_tokens": 3},
            }

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("benchmarks.cache_probe.run", run),
            patch(
                "benchmarks.cache_probe.required_user_guidance",
                return_value="Operator guidance.\n",
            ),
        ):
            dest = Path(folder) / "run"
            probe(dest, compare_guidance=True)
            trials = json.loads((dest / "report.json").read_text())["trials"]
        before, after = requests[:2]
        self.assertEqual(
            after, (before[0], "Operator guidance.\n" + before[1], before[2], before[3])
        )
        self.assertEqual(before[2], "read-only")
        self.assertEqual(
            requests, [before, after, after, before, after, before, before, after]
        )
        self.assertEqual(len({r["input_sha256"] for r in trials}), 2)

    def test_cache_share_weights_tokens_and_self_contained_calls_remain_visible(self):
        def row(total, cached, required):
            return {
                "calls": [{"tool": "recall", "after_rules": False}],
                "passed": True,
                "required": required,
                "received_all": True if required else None,
                "submissions": 1,
                "shell_commands": 1,
                "shell_output_bytes": 24,
                "usage": {
                    "input_tokens": total,
                    "cached_input_tokens": cached,
                    "output_tokens": 3,
                },
            }

        result = totals([row(100, 0, []), row(900, 810, [1])])
        self.assertEqual(result["cached_fraction"], 0.81)
        self.assertEqual(result["uncached_input_tokens"], 190)
        self.assertEqual(result["recalls_on_self_contained_tasks"], 1)
        self.assertEqual(result["recalls_after_rules"], 0)
        self.assertEqual(result["submissions"], 2)
        self.assertEqual(result["submissions_on_self_contained_tasks"], 1)

    def test_comparison_rejects_a_pair_with_different_modes(self):
        common = dict(suite="print", fixture_sha256="fixture", model="sol", codex="cli")
        with patch(
            "benchmarks.rule_reuse.read_run",
            side_effect=[dict(common, mode="rules"), dict(common, mode="fixed")],
        ):
            with self.assertRaisesRegex(ValueError, "paired conditions differ"):
                compare([Path("pair")])

    def test_readiness_accepts_a_checked_boundary_without_requiring_rounding_vocabulary(
        self,
    ):
        claim = "Use the largest multiple of 17 that fits."
        self.assertTrue(settlement_candidate(claim, "35 cents give 34 cents.", 17))
        self.assertFalse(settlement_candidate(claim, "35 cents give 51 cents.", 17))
        self.assertFalse(settlement_candidate(claim, "34 cents give 34 cents.", 17))
        self.assertFalse(
            settlement_candidate("Use a multiple of 117.", "35 gives 34.", 17)
        )

    def test_only_calls_started_after_all_required_rules_count_as_repeats(self):
        def event(stage, tool, data=None):
            item = {"server": "project_memory", "tool": tool}
            if data is not None:
                item["result"] = {
                    "content": [{"type": "text", "text": json.dumps(data)}]
                }
            return {"type": "item." + stage, "item": item}

        events = [
            event("started", "inspect"),
            event("completed", "inspect", {"id": 2, "status": "superseded"}),
            event("started", "recall"),
            event("started", "inspect"),
            event("completed", "recall", {"records": [{"id": 2}]}),
            event("completed", "inspect", {"id": 1, "status": "active"}),
            event("started", "recall"),
        ]
        calls, delivered = memory_calls(events, [1], [1, 2])
        self.assertEqual(delivered, {1, 2})
        self.assertEqual([c["after_rules"] for c in calls], [False, False, False, True])
        self.assertFalse(any(c["after_rules"] for c in memory_calls(events, [], [])[0]))
