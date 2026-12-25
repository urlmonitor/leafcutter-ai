"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_iii_unresolved.py
GOAL: BO-4500a-6-iii -- a file the operation left in conflict is never committed
      half-resolved. Real step, real merge with an unresolved conflict.
"""

from __future__ import annotations

import unittest

from unit_tests.scripts.commit_during_operation._bo4500a6_support import install_checks, merge_of_main, run_count


def _unresolved_call(case: unittest.TestCase, names: list[str]):
    """main added new.py, both.py is still in conflict; call the step with *names*."""
    sc = merge_of_main(case, resolve=False, edit_shared=False)
    install_checks(sc, "exit 0\n")
    before = {
        "head": sc.head(),
        "merge_head": sc.rev("MERGE_HEAD"),
        "stages": sc.lines_for("both.py"),
        "bytes": sc.read("both.py"),
    }
    case.assertEqual(len(before["stages"]), 3, "fixture: both.py is not unresolved")
    case.assertIn(b"<<<<<<<", before["bytes"], "fixture: no conflict markers")
    return sc, before, sc.run_step(names)


class TestUnresolved(unittest.TestCase):
    def _discrimination(self):
        """Naming a conflicted file is no proof it was resolved."""
        _sc, _before, answer = _unresolved_call(self, ["both.py", "new.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_operation_unresolved", answer)
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertEqual(answer.get("unresolved_paths"), ["both.py"], answer)
        self.assertEqual(answer.get("missing_paths"), [], answer)
        reason = (answer["reason"] or "").lower()
        self.assertIn("merge", reason, answer)
        self.assertIn("both.py", reason, answer)

    def _criterion(self):
        """No commit is recorded and the counting check ran zero times."""
        sc, before, answer = _unresolved_call(self, ["both.py", "new.py"])
        self.assertEqual(sc.head(), before["head"], answer)
        self.assertEqual(run_count(sc), 0, f"a check ran on an unresolved file: {answer}")

    def _reachability(self):
        """Through the real CLI: conflict stages, bytes and MERGE_HEAD are unchanged."""
        sc, before, answer = _unresolved_call(self, ["both.py", "new.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(sc.lines_for("both.py"), before["stages"], answer)
        self.assertEqual(sc.read("both.py"), before["bytes"], answer)
        self.assertEqual(sc.rev("MERGE_HEAD"), before["merge_head"], answer)

    def _boundary(self):
        """Naming only new.py: both.py is unresolved and missing, and nothing is recorded."""
        sc, before, answer = _unresolved_call(self, ["new.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_operation_unresolved", answer)
        self.assertEqual(answer.get("unresolved_paths"), ["both.py"], answer)
        self.assertEqual(answer.get("missing_paths"), ["both.py"], answer)
        self.assertEqual(sc.head(), before["head"], answer)

    def test_unresolved_file_blocks_the_merge_commit_named_or_not(self):
        # covers: BO-4500a-6-iii
        # angle: discrimination
        # angle: criterion
        # angle: reachability
        # angle: boundary
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._criterion()
        self._reachability()
        self._boundary()


if __name__ == "__main__":
    unittest.main()
