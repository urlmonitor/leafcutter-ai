"""TQ-100c-2-ii: a done -> not-done downgrade while the covering test fails is flagged."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c


class TestDowngradeWhileFailing(unittest.TestCase):
    def _repo_with_done_store(self, tmp: Path, ids: list[str]) -> tuple[Path, Path]:
        repo = tmp / "repo"
        c.init_repo(repo)
        store = sup.make_store(repo / "store", {i: "done" for i in ids})
        c.commit_all(repo, "ACs done")
        return repo, store

    def test_ac1_downgrade_of_an_ac_with_a_failing_covering_test_is_flagged(self):
        # covers: TQ-100c-2-ii
        # angle: criterion
        """done (committed) -> todo (working tree) with a failing covering test: non-zero, names AC and test."""
        with sup.tempdir() as t:
            tmp = Path(t)
            repo, _ = self._repo_with_done_store(tmp, ["ZZ-101-ac"])
            ac = "ZZ-101-ac"
            suite = tmp / "suite"
            c.write_test(suite, "regressed_case", ac)
            store = sup.make_store(repo / "store", {ac: "todo"})
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            named = c.lines_naming(res, ac)
            self.assertTrue(any("test_regressed_case" in ln for ln in named), c.combined(res))

    def test_ac1_only_the_conjunction_of_git_downgrade_and_failing_test_blocks(self):
        # covers: TQ-100c-2-ii
        # angle: discrimination
        """Three ACs: downgraded+failing is flagged; downgraded+passing and always-todo+failing are not."""
        with sup.tempdir() as t:
            tmp = Path(t)
            repo = tmp / "repo"
            c.init_repo(repo)
            sup.make_store(repo / "store", {"ZZ-102-a": "done", "ZZ-103-b": "done", "ZZ-104-c": "todo"})
            c.commit_all(repo, "baseline")
            suite = tmp / "suite"
            c.write_test(suite, "a_failing", "ZZ-102-a")
            c.write_test(suite, "b_passing", "ZZ-103-b", body=c.PASS_BODY)
            c.write_test(suite, "c_failing", "ZZ-104-c")
            store = sup.make_store(
                repo / "store", {"ZZ-102-a": "todo", "ZZ-103-b": "todo", "ZZ-104-c": "todo"}
            )
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            self.assertTrue(c.lines_naming(res, "ZZ-102-a"), c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-103-b"), [], c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-104-c"), [], c.combined(res))

    def test_ac1_downgrade_already_committed_on_a_branch_is_found_via_the_merge_base(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """Clean tree: the downgrade is a committed branch change; merge-base with main says done."""
        with sup.tempdir() as t:
            tmp = Path(t)
            ac = "ZZ-105-ac"
            repo, _ = self._repo_with_done_store(tmp, [ac])
            c.git(repo, "checkout", "-q", "-b", "feature")
            store = sup.make_store(repo / "store", {ac: "todo"})
            c.commit_all(repo, "downgrade")
            suite = tmp / "suite"
            c.write_test(suite, "regressed_case", ac)
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            self.assertTrue(c.lines_naming(res, ac), c.combined(res))

    def test_ac1_downgrade_with_a_passing_covering_test_exits_clean_through_the_entry_point(self):
        # covers: TQ-100c-2-ii
        # angle: reachability
        """Subprocess exit code is the consumed verdict: failing -> 1, same downgrade once the test passes -> 0."""
        with sup.tempdir() as t:
            tmp = Path(t)
            ac = "ZZ-106-ac"
            repo, _ = self._repo_with_done_store(tmp, [ac])
            suite = tmp / "suite"
            c.write_test(suite, "case", ac)
            store = sup.make_store(repo / "store", {ac: "todo"})
            self.assertEqual(c.run_check(suite, store).returncode, 1)
            c.write_test(suite, "case", ac, body=c.PASS_BODY)
            clean = c.run_check(suite, store)
            self.assertEqual(clean.returncode, 0, c.combined(clean))


if __name__ == "__main__":
    unittest.main()
