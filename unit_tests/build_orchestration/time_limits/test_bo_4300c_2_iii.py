"""
MODULE: unit_tests/build_orchestration/time_limits/test_bo_4300c_2_iii.py
AC: BO-4300c-2-iii -- A step cut by its time limit is named in the answer, with the limit and what to do.

Runs the DEPLOYED maker as its own process against real temporary repositories; only its time limits are
controlled (see _limited_maker.py). No test waits for a real limit.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from unit_tests.build_orchestration._workspace_maker_fixtures import run_maker  # noqa: E402  (fixtures first)
from unit_tests.build_orchestration._workspace_maker_builders import _isolated_git_env  # noqa: E402
from unit_tests.build_orchestration.test_bo_4300c_1 import (  # noqa: E402
    FAIL_LINE, MakerTestCase, build_project, failing_build_source, force_rmtree, git_out,
)
from unit_tests.build_orchestration._bo_4300a_1_ii_fixtures import TICKET_REL, push_ticket_to_hub  # noqa: E402
from unit_tests.build_orchestration.time_limits._limited_maker import LimitedMaker  # noqa: E402

ADVICE = "Trying again when the machine is less busy can help."
BUILD = {"has": ["scripts/build.py"]}
FETCH = {"has": ["git", "fetch"]}
INSTALL_FAILED = "The install build failed inside the new workspace; it is not ready."
FETCH_FAILED = "Could not fetch from the hub; check that it is reachable."
SLOW_BUILD = "import time\ntime.sleep(120)\n"


class LimitCase(MakerTestCase):
    """A project, and the deployed maker with chosen steps cut."""

    def setUp(self):
        super().setUp()
        self.maker = LimitedMaker(self.tmp)

    def ask(self, fx, *args: str) -> dict:
        """Run the maker in the project; return run_maker's result."""
        return run_maker(list(args), cwd=fx["project"], maker_path=self.maker.path, env=_isolated_git_env(), timeout=240)

    def ensure(self, fx, *more: str) -> dict:
        """Ask for the workspace feature/alpha."""
        return self.ask(fx, "ensure", "--kind", "feature", "--slug", "alpha", *more)

    def assert_names_limit(self, answer: dict, step: str, seconds: int) -> None:
        """The message names the step, its limit and that trying again can help; the cut really happened."""
        self.assertTrue(self.maker.cut_commands(), "precondition: no step was cut")
        self.assertIn(f"{step} (limit {seconds} s)", answer["message"])
        self.assertTrue(answer["message"].endswith(ADVICE), answer["message"])


class TestInstallBuildCut(LimitCase):
    def test_a_cut_install_build_names_the_step_and_the_limit(self):
        # covers: BO-4300c-2-iii
        # angle: criterion
        fx = build_project(self.tmp)
        self.maker.cut(BUILD)
        res = self.ensure(fx)
        ans = self.refused(res)
        self.assertEqual((ans["code"], ans["status"], res["exit_code"]), ("BOOTSTRAP_FAILED", "refused", 2))
        self.assertTrue(ans["message"].startswith(INSTALL_FAILED), ans["message"])
        self.assert_names_limit(ans, "the install build", 300)
        self.assertNotIn("launch", ans["bootstrap"]["failure_excerpt"])

    def test_a_repeated_request_cut_in_the_build_is_named_and_the_next_one_is_ready(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp)
        place = Path(self.ensure(fx)["answer"]["workspace_path"])
        (place / "README.md").write_text("work in progress\n", encoding="utf-8")
        head = git_out(["rev-parse", "HEAD"], place)

        self.maker.cut(BUILD)
        self.assert_names_limit(self.refused(self.ensure(fx)), "the install build", 300)
        self.maker.cut()
        again = self.ensure(fx)["answer"]

        self.assertEqual((again["status"], again["workspace_action"]), ("ok", "re-readied"), again)
        self.assertEqual((place / "README.md").read_text(encoding="utf-8"), "work in progress\n")
        self.assertEqual(git_out(["rev-parse", "HEAD"], place), head)

    def test_a_build_that_really_runs_out_of_time_is_named(self):
        # covers: BO-4300c-2-iii
        # angle: real_artifact
        fx = build_project(self.tmp, build_source=SLOW_BUILD)
        self.maker.cut({**BUILD, "seconds": 1})
        res = self.ensure(fx)
        self.assert_names_limit(self.refused(res), "the install build", 1)
        self.assertLess(res["elapsed_seconds"], 100)


class TestGitStepCut(LimitCase):
    def test_a_cut_fetch_names_the_limit_and_does_not_blame_the_hub(self):
        # covers: BO-4300c-2-iii
        # angle: criterion
        fx = build_project(self.tmp)
        for state in ("new", "ready"):
            with self.subTest(workspace=state):
                self.maker.cut(FETCH)
                res = self.ensure(fx)
                ans = self.refused(res)
                self.assertEqual((ans["code"], ans["step"], res["exit_code"]), ("FETCH_FAILED", "fetch-hub", 2))
                self.assert_names_limit(ans, "git fetch", 60)
                self.assertNotIn("reachable", ans["message"])
                self.maker.cut()
                self.assertEqual(self.ensure(fx)["answer"]["status"], "ok")

    def test_a_fetch_that_really_runs_out_of_time_is_named(self):
        # covers: BO-4300c-2-iii
        # angle: real_artifact
        fx = build_project(self.tmp)
        self.maker.cut({**FETCH, "seconds": 0.0001})
        ans = self.refused(self.ensure(fx))
        self.assertIn("git fetch (limit 0.0001 s)", ans["message"])

    def test_every_other_kind_of_cut_step_is_named(self):
        # covers: BO-4300c-2-iii
        # angle: boundary
        cases = [
            ("clone", ["git", "clone"], "GIT_FAILED", "git clone", 60),
            ("checkout", ["git", "checkout", "--no-track"], "GIT_FAILED", "git checkout", 60),
            ("project", ["git", "rev-parse", "--show-toplevel"], None, "git rev-parse", 15),
            ("canary", ["git", "commit", "leafcutter workspace canary"], "HOOKS_INACTIVE", "git commit", 60),
            ("shims", ["install_pre_commit_shims.py"], "HOOKS_INACTIVE", "the hook set-up", 120),
        ]
        for name, words, code, step, seconds in cases:
            with self.subTest(step=name):
                fx = build_project(self.tmp / name)
                self.maker.cut({"has": words})
                ans = self.refused(self.ensure(fx))
                if code:
                    self.assertEqual(ans["code"], code, ans)
                self.assert_names_limit(ans, step, seconds)

    def test_a_cut_fetch_while_clearing_is_named(self):
        # covers: BO-4300c-2-iii
        # angle: boundary
        fx = build_project(self.tmp)
        place = Path(self.ensure(fx)["answer"]["workspace_path"])
        self.maker.cut(FETCH)
        ans = self.ask(fx, "remove", "--kind", "feature", "--slug", "alpha")["answer"]
        self.assertEqual(ans["code"], "FETCH_FAILED", ans)
        self.assert_names_limit(ans, "git fetch", 60)
        self.assertTrue(place.is_dir())


    def test_a_cut_look_at_a_folder_without_a_record_is_named_while_clearing(self):
        # covers: BO-4300c-2-iii
        # angle: boundary
        fx = build_project(self.tmp)
        place = Path(self.ensure(fx)["answer"]["workspace_path"])
        (place / ".leafcutter" / "workspace.json").unlink()
        self.maker.cut({"has": ["git", "--git-dir"]})
        ans = self.ask(fx, "remove", "--path", str(place), "--repo-root", str(fx["project"]))["answer"]
        self.assertEqual(ans["code"], "NOT_FOUND", ans)
        self.assert_names_limit(ans, "git rev-parse", 60)
        self.assertTrue(place.is_dir())

    def test_a_cut_look_for_the_ticket_is_named(self):
        # covers: BO-4300c-2-iii
        # angle: boundary
        fx = build_project(self.tmp)
        push_ticket_to_hub(fx["project"])
        self.maker.cut({"has": ["git", "show"]})
        ans = self.refused(self.ask(fx, "ensure", "--kind", "ticket", "--slug", "demo", "--ticket", TICKET_REL))
        self.assertEqual(ans["code"], "TICKET_NOT_ON_BASE", ans)
        self.assert_names_limit(ans, "git show", 60)


class TestOtherFailuresKeepTheirMessage(LimitCase):
    def test_an_unreachable_hub(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp)
        force_rmtree(fx["hub"])
        ans = self.refused(self.ensure(fx))
        self.assertEqual((ans["code"], ans["message"]), ("FETCH_FAILED", FETCH_FAILED))

    def test_a_build_that_fails_by_itself_even_after_a_tolerated_cut_fetch(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp, build_source=failing_build_source())
        setting = {"has": ["git", "config", "maintenance.auto"]}
        for cuts, more in (((), ()), ((FETCH,), ("--allow-stale-base",)), ((setting,), ())):
            with self.subTest(cuts=cuts):
                self.maker.cut(*cuts)
                ans = self.refused(self.ensure(fx, *more))
                self.assertEqual((ans["code"], ans["message"]), ("BOOTSTRAP_FAILED", INSTALL_FAILED))
                self.assertIn(FAIL_LINE, ans["bootstrap"]["failure_excerpt"])

    def test_a_build_that_cannot_be_launched(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp)
        self.maker.cut({**BUILD, "error": "no such program"})
        ans = self.refused(self.ensure(fx))
        self.assertEqual((ans["code"], ans["message"]), ("BOOTSTRAP_FAILED", INSTALL_FAILED))
        self.assertIn("could not launch the build", ans["bootstrap"]["failure_excerpt"])

    def test_a_protection_that_does_not_fire_after_a_tolerated_cut_fetch(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp, accept="commit-msg")
        self.assertEqual(self.refused(self.ensure(fx))["code"], "HOOKS_INACTIVE")
        fx = build_project(self.tmp / "second", accept="commit-msg")
        self.maker.cut(FETCH)
        ans = self.refused(self.ensure(fx, "--allow-stale-base"))
        self.assertTrue(self.maker.cut_commands())
        self.assertEqual(ans["message"], "Declared protections did not fire inside the workspace: commit-msg.")


    def test_a_ready_workspace_whose_first_look_was_cut_and_went_on(self):
        # covers: BO-4300c-2-iii
        # angle: failure
        fx = build_project(self.tmp)
        place = Path(self.ensure(fx)["answer"]["workspace_path"])
        git_out(["checkout", "-q", "-b", "someone-else"], place)
        self.maker.cut({"has": ["git", "--git-dir"]})
        ans = self.refused(self.ensure(fx))
        self.assertTrue(self.maker.cut_commands())
        self.assertNotIn("time limit", ans["message"])


class TestTheRunPassesItOn(LimitCase):
    def test_a_continued_run_is_told_the_step_and_the_limit(self):
        # covers: BO-4300c-2-iii
        # angle: seam
        from kernel.graphs.resuming import workspace

        fx = build_project(self.tmp)
        place = Path(self.ensure(fx)["answer"]["workspace_path"])
        self.maker.cut(BUILD)
        with self.assertRaises(workspace.WorkspaceUnavailable) as caught:
            workspace.ensure(self.maker.install_root, place, "feature/alpha")
        said = str(caught.exception)
        self.assertIn("BOOTSTRAP_FAILED", said)
        self.assertIn("the install build (limit 300 s)", said)
        self.assertIn(ADVICE, said)


if __name__ == "__main__":
    unittest.main()
