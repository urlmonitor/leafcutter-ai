"""TQ-100c-1-i: removing a covers tag hardens a test, never softens it."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c


class TestTagRemovalHardens(unittest.TestCase):
    def _two_runs(self, tmp: Path, work_status: str):
        store = sup.make_store(tmp / "store", {"ZZ-71-ac": work_status})
        suite = tmp / "suite"
        path = c.write_test(suite, "case", "ZZ-71-ac")
        first = sup.run_pytest([path], store)
        c.write_test(suite, "case", None)  # only edit: the tag is removed
        second = sup.run_pytest([path], store)
        return first, second

    def test_ac1_removing_the_tag_of_a_softened_test_makes_it_enforced(self):
        # covers: TQ-100c-1-i
        # angle: criterion
        """AC-1: run 1 (tagged, todo AC) XFAIL exit 0; run 2 (tag removed) FAILED exit 1."""
        with sup.tempdir() as t:
            first, second = self._two_runs(Path(t), "todo")
            self.assertEqual(sup.outcomes(first), {"test_case": "XFAIL"}, first.stdout)
            self.assertEqual(first.returncode, 0, first.stdout)
            self.assertEqual(sup.outcomes(second), {"test_case": "FAILED"}, second.stdout)
            self.assertEqual(second.returncode, 1, second.stdout)

    def test_ac1_no_tag_edit_can_soften_an_enforced_test(self):
        # covers: TQ-100c-1-i
        # angle: failure
        """AC-1: for a done AC the failure is real both with and without the tag; dropping the link never relaxes it."""
        with sup.tempdir() as t:
            first, second = self._two_runs(Path(t), "done")
            for res in (first, second):
                self.assertEqual(sup.outcomes(res), {"test_case": "FAILED"}, res.stdout)
                self.assertEqual(res.returncode, 1, res.stdout)

    def test_ac1_asymmetry_holds_through_the_pytest_entry_point_under_strict(self):
        # covers: TQ-100c-1-i
        # angle: reachability
        """AC-1: through the real plugin entry point, the untagged run is FAILED in both normal and strict modes."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-72-ac": "todo"})
            suite = tmp / "suite"
            path = c.write_test(suite, "case", None)
            normal = sup.run_pytest([path], store)
            strict = sup.run_pytest([path], store, strict=True)
            for res in (normal, strict):
                self.assertEqual(sup.outcomes(res), {"test_case": "FAILED"}, res.stdout)
                self.assertEqual(res.returncode, 1, res.stdout)
            self.assertNotIn("MASKED", normal.stdout)


if __name__ == "__main__":
    unittest.main()
