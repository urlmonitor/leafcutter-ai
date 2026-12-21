"""
MODULE: unit_tests/build_orchestration/test_commit_step_staged_deletion.py
GOAL: A deletion staged with `git rm` commits like any other named path; unstaged
      deletions and paths that never existed behave as before.
BUSINESS CONTEXT: DIAGraph 2026-12-14 -- an agent deleted four files with `git rm`,
      named them, and the shared commit step answered policy_path_not_found because
      it read "tracked" from the index, where a `git rm`'d path no longer is.

Every test runs the real script on a scratch repository and reads the result back
from git.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _commit_step_support import StepScenario  # noqa: E402


def _scenario(case: unittest.TestCase) -> StepScenario:
    sc = StepScenario(case)
    sc.seed_and_commit({"a.py": "a\n", "gone.py": "gone\n", "gone2.py": "gone2\n"})
    return sc


class TestStagedDeletion(unittest.TestCase):
    def test_git_rm_deletion_commits_as_a_deletion(self):
        """git rm gone.py, then name it -> committed, HEAD records D gone.py."""
        sc = _scenario(self)
        sc.git("rm", "-q", "--", "gone.py")
        answer = sc.run_step(["gone.py"])
        self.assertEqual(answer.get("status"), "committed", answer)
        self.assertEqual(answer.get("paths"), ["gone.py"])
        self.assertEqual(sc.head_name_status(), ["D\tgone.py"])

    def test_two_git_rm_deletions_commit_together_and_leave_others_alone(self):
        """Two staged deletions are both committed; an unnamed edit stays dirty."""
        sc = _scenario(self)
        sc.write("a.py", "a changed\n")
        sc.git("rm", "-q", "--", "gone.py", "gone2.py")
        answer = sc.run_step(["gone.py", "gone2.py"])
        self.assertEqual(answer.get("status"), "committed", answer)
        self.assertEqual(sc.head_name_status(), ["D\tgone.py", "D\tgone2.py"])
        self.assertEqual(sc.porcelain().get("a.py"), " M")

    def test_unstaged_deletion_still_commits(self):
        """Unchanged behaviour: file gone from disk, path named."""
        sc = _scenario(self)
        os.remove(sc.repo / "gone.py")
        answer = sc.run_step(["gone.py"])
        self.assertEqual(answer.get("status"), "committed", answer)
        self.assertEqual(sc.head_name_status(), ["D\tgone.py"])

    def test_never_existed_path_is_still_refused_after_a_git_rm(self):
        """Unchanged behaviour: a path git never knew stays policy_path_not_found."""
        sc = _scenario(self)
        sc.git("rm", "-q", "--", "gone.py")
        head = sc.head()
        answer = sc.run_step(["gone.py", "never-existed.py"])
        self.assertEqual(answer.get("status"), "refused", answer)
        self.assertEqual(answer.get("reason_code"), "policy_path_not_found")
        self.assertIn("never-existed.py", answer.get("reason") or "")
        self.assertEqual(sc.head(), head)

    def test_path_deleted_in_an_earlier_commit_is_still_refused(self):
        """A path absent from index, HEAD and disk is not found, not nothing_to_commit."""
        sc = _scenario(self)
        sc.git("rm", "-q", "--", "gone.py")
        sc.git("commit", "-q", "-m", "remove gone.py")
        answer = sc.run_step(["gone.py"])
        self.assertEqual(answer.get("status"), "refused", answer)
        self.assertEqual(answer.get("reason_code"), "policy_path_not_found")


if __name__ == "__main__":
    unittest.main()
