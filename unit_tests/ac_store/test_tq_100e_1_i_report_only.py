"""TQ-100e-1-i: report-only surfaces every result but never fails the run."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100e_1_support as s

FAILING = {"shipped": s.DONE_AC, "untagged": None, "dangling": s.ABSENT_AC}


class TestReportOnly(unittest.TestCase):
    def _suite(self, root: Path):
        return s.make_suite(root, FAILING, passing=("healthy",))

    def test_ac1_report_only_surfaces_failures_and_exits_zero(self):
        # covers: TQ-100e-1-i
        # angle: criterion
        """AC-1: every result is in the report; the run outcome is non-failing."""
        with sup.tempdir() as t:
            store, _suite, paths = self._suite(Path(t))
            res = s.run(paths, store, mode="report-only")
            self.assertEqual(res.returncode, 0, res.stdout)
            seen = sup.outcomes(res)
            self.assertEqual(set(seen), {"test_shipped", "test_untagged", "test_dangling", "test_healthy"}, res.stdout)
            for name in ("test_shipped", "test_untagged", "test_dangling"):
                self.assertIn(seen[name], ("XFAIL", "FAILED"), res.stdout)
            self.assertEqual(seen["test_healthy"], "PASSED")

    def test_ac1_the_same_suite_blocks_in_blocking_mode_control(self):
        # covers: TQ-100e-1-i
        # angle: discrimination
        """AC-1 control: the suite really would block; only the mode differs."""
        with sup.tempdir() as t:
            store, _suite, paths = self._suite(Path(t))
            blocked = s.run(paths, store, mode="blocking")
            self.assertEqual(blocked.returncode, 1, blocked.stdout)
            self.assertEqual(sup.outcomes(blocked).get("test_shipped"), "FAILED", blocked.stdout)
            quiet = s.run(paths, store, mode="report-only")
            self.assertEqual(quiet.returncode, 0, quiet.stdout)

    def test_ac1_report_only_is_order_independent(self):
        # covers: TQ-100e-1-i
        # angle: boundary
        """AC-1: report-only never blocks whatever the collection order."""
        with sup.tempdir() as t:
            store, _suite, paths = self._suite(Path(t))
            for ordering in sup.permutations(paths, limit=2):
                res = s.run(ordering, store, mode="report-only")
                self.assertEqual(res.returncode, 0, res.stdout)
                self.assertEqual(len(sup.outcomes(res)), 4, res.stdout)


if __name__ == "__main__":
    unittest.main()
