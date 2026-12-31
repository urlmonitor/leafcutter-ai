"""
MODULE: unit_tests/scripts/commit_during_operation/test_bo4500a_6_iv_checks_during_merge.py
GOAL: BO-4500a-6-iv -- a check that fails or changes files during a merge neither
      ends the merge nor costs the commit its second parent. The checks are real
      git pre-commit hooks.
"""

from __future__ import annotations

import unittest

from unit_tests.scripts.commit_during_operation._bo4500a6_support import OperationScenario, clean_merge, install_checks

NAMES = ["new.py", "shared.py"]


def _merge(case: unittest.TestCase) -> OperationScenario:
    def change(sc: OperationScenario) -> None:
        sc.write("new.py", "new = 1\n")
        sc.write("shared.py", "shared = 2\n")

    return clean_merge(case, {"shared.py": "shared = 1\n", "docs/INDEX.md": "index\n"}, change)


def _judging_check(sc: OperationScenario) -> None:
    flag = sc.scratch / "fail.flag"
    flag.write_text("", encoding="utf-8")
    install_checks(sc, 'if [ -f "$S/fail.flag" ]; then report judge Failed; echo "new.py: no"; exit 1; fi\nexit 0\n')


def _stray_staging_call(case: unittest.TestCase):
    sc = _merge(case)
    install_checks(sc, "echo regenerated > docs/INDEX.md\ngit add docs/INDEX.md\nexit 0\n")
    return sc, sc.run_step(NAMES)


class TestFailedCheckAndRetry(unittest.TestCase):
    def _failure(self):
        """A judging failure records nothing and leaves the merge and its staged entries."""
        sc = _merge(self)
        _judging_check(sc)
        head, merge_head, staged = sc.head(), sc.rev("MERGE_HEAD"), sc.lines_for(*NAMES)

        answer = sc.run_step(NAMES)

        self.assertEqual(answer["status"], "hook_failed", answer)
        self.assertEqual(sc.head(), head, answer)
        self.assertEqual(sc.rev("MERGE_HEAD"), merge_head, answer)
        self.assertEqual(sc.lines_for(*NAMES), staged, answer)
        self.assertEqual(answer.get("operation"), "merge", answer)

    def _criterion(self):
        """With the cause corrected, the same call records a two-parent merge commit."""
        sc = _merge(self)
        _judging_check(sc)
        previous, incoming = sc.head(), sc.rev("main")
        first = sc.run_step(NAMES)
        self.assertEqual(first["status"], "hook_failed", first)
        (sc.scratch / "fail.flag").unlink()

        answer = sc.run_step(NAMES)

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sc.parents(), [previous, incoming])
        head, theirs = sc.tree(), sc.tree("main")
        self.assertEqual([head[n] for n in NAMES], [theirs[n] for n in NAMES])
        self.assertEqual(answer.get("operation"), "merge", answer)

    def test_failed_check_keeps_the_merge_and_the_retry_completes_it(self):
        # covers: BO-4500a-6-iv
        # angle: failure
        # angle: criterion
        """Every angle of this rule, each on its own scratch repository."""
        self._failure()
        self._criterion()


class TestFixingCheckRerun(unittest.TestCase):
    def test_fixing_check_rerun_records_one_two_parent_merge_commit(self):
        # covers: BO-4500a-6-iv
        # angle: criterion
        """A check that rewrites new.py once leaves exactly one new commit with two parents."""
        sc = _merge(self)
        install_checks(sc, 'if [ "$n" = 1 ]; then echo "new = 9" > new.py; report fixer Failed; exit 1; fi\nexit 0\n')
        previous, incoming = sc.head(), sc.rev("main")

        answer = sc.run_step(NAMES)

        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(sc.git("rev-list", "--count", "--first-parent", f"{previous}..HEAD").strip(), "1")
        self.assertEqual(sc.parents(), [previous, incoming])
        self.assertEqual(sc.committed_text("new.py").strip(), "new = 9")
        self.assertEqual(sc.tree()["shared.py"], sc.tree("main")["shared.py"])
        self.assertEqual(answer.get("operation"), "merge", answer)


class TestStrayDropped(unittest.TestCase):
    def _reachability(self):
        """The caller learns through the real CLI about the file a check staged."""
        _sc, answer = _stray_staging_call(self)
        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(answer["unlisted_changes"], ["docs/INDEX.md"], answer)

    def _discrimination(self):
        """The rewritten commit keeps both parents, main's files, and the branch's INDEX.md."""
        sc, answer = _stray_staging_call(self)
        self.assertEqual(len(sc.parents()), 2, answer)
        head, theirs = sc.tree(), sc.tree("main")
        self.assertEqual([head[n] for n in NAMES], [theirs[n] for n in NAMES], answer)
        self.assertEqual(head["docs/INDEX.md"], sc.tree("HEAD^1")["docs/INDEX.md"], answer)

    def test_file_staged_by_a_check_is_dropped_from_the_merge_commit(self):
        # covers: BO-4500a-6-iv
        # angle: reachability
        # angle: discrimination
        """Every angle of this rule, each on its own scratch repository."""
        self._reachability()
        self._discrimination()


if __name__ == "__main__":
    unittest.main()
