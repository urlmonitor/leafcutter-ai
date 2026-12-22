"""TQ-100c-2-i: a done AC with zero covering tests is flagged by the integrity check."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c


class TestZeroCoverageViolation(unittest.TestCase):
    def test_done_ac_with_zero_covering_tests_is_flagged_and_the_message_names_it(self):
        # covers: TQ-100c-2-i
        # angle: criterion
        """A done AC with no tag anywhere in a real tree is flagged; the message names its id verbatim."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-91-done": "done"})
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            res = c.run_check(suite, store)
            named = c.lines_naming(res, "ZZ-91-done")
            self.assertTrue(named, c.combined(res))
            self.assertEqual(res.returncode, 1, c.combined(res))
            self.assertFalse([ln for ln in named if "dangling" in ln.lower()], named)

    def test_zero_coverage_violation_blocks_at_the_pre_pytest_entry_point(self):
        # covers: TQ-100c-2-i
        # angle: reachability
        """Subprocess of the production entry point: non-zero exit when uncovered, zero when covered."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-92-done": "done"})
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            blocked = c.run_check(suite, store)
            self.assertNotEqual(blocked.returncode, 0, c.combined(blocked))
            self.assertIn("ZZ-92-done", c.combined(blocked))
            c.write_test(suite, "covering", "ZZ-92-done", body=c.PASS_BODY)
            clean = c.run_check(suite, store)
            self.assertEqual(clean.returncode, 0, c.combined(clean))

    def test_zero_coverage_violation_is_reported_as_a_distinct_class_from_an_assertion_failure(self):
        # covers: TQ-100c-2-i
        # angle: boundary
        """One tree with a done AC lacking tests AND a genuinely failing covered test: separate output classes."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-93-done": "done", "ZZ-94-done": "done"})
            suite = tmp / "suite"
            failing = c.write_test(suite, "failing_case", "ZZ-94-done")
            gate = c.run_check(suite, store)
            self.assertEqual(gate.returncode, 1, c.combined(gate))
            gate_out = c.combined(gate)
            self.assertIn("ZZ-93-done", gate_out)
            self.assertNotIn("test_failing_case", gate_out)
            self.assertNotIn("ZZ-94-done", gate_out)
            self.assertNotIn("FAILED", gate_out)
            session = sup.run_pytest([failing], store)
            self.assertEqual(sup.outcomes(session), {"test_failing_case": "FAILED"}, session.stdout)
            self.assertNotIn("ZZ-93-done", session.stdout)

    def test_adding_a_covering_tag_for_the_named_ac_clears_that_violation_and_nothing_else(self):
        # covers: TQ-100c-2-i
        # angle: failure
        """Run 1 flags two done ACs; adding one tag clears exactly that one; the other record is unchanged."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-95-done": "done", "ZZ-96-done": "done"})
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            one = c.run_check(suite, store)
            self.assertTrue(c.lines_naming(one, "ZZ-95-done"), c.combined(one))
            self.assertTrue(c.lines_naming(one, "ZZ-96-done"), c.combined(one))
            c.write_test(suite, "covers_95", "ZZ-95-done", body=c.PASS_BODY)
            two = c.run_check(suite, store)
            self.assertEqual(c.lines_naming(two, "ZZ-95-done"), [], c.combined(two))
            self.assertEqual(c.lines_naming(two, "ZZ-96-done"), c.lines_naming(one, "ZZ-96-done"))
            self.assertEqual(two.returncode, 1, c.combined(two))
            c.write_test(suite, "covers_96", "ZZ-96-done", body=c.PASS_BODY)
            three = c.run_check(suite, store)
            self.assertEqual(three.returncode, 0, c.combined(three))

    def test_a_not_done_ac_with_zero_covering_tests_is_not_flagged(self):
        # covers: TQ-100c-2-i
        # angle: boundary
        """Negative control paired with a positive: the done AC is flagged, the todo/in_progress ACs are not."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(
                tmp / "store",
                {"ZZ-97-done": "done", "ZZ-98-todo": "todo", "ZZ-99-wip": "in_progress"},
            )
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            res = c.run_check(suite, store)
            self.assertTrue(c.lines_naming(res, "ZZ-97-done"), c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-98-todo"), [], c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-99-wip"), [], c.combined(res))
            self.assertEqual(res.returncode, 1, c.combined(res))


if __name__ == "__main__":
    unittest.main()
