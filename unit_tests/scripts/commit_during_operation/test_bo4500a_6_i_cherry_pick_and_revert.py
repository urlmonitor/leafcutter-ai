"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_i_cherry_pick_and_revert.py
GOAL: BO-4500a-6-i -- the same rule holds while a cherry-pick or a revert is in
      progress. Real step, real git operations stopped on a real conflict.
"""

from __future__ import annotations

import unittest

from unit_tests.scripts.commit_during_operation._bo4500a6_support import OperationScenario

PICKED_AUTHOR = "Picked Author <picked@example.invalid>"


def _stopped_cherry_pick(case: unittest.TestCase) -> OperationScenario:
    """A side branch commits c.py, then a.py+b.py; only the second is picked and stops on a.py."""
    sc = OperationScenario(case)
    sc.seed_and_commit({"a.py": "a = 1\n", "b.py": "b = 1\n"})
    sc.git("checkout", "-q", "-b", "side")
    sc.write("c.py", "c = 'side'\n")
    sc.commit_all("side adds c")
    sc.write("a.py", "a = 'side'\n")
    sc.write("b.py", "b = 'side'\n")
    sc.commit_all("side changes a and b", f"--author={PICKED_AUTHOR}")
    sc.git("checkout", "-q", "feature/x")
    sc.write("a.py", "a = 'feature'\n")
    sc.commit_all("feature changes a")
    sc.git_raw("cherry-pick", "side")
    case.assertTrue(sc.git_file("CHERRY_PICK_HEAD").is_file(), "fixture: no cherry-pick in progress")
    sc.write("a.py", "a = 'resolved'\n")
    sc.git("add", "a.py")
    return sc


def _stopped_revert(case: unittest.TestCase) -> OperationScenario:
    """Revert a commit that changed a.py and b.py; a later edit of a.py makes a.py conflict."""
    sc = OperationScenario(case)
    sc.seed_and_commit({"a.py": "a = 1\n", "b.py": "b = 1\n"})
    sc.write("a.py", "a = 2\n")
    sc.write("b.py", "b = 2\n")
    target = sc.commit_all("change a and b")
    sc.write("a.py", "a = 3\n")
    sc.commit_all("change a again")
    sc.git_raw("revert", "--no-edit", target)
    case.assertTrue(sc.git_file("REVERT_HEAD").is_file(), "fixture: no revert in progress")
    sc.write("a.py", "a = 'resolved'\n")
    sc.git("add", "a.py")
    return sc


class TestCherryPick(unittest.TestCase):
    def _discrimination(self):
        """Naming a.py only: refused, b.py missing (and not c.py)."""
        answer = _stopped_cherry_pick(self).run_step(["a.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_operation_paths_missing", answer)
        self.assertEqual(answer.get("operation"), "cherry-pick", answer)
        self.assertEqual(answer.get("missing_paths"), ["b.py"], answer)
        self.assertIn("cherry-pick", (answer["reason"] or "").lower(), answer)

    def _failure(self):
        """The refusal records nothing and leaves the cherry-pick on the same commit."""
        sc = _stopped_cherry_pick(self)
        head, picked = sc.head(), sc.rev("CHERRY_PICK_HEAD")
        answer = sc.run_step(["a.py"])
        self.assertEqual(sc.head(), head, answer)
        self.assertEqual(sc.rev("CHERRY_PICK_HEAD"), picked, answer)

    def _reachability(self):
        """The corrected second CLI call concludes the pick with one parent and the picked author."""
        sc = _stopped_cherry_pick(self)
        previous = sc.head()
        first = sc.run_step(["a.py"])
        self.assertEqual(first["status"], "refused", first)

        answer = sc.run_step(["a.py", "b.py"])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sc.parents(), [previous])
        self.assertEqual(sc.committed_text("a.py"), "a = 'resolved'\n")
        self.assertEqual(sc.committed_text("b.py"), "b = 'side'\n")
        self.assertFalse(sc.git_file("CHERRY_PICK_HEAD").exists())
        self.assertEqual(sc.git("log", "-1", "--format=%an <%ae>").strip(), PICKED_AUTHOR)
        self.assertEqual(answer.get("operation"), "cherry-pick", answer)

    def test_cherry_pick_is_refused_until_every_picked_file_is_named(self):
        # covers: BO-4500a-6-i
        # angle: discrimination
        # angle: failure
        # angle: reachability
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._failure()
        self._reachability()


class TestRevert(unittest.TestCase):
    def _discrimination(self):
        """Naming a.py only during a revert: refused, b.py missing."""
        answer = _stopped_revert(self).run_step(["a.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_operation_paths_missing", answer)
        self.assertEqual(answer.get("operation"), "revert", answer)
        self.assertEqual(answer.get("missing_paths"), ["b.py"], answer)
        self.assertIn("revert", (answer["reason"] or "").lower(), answer)

    def _failure(self):
        """The refusal records nothing and leaves the revert on the same commit."""
        sc = _stopped_revert(self)
        head, reverted = sc.head(), sc.rev("REVERT_HEAD")
        answer = sc.run_step(["a.py"])
        self.assertEqual(sc.head(), head, answer)
        self.assertEqual(sc.rev("REVERT_HEAD"), reverted, answer)

    def _criterion(self):
        """Naming both files concludes the revert with one parent."""
        sc = _stopped_revert(self)
        previous = sc.head()

        answer = sc.run_step(["a.py", "b.py"])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sc.parents(), [previous])
        self.assertEqual(sc.committed_text("a.py"), "a = 'resolved'\n")
        self.assertEqual(sc.committed_text("b.py"), "b = 1\n")
        self.assertFalse(sc.git_file("REVERT_HEAD").exists())
        self.assertEqual(answer.get("operation"), "revert", answer)

    def test_revert_is_refused_until_every_reverted_file_is_named(self):
        # covers: BO-4500a-6-i
        # angle: discrimination
        # angle: failure
        # angle: criterion
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._failure()
        self._criterion()


if __name__ == "__main__":
    unittest.main()
