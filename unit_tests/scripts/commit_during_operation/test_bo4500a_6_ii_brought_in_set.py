"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_ii_brought_in_set.py
GOAL: BO-4500a-6-ii -- deleted, renamed and set-aside files count as brought in,
      and work staged by somebody else does not. Real step, real merge.
"""

from __future__ import annotations

import unittest

from unit_tests.scripts.commit_during_operation._bo4500a6_support import OperationScenario, clean_merge

LINES = "".join(f"value_{i} = {i}\n" for i in range(20))
NON_ASCII = "n\u00e9w file.py"


def _delete_and_rename(case: unittest.TestCase) -> OperationScenario:
    def change(sc: OperationScenario) -> None:
        sc.git("rm", "-q", "old.py")
        sc.git("mv", "before.py", "after.py")

    return clean_merge(case, {"old.py": "old = 1\n", "before.py": LINES}, change)


def _put_back(case: unittest.TestCase) -> OperationScenario:
    def change(sc: OperationScenario) -> None:
        sc.write("shared.py", "shared = 2\n")
        sc.write("new.py", "new = 1\n")

    sc = clean_merge(case, {"shared.py": "shared = 1\n"}, change)
    sc.git("checkout", "HEAD", "--", "shared.py")
    return sc


def _foreign_staged(case: unittest.TestCase) -> OperationScenario:
    sc = clean_merge(case, {"base.py": "base = 1\n"}, lambda s: s.write("new.py", "new = 1\n"))
    sc.write("tickets/t.md", "another caller's work\n")
    sc.git("add", "tickets/t.md")
    return sc


class TestDeletedAndRenamed(unittest.TestCase):
    def _discrimination(self):
        """Naming only after.py: before.py and old.py are both reported missing."""
        answer = _delete_and_rename(self).run_step(["after.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer.get("missing_paths"), ["before.py", "old.py"], answer)

    def _criterion(self):
        """Naming all three records the deletion and the rename."""
        sc = _delete_and_rename(self)
        answer = sc.run_step(["after.py", "before.py", "old.py"])
        self.assertEqual(answer["status"], "committed", answer)
        head = sc.tree()
        self.assertIn("after.py", head)
        self.assertNotIn("before.py", head)
        self.assertNotIn("old.py", head)
        self.assertEqual(answer.get("operation"), "merge", answer)

    def test_merge_deleted_and_renamed_files_must_be_named(self):
        # covers: BO-4500a-6-ii
        # angle: discrimination
        # angle: criterion
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._criterion()


class TestPutBack(unittest.TestCase):
    def _discrimination(self):
        """shared.py no longer shows as changed, but the merge brought it in."""
        answer = _put_back(self).run_step(["new.py"])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer.get("missing_paths"), ["shared.py"], answer)

    def _reachability(self):
        """Naming it keeps the branch's own version and still records both parents."""
        sc = _put_back(self)
        previous, incoming = sc.head(), sc.rev("main")
        answer = sc.run_step(["new.py", "shared.py"])
        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sc.parents(), [previous, incoming])
        self.assertEqual(sc.tree()["shared.py"], sc.tree("HEAD^1")["shared.py"])
        self.assertEqual(answer["paths"], ["new.py"], answer)
        self.assertEqual(answer.get("operation"), "merge", answer)

    def test_file_put_back_to_the_branch_version_is_still_missing(self):
        # covers: BO-4500a-6-ii
        # angle: discrimination
        # angle: reachability
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._reachability()


class TestForeignStaged(unittest.TestCase):
    def _criterion(self):
        """Another caller's staged file is neither committed nor reported missing."""
        sc = _foreign_staged(self)
        answer = sc.run_step(["new.py"])
        self.assertEqual(answer["status"], "committed", answer)
        self.assertNotIn("tickets/t.md", sc.tree())
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertEqual(answer.get("missing_paths"), [], answer)

    def _seam(self):
        """The other caller's index entry is the same before and after the call."""
        sc = _foreign_staged(self)
        before = sc.lines_for("tickets/t.md")
        self.assertEqual(len(before), 1, "fixture: tickets/t.md is not staged")
        answer = sc.run_step(["new.py"])
        self.assertEqual(sc.lines_for("tickets/t.md"), before, answer)
        self.assertEqual(answer.get("operation"), "merge", answer)

    def test_work_staged_by_another_caller_is_not_brought_in(self):
        # covers: BO-4500a-6-ii
        # angle: criterion
        # angle: seam
        """Every angle of this rule, each on its own scratch repository."""
        self._criterion()
        self._seam()


class TestNewFileDeletedOnPurpose(unittest.TestCase):
    def test_new_file_from_main_deleted_on_purpose_can_be_named(self):
        # covers: BO-4500a-6-ii
        # angle: boundary
        """A brought-in file that is in neither HEAD nor the work tree is reported and accepted."""
        def change(sc: OperationScenario) -> None:
            sc.write(NON_ASCII, "new = 1\n")
            sc.write("other.py", "other = 1\n")

        sc = clean_merge(self, {"base.py": "base = 1\n"}, change)
        sc.git("rm", "-q", "-f", NON_ASCII)

        first = sc.run_step(["other.py"])
        self.assertEqual(first["status"], "refused", first)
        self.assertEqual(first.get("missing_paths"), [NON_ASCII], first)

        answer = sc.run_step(["other.py", first["missing_paths"][0]])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(len(sc.parents()), 2, answer)
        self.assertIn("other.py", sc.tree())
        self.assertNotIn(NON_ASCII, sc.tree())


if __name__ == "__main__":
    unittest.main()
