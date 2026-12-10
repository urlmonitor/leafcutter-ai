"""
MODULE: unit_tests/build_orchestration/test_bo4500a_5_xi_commit_in_workspace.py
GOAL: BO-4500a-5-xi -- the shared commit step (templates/scripts/commit_changes.py) commits in
      the workspace a build route names, from whatever directory its shell started in, and
      runs the project's checks with that workspace's .venv interpreter.
BUSINESS CONTEXT: DIAGraph run wf_54e92369-bf9, ticket 03_TICKET-20261201-EXP-200a-1. The
      commit agent's shell started in the main checkout, so the step committed there and was
      refused policy_protected_branch; once moved into the worktree, a project check declared
      `entry: python ...` ran under the system interpreter, lacked the project's packages and
      failed "input unreadable" on a tree it passes. Both stops were the build route's own.
Every test runs the REAL step as a subprocess against REAL scratch git repositories.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "templates" / "scripts"))

from unit_tests.build_orchestration._commit_step_support import StepScenario  # noqa: E402
from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout  # noqa: E402


def _main_checkout_with_worktree(case: unittest.TestCase) -> tuple[StepScenario, Path]:
    """A repo on main (protected) plus a linked worktree on feature/x where a.py changed."""
    sc = StepScenario(case, branch="main")
    sc.seed_and_commit({"a.py": "x = 1\n"})
    worktree = sc.parent / "wt"
    link_checkout(sc.repo, ["-q", "-b", "feature/x", str(worktree)])
    (worktree / "a.py").write_text("x = 2\n", encoding="utf-8")
    return sc, worktree


class TestWorkspaceIsNamed(unittest.TestCase):
    def test_step_started_in_main_checkout_commits_in_the_named_workspace(self):
        # covers: BO-4500a-5-xi
        # angle: criterion
        # must_catch: the step commits in its current directory although --workspace names the worktree
        """cwd = main checkout, --workspace = the worktree: the worktree branch gets the commit, main is untouched."""
        sc, worktree = _main_checkout_with_worktree(self)
        main_before = sc.head()
        control = sc.run_step(["a.py"])  # the evidence run: no workspace named
        self.assertEqual(control["status"], "refused", control)
        self.assertEqual(control["reason_code"], "policy_protected_branch", control)

        answer = sc.run_step(["a.py"], extra=["--workspace", str(worktree)])
        self.assertEqual(answer["status"], "committed", answer)
        self.assertEqual(answer["paths"], ["a.py"], answer)
        self.assertEqual(sc.head(), main_before, "main must not move")
        tip = sc.git("rev-parse", "feature/x").strip()
        self.assertEqual(answer["sha"], tip)
        self.assertEqual(sc.git("show", "feature/x:a.py"), "x = 2\n")

    def test_missing_workspace_is_refused_before_anything_runs(self):
        # covers: BO-4500a-5-xi
        # angle: failure
        """A --workspace that is not a directory is refused by name; nothing is committed."""
        sc, _ = _main_checkout_with_worktree(self)
        before = sc.head()
        answer = sc.run_step(["a.py"], extra=["--workspace", str(sc.parent / "absent")])
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "policy_path_not_found", answer)
        self.assertIn("absent", answer["reason"])
        self.assertEqual(sc.head(), before)


@unittest.skipIf(os.name == "nt", "the stub interpreter is a POSIX shell script")
class TestChecksUseTheWorkspaceVenv(unittest.TestCase):
    def test_python_check_runs_under_the_workspace_venv(self):
        # covers: BO-4500a-5-xi
        # angle: criterion
        # must_catch: checks run with the caller's PATH, so `python` is the system interpreter
        """A check that runs `python` gets the workspace's .venv interpreter, not the system one."""
        sc = StepScenario(self)
        sc.seed_and_commit({"a.py": "x = 1\n", ".gitignore": ".venv/\n"})
        stub = sc.repo / ".venv" / "bin" / "python"
        stub.parent.mkdir(parents=True)
        stub.write_text("#!/bin/sh\necho venv-python\n", encoding="utf-8")
        stub.chmod(0o755)
        sc.install_hook('out=$(python 2>/dev/null)\n[ "$out" = "venv-python" ] || { echo "project-check...Failed"; echo "ran under system python"; exit 1; }\nexit 0\n')
        sc.write("a.py", "x = 2\n")
        answer = sc.run_step(["a.py"])
        self.assertEqual(answer["status"], "committed", answer)

    def test_without_a_venv_the_environment_is_unchanged(self):
        # covers: BO-4500a-5-xi
        # angle: discrimination
        """No .venv in the workspace: PATH and VIRTUAL_ENV are left exactly as given."""
        import commit_changes

        sc = StepScenario(self)
        env = {"PATH": "/usr/bin", "OTHER": "1"}
        self.assertEqual(commit_changes.with_project_interpreter(env, sc.repo), env)
        (sc.repo / ".venv" / "bin").mkdir(parents=True)
        (sc.repo / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
        out = commit_changes.with_project_interpreter(env, sc.repo)
        self.assertEqual(out["PATH"].split(os.pathsep)[0], str(sc.repo / ".venv" / "bin"))
        self.assertEqual(out["VIRTUAL_ENV"], str(sc.repo / ".venv"))
        self.assertEqual(env["PATH"], "/usr/bin", "the caller's dict must not be mutated")


if __name__ == "__main__":
    unittest.main()
