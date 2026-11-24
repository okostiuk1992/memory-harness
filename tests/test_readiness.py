import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# The checks folder lives outside the installed package.
with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from checks.readiness import settlement_candidate


class ReadinessTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
