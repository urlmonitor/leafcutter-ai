"""
MODULE: unit_tests/build_orchestration/test_bo_4300c_2_i.py
AC: BO-4300c-2-i -- "An expected 'not a repository' probe adds no error line to the maker's output".
GOAL: Prove, on the DEPLOYED maker run as a separate process against real temporary repositories,
    that a project whose parent folder is not a git repository (the dev layout, DIAGraph's own
    shape) gets its answer with no `fatal: not a git repository` line on stderr, on ensure and on
    locate, while stdout still holds exactly the one JSON answer.
BUSINESS CONTEXT: 2026-12-09, DIAGraph consumer: the shell executor relays stdout and stderr
    merged, so every maker call carried a `fatal: not a git repository (or any of the parent
    directories): .git` line from layout_for()'s probe of the project's parent. The line is the
    expected answer of that probe ("no repository here" -> layout 'dev'), not an error; relaying it
    made a successful maker answer look broken and helped /build-feature refuse it.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from unit_tests.build_orchestration._workspace_maker_fixtures import make_project, run_maker

NOT_A_REPO = "not a git repository"


class ExpectedNotARepoProbeIsSilent(unittest.TestCase):
    """BO-4300c-2-i: the maker's own expected probe failures never reach its stderr."""

    def _assert_clean(self, done: dict, verb: str) -> None:
        self.assertEqual(done["answer"]["status"], "ok", done["stdout"] + done["stderr"])
        self.assertEqual(done["answer"]["layout"], "dev", "the probe must still report the dev layout")
        self.assertEqual(done["stdout"].strip().count("\n"), 0, f"{verb}: stdout must be one JSON line")
        self.assertNotIn(NOT_A_REPO, done["stderr"],
                         f"{verb}: the expected not-a-repository probe of the project's parent leaked to stderr")

    def test_ensure_and_locate_in_dev_layout_emit_no_not_a_repository_line(self):
        # covers: BO-4300c-2-i
        with tempfile.TemporaryDirectory(prefix="bo4300c2i-") as tmp:
            project = make_project(Path(tmp), layout="dev")["project"]
            ensured = run_maker(["ensure", "--kind", "scratch", "--slug", "bo4300c2i"], cwd=project)
            self._assert_clean(ensured, "ensure")
            located = run_maker(["locate", "--kind", "scratch", "--slug", "bo4300c2i"], cwd=project)
            self._assert_clean(located, "locate")


if __name__ == "__main__":
    unittest.main()
