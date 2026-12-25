"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_operation_commit.py
GOAL: BO-4500a-6 -- a commit made while a merge is in progress holds everything the
      merge brought in, or is refused naming what is missing.

Every test runs the REAL step (templates/scripts/commit_changes.py) as a subprocess
against a REAL scratch repository with a REAL merge in progress. Where one designed
test name carries several angles, one test runs a helper per angle, because the
wrong-version runs need each name to resolve to exactly one test.
"""

from __future__ import annotations

import unittest

from unit_tests.scripts.commit_during_operation._bo4500a6_support import (
    OperationScenario,
    install_checks,
    merge_of_main,
    run_count,
)


def _partial_call(case: unittest.TestCase):
    """The incident: the merge is resolved and the caller names only both.py."""
    sc = merge_of_main(case)
    install_checks(sc, "exit 0\n")
    before = {
        "head": sc.head(),
        "merge_head": sc.rev("MERGE_HEAD"),
        "index": sc.index_lines(),
        "files": sc.work_files(),
    }
    return sc, before, sc.run_step(["both.py"])


class TestMergePartialList(unittest.TestCase):
    def _discrimination(self):
        """A partial list during a merge is refused with a reason naming the merge."""
        _sc, _before, answer = _partial_call(self)
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_operation_paths_missing", answer)
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertIn("merge", (answer["reason"] or "").lower(), answer)

    def _criterion(self):
        """missing_paths is exactly new.py and shared.py."""
        _sc, _before, answer = _partial_call(self)
        self.assertEqual(answer.get("missing_paths"), ["new.py", "shared.py"], answer)

    def _reachability(self):
        """Through the real CLI: no commit is recorded and the counting check ran zero times."""
        sc, before, answer = _partial_call(self)
        self.assertEqual(sc.head(), before["head"], answer)
        self.assertEqual(run_count(sc), 0, f"a check ran before the refusal: {answer}")

    def _failure(self):
        """MERGE_HEAD, every index entry and every work-tree byte are as before the call."""
        sc, before, answer = _partial_call(self)
        self.assertEqual(sc.rev("MERGE_HEAD"), before["merge_head"], answer)
        self.assertEqual(sc.index_lines(), before["index"], answer)
        self.assertEqual(sc.work_files(), before["files"], answer)

    def test_merge_partial_list_is_refused_and_merge_is_untouched(self):
        # covers: BO-4500a-6
        # angle: discrimination
        # angle: criterion
        # angle: reachability
        # angle: failure
        """Every angle of this rule, each on its own scratch repository."""
        self._discrimination()
        self._criterion()
        self._reachability()
        self._failure()


class TestMergeCompleteList(unittest.TestCase):
    def test_merge_complete_list_records_a_real_merge_commit(self):
        # covers: BO-4500a-6
        # angle: criterion
        """Naming all three records a two-parent merge commit and ends the merge."""
        sc = merge_of_main(self)
        install_checks(sc, "exit 0\n")
        previous, incoming = sc.head(), sc.rev("main")

        answer = sc.run_step(["both.py", "new.py", "shared.py"])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sorted(answer["paths"]), ["both.py", "new.py", "shared.py"], answer)
        self.assertEqual(sc.parents(), [previous, incoming])
        head, theirs = sc.tree(), sc.tree("main")
        self.assertEqual(head["new.py"], theirs["new.py"])
        self.assertEqual(head["shared.py"], theirs["shared.py"])
        self.assertEqual(sc.committed_text("both.py"), "both = 'resolved'\n")
        self.assertFalse(sc.git_file("MERGE_HEAD").exists(), "the merge is still in progress")
        self.assertEqual(answer.get("operation"), "merge", answer)
        self.assertEqual(answer.get("missing_paths"), [], answer)


class TestMergeModesAndBytes(unittest.TestCase):
    def test_merge_keeps_modes_and_bytes_the_work_tree_cannot_show(self):
        # covers: BO-4500a-6
        # angle: discrimination
        """Named brought-in files are committed with the mode and blob the merge staged."""
        sc = OperationScenario(self)
        sc.git("config", "core.filemode", "false")
        sc.start_main({"tool.sh": "echo one\n"})
        sc.git("checkout", "-q", "main")
        sc.write("tool.sh", "echo two\n")
        sc.write("new.sh", "echo new\n")
        (sc.repo / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
        sc.git("add", "-A")
        sc.git("update-index", "--chmod=+x", "tool.sh", "new.sh")
        sc.git("commit", "-q", "-m", "main moves on")
        sc.git("checkout", "-q", "feature/x")
        sc.merge_main()
        names = ["crlf.txt", "new.sh", "tool.sh"]
        staged = {r.split("\t", 1)[1]: r.split()[:2] for r in sc.lines_for(*names)}
        self.assertEqual([staged["new.sh"][0], staged["tool.sh"][0]], ["100755", "100755"], "fixture")
        sc.git("config", "core.autocrlf", "true")

        answer = sc.run_step(names)

        self.assertEqual(answer["status"], "committed", answer)
        head = sc.tree()
        for name in names:
            self.assertEqual(head[name].split(), staged[name], f"{name}: mode or blob changed")


class TestMergeExtraFile(unittest.TestCase):
    def test_merge_accepts_an_extra_edited_file(self):
        # covers: BO-4500a-6
        # angle: criterion
        """A file main did not change may be named too; the merge commit holds all four."""
        sc = merge_of_main(self)
        sc.write("notes.md", "notes edited by the caller\n")
        names = ["both.py", "new.py", "notes.md", "shared.py"]

        answer = sc.run_step(names)

        self.assertEqual(answer["status"], "committed", answer)
        changed = sc.git("diff", "--name-only", "HEAD^1", "HEAD").split()
        self.assertEqual(sorted(changed), names, answer)
        self.assertEqual(len(sc.parents()), 2, answer)
        self.assertEqual(answer.get("operation"), "merge", answer)


class TestOrdinaryCommit(unittest.TestCase):
    def test_ordinary_commit_is_not_held_to_any_operation(self):
        # covers: BO-4500a-6
        # angle: criterion
        """With no operation in progress only the named file is committed and nothing is missing."""
        sc = OperationScenario(self)
        sc.seed_and_commit({"a.py": "a = 1\n", "b.py": "b = 1\n"})
        sc.write("a.py", "a = 2\n")
        sc.write("b.py", "b = 2\n")

        answer = sc.run_step(["a.py"])

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(answer["paths"], ["a.py"], answer)
        self.assertEqual(answer.get("missing_paths"), [], answer)
        self.assertIn("operation", answer)
        self.assertIsNone(answer["operation"], answer)
        self.assertEqual(sc.porcelain().get("b.py"), " M")


if __name__ == "__main__":
    unittest.main()
