import tempfile
import unittest
import unittest.mock
from pathlib import Path

from mem_construct import codex
from mem_construct.memory.application.store import informative_words

from memory_harness.live.domain.followup_suites import TRANSFER_CASES
from memory_harness.retrieval.application import live_deliveries


def ignore_progress(line: str) -> None:
    """The tests do not show the progress lines of a replay."""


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
            # No worker, so the deliveries do not depend on this machine.
            unittest.mock.patch.dict(
                "os.environ", {"MEMORY_SOCKET": str(Path(folder) / "absent.sock")}
            ),
        ):
            frozen = live_deliveries.deliveries(Path(folder), "print", ignore_progress)
        self.assertEqual(len(frozen), 4)
        self.assertTrue(any(c["delivered"] for c in frozen))

    def test_module_names_find_the_rule_that_the_transfer_suite_hides(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            unittest.mock.patch.dict(
                "os.environ", {"MEMORY_SOCKET": str(Path(folder) / "absent.sock")}
            ),
        ):
            frozen = live_deliveries.deliveries(
                Path(folder), "transfer", ignore_progress
            )
        by_case = {c["case"]: c for c in frozen}
        self.assertEqual(by_case["module"]["delivered"], [1])
        self.assertEqual(by_case["module"]["scope_source"], "module_name")

    def test_transfer_oracles_need_the_rule(self):
        reference = {
            "serial": "lambda i: 500 + 7 * i",
            "billable": "lambda grams: -(-grams // 500) * 500",
            "payback": "lambda amount: max(amount - 35, 0)",
            "parcel_tally": "lambda parcels: parcels",
        }
        for _, _, _, name, expression, _ in TRANSFER_CASES:
            f = eval(reference[name])
            for n in (*range(211), 791, 10005):
                self.assertEqual(f(n), eval(expression, {"n": n}), name)
            # Without the rule, the plain identity fails every case that needs memory.
            if name != "parcel_tally":
                self.assertFalse(
                    all(n == eval(expression, {"n": n}) for n in range(211))
                )


if __name__ == "__main__":
    unittest.main()
