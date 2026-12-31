"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_v_workspace_operation.py
GOAL: BO-4500a-6-v -- the step looks at the operation in the workspace it commits
      in, and refuses when it cannot tell what that operation brought in. Real
      linked worktrees of one scratch repository.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout
from unit_tests.scripts.commit_during_operation._bo4500a6_support import OperationScenario, install_checks, run_count

NO_SUCH_COMMIT = "0123456789abcdef0123456789abcdef01234567"


def _two_workspaces(case: unittest.TestCase) -> tuple[OperationScenario, Path, Path]:
    """Main checkout on main; W1 (feature/x) holds a merge of main; W2 (feature/y) has a.py, b.py changed."""
    sc = OperationScenario(case)
    sc.git("checkout", "-q", "-b", "main")
    sc.seed_and_commit({"a.py": "a = 1\n", "b.py": "b = 1\n", "shared.py": "shared = 1\n"})
    sc.git("branch", "-f", "feature/x")
    sc.git("branch", "feature/y")
    sc.write("new.py", "new = 1\n")
    sc.write("shared.py", "shared = 2\n")
    sc.commit_all("main moves on")
    w1, w2 = sc.parent / "w1", sc.parent / "w2"
    link_checkout(sc.repo, ["-q", str(w1), "feature/x"])
    link_checkout(sc.repo, ["-q", str(w2), "feature/y"])
    sc.git_raw("merge", "--no-commit", "--no-ff", "main", cwd=w1)
    case.assertTrue(sc.git_file("MERGE_HEAD", cwd=w1).is_file(), "fixture: no merge in W1")
    (w2 / "a.py").write_text("a = 2\n", encoding="utf-8")
    (w2 / "b.py").write_text("b = 2\n", encoding="utf-8")
    return sc, w1, w2


def _call_from(sc: OperationScenario, cwd: Path, names: list[str], extra: list[str] | None = None) -> dict:
    main_checkout, sc.repo = sc.repo, cwd
    try:
        return sc.run_step(names, extra=extra)
    finally:
        sc.repo = main_checkout


def _unreadable_call(case: unittest.TestCase):
    sc, w1, _w2 = _two_workspaces(case)
    sc.git_file("MERGE_HEAD", cwd=w1).write_text(NO_SUCH_COMMIT + "\n", encoding="utf-8")
    install_checks(sc, "exit 0\n")
    head = sc.rev("HEAD", cwd=w1)
    return sc, w1, head, _call_from(sc, w1, ["new.py", "shared.py"])


class TestWorkspace(unittest.TestCase):
    def _reachability(self):
        """A merge in a sibling workspace neither blocks nor is ended by a commit in W2."""
        sc, w1, w2 = _two_workspaces(self)
        merge_head = sc.rev("MERGE_HEAD", cwd=w1)

        answer = _call_from(sc, w2, ["a.py"])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(len(sc.git("rev-list", "--parents", "-n", "1", "feature/y").split()) - 1, 1)
        self.assertEqual(answer.get("missing_paths"), [], answer)
        self.assertEqual(sc.rev("MERGE_HEAD", cwd=w1), merge_head, answer)

    def _discrimination(self):
        """Shell in W2, --workspace W1: W1's merge is the one judged."""
        sc, w1, w2 = _two_workspaces(self)
        answer = _call_from(sc, w2, ["new.py"], extra=["--workspace", str(w1)])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertEqual(answer.get("missing_paths"), ["shared.py"], answer)
        self.assertIn("merge", (answer["reason"] or "").lower(), answer)

    def test_operation_is_read_from_the_workspace_committed_in(self):
        # covers: BO-4500a-6-v
        # angle: reachability
        # angle: discrimination
        """Every angle of this rule, each on its own scratch repository."""
        self._reachability()
        self._discrimination()


class TestUnreadable(unittest.TestCase):
    def _discrimination(self):
        """An operation that cannot be read is refused, never treated as no operation."""
        _sc, _w1, _head, answer = _unreadable_call(self)
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "step_operation_unreadable", answer)
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertEqual(answer.get("missing_paths"), [], answer)
        reason = (answer["reason"] or "").lower()
        self.assertIn("merge", reason, answer)
        self.assertIn("determin", reason, answer)
        self.assertTrue(
            any(mark in reason for mark in ("fatal:", "error:", NO_SUCH_COMMIT, "not something")),
            f"the reason does not quote git's error text: {answer}",
        )

    def _failure(self):
        """Nothing is recorded, no check ran, and MERGE_HEAD is left for a person to repair."""
        sc, w1, head, answer = _unreadable_call(self)
        self.assertEqual(sc.rev("HEAD", cwd=w1), head, answer)
        self.assertEqual(sc.git_file("MERGE_HEAD", cwd=w1).read_text(encoding="utf-8").strip(), NO_SUCH_COMMIT)
        self.assertEqual(run_count(sc), 0, f"a check ran: {answer}")

    def test_unreadable_incoming_commit_is_refused_not_ignored(self):
        # covers: BO-4500a-6-v
        # angle: discrimination
        # angle: failure
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._failure()


if __name__ == "__main__":
    unittest.main()
