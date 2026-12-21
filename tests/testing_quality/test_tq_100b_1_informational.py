"""TQ-100b-1: declared test for the not-done-AC informational branch.

Runs a real pytest session (repo pytest.ini, enforcement plugin loaded) over a
failing test tagged with a todo AC in a synthetic store, in both modes of the
AC_ENFORCE_STRICT switch, with a done-AC control alongside.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup


class TestNotDoneAcTestIsInformationalDeclared(unittest.TestCase):
    def test_not_done_ac_test_is_informational(self):
        # covers: TQ-100b-1
        # angle: criterion
        """Todo AC: XFAIL and exit 0 (visible); strict: FAILED and exit 1; done control: FAILED."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-11-todo": "todo", "ZZ-12-done": "done"})
            suite = tmp / "suite"
            suite.mkdir()
            todo = sup.write_failing_test(suite, "todo_case", "ZZ-11-todo")
            done = sup.write_failing_test(suite, "done_case", "ZZ-12-done")

            masked = sup.run_pytest([todo], store)
            self.assertEqual(masked.returncode, 0, masked.stdout)
            self.assertEqual(sup.outcomes(masked), {"test_todo_case": "XFAIL"}, masked.stdout)

            strict = sup.run_pytest([todo], store, strict=True)
            self.assertEqual(strict.returncode, 1, strict.stdout)
            self.assertEqual(sup.outcomes(strict), {"test_todo_case": "FAILED"}, strict.stdout)

            control = sup.run_pytest([done], store)
            self.assertEqual(control.returncode, 1, control.stdout)
            self.assertEqual(sup.outcomes(control), {"test_done_case": "FAILED"}, control.stdout)


if __name__ == "__main__":
    unittest.main()
