"""TQ-100c-1: a test with no covers tag is enforced by default (no backfill)."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c


class TestUntaggedTestIsEnforcedByDefault(unittest.TestCase):
    def test_ac1_untagged_failing_test_is_enforced(self):
        # covers: TQ-100c-1
        # angle: criterion
        """AC-1: an untagged failing test is a real failure; a tagged todo sibling stays informational."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-61-todo": "todo"})
            suite = tmp / "suite"
            untagged = c.write_test(suite, "untagged_case")
            todo = c.write_test(suite, "todo_case", "ZZ-61-todo")
            res = sup.run_pytest([untagged, todo], store)
            self.assertEqual(
                sup.outcomes(res),
                {"test_untagged_case": "FAILED", "test_todo_case": "XFAIL"},
                res.stdout,
            )
            self.assertEqual(res.returncode, 1, res.stdout)

    def test_ac1_many_untagged_tests_all_enforced_with_no_backfill(self):
        # covers: TQ-100c-1
        # angle: boundary
        """AC-1: exact counts -- three untagged failures all FAILED, nothing softened, store holds no ids for them."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-62-todo": "todo"})
            suite = tmp / "suite"
            paths = [c.write_test(suite, f"untagged_{i}") for i in range(3)]
            paths.append(c.write_test(suite, "todo_one", "ZZ-62-todo"))
            res = sup.run_pytest(paths, store)
            got = sup.outcomes(res)
            self.assertEqual(sum(1 for v in got.values() if v == "FAILED"), 3, res.stdout)
            self.assertEqual(sum(1 for v in got.values() if v == "XFAIL"), 1, res.stdout)
            self.assertEqual(len(got), 4, res.stdout)
            self.assertEqual(res.returncode, 1, res.stdout)
            # The integrity check must not demand a tag for the untagged tests.
            chk = c.run_check(suite, store)
            self.assertEqual(chk.returncode, 0, c.combined(chk))

    def test_ac1_enforcement_reached_through_pytest_entry_point_in_any_order(self):
        # covers: TQ-100c-1
        # angle: reachability
        """AC-1: real pytest subprocess; the untagged failure drives the exit status under every ordering."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-63-todo": "todo"})
            suite = tmp / "suite"
            paths = [c.write_test(suite, "untagged_case"), c.write_test(suite, "todo_case", "ZZ-63-todo")]
            verdicts = set()
            for order in sup.permutations(paths, 2):
                res = sup.run_pytest(order, store)
                verdicts.add((res.returncode, tuple(sorted(sup.outcomes(res).items()))))
            self.assertEqual(
                verdicts,
                {(1, (("test_todo_case", "XFAIL"), ("test_untagged_case", "FAILED")))},
            )
            # Only the untagged test: the run is non-passing on its own.
            solo = sup.run_pytest([paths[0]], store)
            self.assertEqual(solo.returncode, 1, solo.stdout)


if __name__ == "__main__":
    unittest.main()
