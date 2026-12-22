"""Floor tests (criterion + reachability) for TQ-100b-2, TQ-100b-1-i and TQ-100b-1-iii.

These ACs declare no test_spec, so each gets a criterion test on the Then clause
and a reachability test that runs pytest itself as a subprocess.
"""

from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

from scripts.ac_store import test_enforcement as te
from unit_tests.ac_store import _tq_100b_1_support as sup


def _one_failing(tmp: Path, ac_id: str, status: str):
    store = sup.make_store(tmp / "store", {ac_id: status})
    suite = tmp / "suite"
    suite.mkdir()
    return store, suite, sup.write_failing_test(suite, "case", ac_id)


class TestDoneAcEnforced(unittest.TestCase):
    def test_tq_100b_2_done_ac_is_classified_enforced(self):
        # covers: TQ-100b-2
        # angle: criterion
        """A done AC is enforced; a todo control with the same shape is informational."""
        with sup.tempdir() as t:
            store = sup.make_store(Path(t) / "s", {"ZZ-5-done": "done", "ZZ-6-todo": "todo"})
            cache = te.build_ac_work_status_cache(store)
            self.assertEqual(te.classify_by_work_status("ZZ-5-done", cache), "enforced")
            self.assertEqual(te.classify_by_work_status("ZZ-6-todo", cache), "informational")

    def test_tq_100b_2_done_ac_failure_fails_the_run_via_pytest(self):
        # covers: TQ-100b-2
        # angle: reachability
        """Real pytest run: failing test on a done AC, no extra marker, exits 1 as FAILED."""
        with sup.tempdir() as t:
            store, suite, path = _one_failing(Path(t), "ZZ-5-done", "done")
            self.assertNotIn("mark", path.read_text(encoding="utf-8"))
            res = sup.run_pytest([path], store)
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertEqual(sup.outcomes(res), {"test_case": "FAILED"}, res.stdout)


class TestTransitionNeedsNoTestEdit(unittest.TestCase):
    def test_tq_100b_1_i_work_status_change_alone_flips_the_classification(self):
        # covers: TQ-100b-1-i
        # angle: criterion
        """The same AC id classifies informational then enforced after only work_status changes."""
        with sup.tempdir() as t:
            store = sup.make_store(Path(t) / "s", {"ZZ-7-flip": "in_progress"})
            first = te.classify_by_work_status("ZZ-7-flip", te.build_ac_work_status_cache(store))
            sup.make_store(Path(t) / "s", {"ZZ-7-flip": "done"})
            second = te.classify_by_work_status("ZZ-7-flip", te.build_ac_work_status_cache(store))
            self.assertEqual((first, second), ("informational", "enforced"))

    def test_tq_100b_1_i_two_pytest_runs_flip_from_non_blocking_to_blocking(self):
        # covers: TQ-100b-1-i
        # angle: reachability
        """Run 1 exits 0 (XFAIL); only the store changes; run 2 exits 1 (FAILED)."""
        with sup.tempdir() as t:
            store, suite, path = _one_failing(Path(t), "ZZ-7-flip", "todo")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            r1 = sup.run_pytest([path], store)
            sup.make_store(Path(t) / "store", {"ZZ-7-flip": "done"})
            r2 = sup.run_pytest([path], store)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            self.assertEqual((r1.returncode, sup.outcomes(r1)), (0, {"test_case": "XFAIL"}), r1.stdout)
            self.assertEqual((r2.returncode, sup.outcomes(r2)), (1, {"test_case": "FAILED"}), r2.stdout)


class TestOncePerSessionAndStable(unittest.TestCase):
    def _mixed(self, tmp: Path):
        store = sup.make_store(tmp / "store", {"ZZ-8-done": "done", "ZZ-9-todo": "todo", "ZZ-10-todo": "todo"})
        suite = tmp / "suite"
        suite.mkdir()
        sup.write_counting_conftest(suite)
        paths = [
            sup.write_failing_test(suite, "a_done", "ZZ-8-done"),
            sup.write_failing_test(suite, "b_todo", "ZZ-9-todo"),
            sup.write_failing_test(suite, "c_todo", "ZZ-10-todo"),
            sup.write_failing_test(suite, "d_absent", "ZZ-404-absent"),
        ]
        return store, paths

    def test_tq_100b_1_iii_store_is_read_exactly_once_for_a_multi_test_session(self):
        # covers: TQ-100b-1-iii
        # angle: criterion
        """Four failing tagged tests, one session: exactly one AC-store read."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store, paths = self._mixed(tmp)
            counter = tmp / "reads.txt"
            res = sup.run_pytest(paths, store, extra_env={"TQ100B_READ_COUNT_FILE": str(counter)})
            self.assertEqual(len(sup.outcomes(res)), 4, res.stdout)
            self.assertEqual(counter.read_text(encoding="utf-8").splitlines(), ["read"], res.stdout)

    def test_tq_100b_1_iii_partition_and_outcome_identical_across_orderings(self):
        # covers: TQ-100b-1-iii
        # angle: reachability
        """Several orderings (and pytest-randomly seeds when installed) give one partition."""
        with sup.tempdir() as t:
            tmp = Path(t)
            store, paths = self._mixed(tmp)
            runs = []
            for order in sup.permutations(paths, 4):
                runs.append(sup.run_pytest(order, store, extra_env={"TQ100B_READ_COUNT_FILE": str(tmp / "c.txt")}))
            try:
                import pytest_randomly  # noqa: F401
                for seed in ("11", "22", "33"):
                    runs.append(sup.run_pytest(paths, store, ["-p", "randomly", f"--randomly-seed={seed}"],
                                               {"TQ100B_READ_COUNT_FILE": str(tmp / "c.txt")}))
            except ImportError:
                pass
            expected = {"test_a_done": "FAILED", "test_b_todo": "XFAIL",
                        "test_c_todo": "XFAIL", "test_d_absent": "FAILED"}
            self.assertGreaterEqual(len(runs), 4)
            for res in runs:
                self.assertEqual((res.returncode, sup.outcomes(res)), (1, expected), res.stdout)


if __name__ == "__main__":
    unittest.main()
