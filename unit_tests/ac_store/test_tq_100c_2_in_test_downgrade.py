"""TQ-100c-2: a done-AC test cannot downgrade itself; AC work_status decides."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c

_ENFORCED_OUTCOMES = {"FAILED", "ERROR"}


class TestInTestDowngradeResistance(unittest.TestCase):
    def test_ac1_self_declared_skip_or_xfail_on_a_done_ac_test_stays_enforced(self):
        # covers: TQ-100c-2
        # angle: criterion
        """AC-1: skip / xfail markers on a done-AC failing test do not soften it: FAILED and exit 1."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-81-done": "done"})
            suite = tmp / "suite"
            skipped = c.write_test(suite, "skip_marked", "ZZ-81-done", decorators=("@pytest.mark.skip(reason='quiet')",))
            xfailed = c.write_test(suite, "xfail_marked", "ZZ-81-done", decorators=("@pytest.mark.xfail(reason='quiet')",))
            res = sup.run_pytest([skipped, xfailed], store)
            got = sup.outcomes(res)
            self.assertEqual(set(got), {"test_skip_marked", "test_xfail_marked"}, res.stdout)
            for name, outcome in got.items():
                self.assertIn(outcome, _ENFORCED_OUTCOMES, f"{name}: {outcome}\n{res.stdout}")
            self.assertEqual(res.returncode, 1, res.stdout)

    def test_ac1_the_decision_comes_from_work_status_not_from_the_marker(self):
        # covers: TQ-100c-2
        # angle: discrimination
        """AC-1: identical marked test file; AC todo -> informational, AC done -> FAILED. Only work_status flips."""
        with sup.tempdir() as t:
            tmp = Path(t)
            suite = tmp / "suite"
            path = c.write_test(suite, "marked", "ZZ-82-ac", decorators=("@pytest.mark.xfail(reason='quiet')",))
            todo_store = sup.make_store(tmp / "todo", {"ZZ-82-ac": "todo"})
            done_store = sup.make_store(tmp / "done", {"ZZ-82-ac": "done"})
            soft = sup.run_pytest([path], todo_store)
            self.assertEqual(soft.returncode, 0, soft.stdout)
            self.assertEqual(sup.outcomes(soft).get("test_marked"), "XFAIL", soft.stdout)
            hard = sup.run_pytest([path], done_store)
            self.assertIn(sup.outcomes(hard).get("test_marked"), _ENFORCED_OUTCOMES, hard.stdout)
            self.assertEqual(hard.returncode, 1, hard.stdout)

    def test_ac1_an_in_test_xfail_call_on_a_done_ac_test_stays_enforced(self):
        # covers: TQ-100c-2
        # angle: criterion
        """AC-1: a pytest.xfail() call in the body of a done-AC test does not soften it: FAILED and exit 1."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-84-done": "done"})
            path = c.write_test(tmp / "suite", "xfail_call", "ZZ-84-done", body="pytest.xfail('quiet')")
            res = sup.run_pytest([path], store)
            self.assertIn(sup.outcomes(res).get("test_xfail_call"), _ENFORCED_OUTCOMES, res.stdout)
            self.assertEqual(res.returncode, 1, res.stdout)

    def test_ac1_a_conditional_environment_skip_stays_a_skip(self):
        # covers: TQ-100c-2
        # angle: boundary
        """AC-1 boundary: skipif with a true condition is an environment skip, not a self-downgrade: SKIPPED, exit 0."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-85-done": "done"})
            path = c.write_test(
                tmp / "suite", "env_skip", "ZZ-85-done",
                decorators=("@pytest.mark.skipif(True, reason='not this platform')",),
            )
            res = sup.run_pytest([path], store)
            self.assertEqual(sup.outcomes(res).get("test_env_skip"), "SKIPPED", res.stdout)
            self.assertEqual(res.returncode, 0, res.stdout)

    def test_ac2_one_pre_pytest_check_reports_zero_coverage_and_dangling_together(self):
        # covers: TQ-100c-2
        # angle: seam
        """AC-2: the single integrity entry point carries both the dangling-tag class and the done-AC zero-coverage class."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-83-done": "done"})
            suite = tmp / "suite"
            c.write_test(suite, "dangler", "ZZ-9983-absent", body=c.PASS_BODY)
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            out = c.combined(res)
            self.assertIn("ZZ-9983-absent", out)
            self.assertIn("ZZ-83-done", out)

    def test_ac2_report_only_prints_the_same_violations_and_exits_zero(self):
        # covers: TQ-100c-2
        # angle: boundary
        """AC-2 rollout: --report-only names the same violations but does not fail the run."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store = sup.make_store(tmp / "store", {"ZZ-86-done": "done"})
            suite = tmp / "suite"
            c.write_test(suite, "dangler", "ZZ-9986-absent", body=c.PASS_BODY)
            res = subprocess.run(
                [
                    sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
                    "--test-root", str(suite), "--ac-store-root", str(store), "--report-only",
                ],
                capture_output=True, text=True, timeout=120, cwd=str(c.REPO_ROOT),
            )
            out = c.combined(res)
            self.assertEqual(res.returncode, 0, out)
            self.assertIn("ZZ-9986-absent", out)
            self.assertIn("ZZ-86-done", out)
            self.assertIn("report-only", out)


if __name__ == "__main__":
    unittest.main()
