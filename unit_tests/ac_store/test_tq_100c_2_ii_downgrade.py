"""TQ-100c-2-ii: a done -> not-done downgrade while the covering test fails is flagged."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from scripts.ac_store import _linkage_downgrade
from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c


class TestDowngradeWhileFailing(unittest.TestCase):
    def _repo_with_done_store(self, tmp: Path, ids: list[str]) -> tuple[Path, Path]:
        repo = tmp / "repo"
        c.init_repo(repo)
        store = sup.make_store(repo / "store", {i: "done" for i in ids})
        c.commit_all(repo, "ACs done")
        return repo, store

    def test_ac1_downgrade_of_an_ac_with_a_failing_covering_test_is_flagged(self):
        # covers: TQ-100c-2-ii
        # angle: criterion
        """done (committed) -> todo (working tree) with a failing covering test: non-zero, names AC and test."""
        with sup.tempdir() as t:
            tmp = Path(t)
            repo, _ = self._repo_with_done_store(tmp, ["ZZ-101-ac"])
            ac = "ZZ-101-ac"
            suite = tmp / "suite"
            c.write_test(suite, "regressed_case", ac)
            store = sup.make_store(repo / "store", {ac: "todo"})
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            named = c.lines_naming(res, ac)
            self.assertTrue(any("test_regressed_case" in ln for ln in named), c.combined(res))

    def test_ac1_only_the_conjunction_of_git_downgrade_and_failing_test_blocks(self):
        # covers: TQ-100c-2-ii
        # angle: discrimination
        """Three ACs: downgraded+failing is flagged; downgraded+passing and always-todo+failing are not."""
        with sup.tempdir() as t:
            tmp = Path(t)
            repo = tmp / "repo"
            c.init_repo(repo)
            sup.make_store(repo / "store", {"ZZ-102-a": "done", "ZZ-103-b": "done", "ZZ-104-c": "todo"})
            c.commit_all(repo, "baseline")
            suite = tmp / "suite"
            c.write_test(suite, "a_failing", "ZZ-102-a")
            c.write_test(suite, "b_passing", "ZZ-103-b", body=c.PASS_BODY)
            c.write_test(suite, "c_failing", "ZZ-104-c")
            store = sup.make_store(
                repo / "store", {"ZZ-102-a": "todo", "ZZ-103-b": "todo", "ZZ-104-c": "todo"}
            )
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            self.assertTrue(c.lines_naming(res, "ZZ-102-a"), c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-103-b"), [], c.combined(res))
            self.assertEqual(c.lines_naming(res, "ZZ-104-c"), [], c.combined(res))

    def test_ac1_downgrade_already_committed_on_a_branch_is_found_via_the_merge_base(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """Clean tree: the downgrade is a committed branch change; merge-base with main says done."""
        with sup.tempdir() as t:
            tmp = Path(t)
            ac = "ZZ-105-ac"
            repo, _ = self._repo_with_done_store(tmp, [ac])
            c.git(repo, "checkout", "-q", "-b", "feature")
            store = sup.make_store(repo / "store", {ac: "todo"})
            c.commit_all(repo, "downgrade")
            suite = tmp / "suite"
            c.write_test(suite, "regressed_case", ac)
            res = c.run_check(suite, store)
            self.assertEqual(res.returncode, 1, c.combined(res))
            self.assertTrue(c.lines_naming(res, ac), c.combined(res))

    def test_ac1_downgrade_with_a_passing_covering_test_exits_clean_through_the_entry_point(self):
        # covers: TQ-100c-2-ii
        # angle: reachability
        """Subprocess exit code is the consumed verdict: failing -> 1, same downgrade once the test passes -> 0."""
        with sup.tempdir() as t:
            tmp = Path(t)
            ac = "ZZ-106-ac"
            repo, _ = self._repo_with_done_store(tmp, [ac])
            suite = tmp / "suite"
            c.write_test(suite, "case", ac)
            store = sup.make_store(repo / "store", {ac: "todo"})
            self.assertEqual(c.run_check(suite, store).returncode, 1)
            c.write_test(suite, "case", ac, body=c.PASS_BODY)
            clean = c.run_check(suite, store)
            self.assertEqual(clean.returncode, 0, c.combined(clean))


class TestCoveringTestRunsWithTheProjectsPlugins(unittest.TestCase):
    """The covering test gets the listed fixture plugins of pytest.ini and nothing else from it."""

    _PLUGIN = "import pytest\n\n@pytest.fixture\ndef from_plugin():\n    return 1\n"
    _DESELECTOR = "def pytest_collection_modifyitems(config, items):\n    items[:] = []\n"
    _LENIENT = "-p scripts.ac_store.pytest_ac_enforcement -p scripts.ac_store.known_failing_tests"
    _FAILS = "assert from_plugin == 2"

    def _judge(
        self,
        tmp: Path,
        body: str = _FAILS,
        func: str = "case",
        addopts: str = "",
        env: dict[str, str] | None = None,
        known_failing: bool = False,
        decorators: tuple[str, ...] = (),
    ) -> list[dict]:
        """Run failing_tests on one covering test of a todo AC in a suite with its own pytest.ini.

        ``suite_plugin`` stands in for a listed fixture plugin, so no package is deployed.
        """
        ac = "ZZ-107-ac"
        suite = tmp / "suite"
        path = c.write_test(suite, func, ac, body=body, decorators=decorators)
        path.write_text(
            path.read_text(encoding="utf-8").replace(f"def test_{func}():", f"def test_{func}(from_plugin):"),
            encoding="utf-8",
        )
        (suite / "suite_plugin.py").write_text(self._PLUGIN, encoding="utf-8")
        (suite / "deselector.py").write_text(self._DESELECTOR, encoding="utf-8")
        (suite / "pytest.ini").write_text(
            f"[pytest]\npythonpath = . {c.REPO_ROOT.as_posix()}\nmarkers = manual: opt-in\n"
            f"addopts = -p suite_plugin {addopts}\n",
            encoding="utf-8",
        )
        if known_failing:
            (suite / "config").mkdir()
            (suite / "config" / "known_failing_tests.yaml").write_text(
                f"entries:\n- test: test_{func}.py::test_{func}\n  ticket_ref: T-1\n  expiry: '2999-01-01'\n",
                encoding="utf-8",
            )
        store = sup.make_store(tmp / "store", {ac: "todo"})
        record = {"file": str(path), "function": f"test_{func}", "covers_tag": ac}
        child_env = {"LEAFCUTTER_AC_STORE_ROOT": str(store), "AC_ENFORCE_STRICT": "", **(env or {})}
        with mock.patch.dict(os.environ, child_env), mock.patch.object(
            _linkage_downgrade, "_FIXTURE_PLUGINS", frozenset({"suite_plugin"})
        ):
            return _linkage_downgrade.failing_tests(suite, [record])

    def test_ac1_a_passing_test_that_needs_a_plugin_fixture_is_not_flagged(self):
        # covers: TQ-100c-2-ii
        # angle: discrimination
        """The fixture comes from a listed plugin pytest.ini registers with -p: the test passes."""
        with sup.tempdir() as t:
            self.assertEqual(self._judge(Path(t), body="assert from_plugin == 1"), [])

    def test_ac1_a_failing_test_of_a_not_done_ac_is_still_flagged_with_the_plugins(self):
        # covers: TQ-100c-2-ii
        # angle: discrimination
        """The not-done xfail masking of the project's addopts must not apply here."""
        with sup.tempdir() as t:
            self.assertEqual(len(self._judge(Path(t), addopts=self._LENIENT)), 1)

    def test_ac1_a_test_listed_as_known_failing_is_still_flagged(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """The known-failing allowlist must not apply here."""
        with sup.tempdir() as t:
            self.assertEqual(len(self._judge(Path(t), addopts=self._LENIENT, known_failing=True)), 1)

    def test_ac1_the_selection_of_addopts_is_not_carried_over(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """-m or -k in addopts would deselect the failing test (exit 5 counts as passing)."""
        for selection in ("-m manual", "-k nothing_matches"):
            with self.subTest(selection), sup.tempdir() as t:
                self.assertEqual(len(self._judge(Path(t), addopts=selection)), 1)

    def test_ac1_a_plugin_that_is_not_on_the_list_is_not_loaded(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """A plugin pytest.ini registers that deselects everything must not turn a failure into a pass."""
        with sup.tempdir() as t:
            self.assertEqual(len(self._judge(Path(t), addopts="-p deselector")), 1)

    def test_ac1_pytest_addopts_does_not_reach_the_covering_run(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """A selection in the environment must not deselect the failing test."""
        with sup.tempdir() as t:
            self.assertEqual(len(self._judge(Path(t), env={"PYTEST_ADDOPTS": "-k nothing_matches"})), 1)

    def test_ac1_a_failing_manual_test_is_still_flagged(self):
        # covers: TQ-100c-2-ii
        # angle: boundary
        """A _MANUAL test is run, whatever addopts and PYTEST_ADDOPTS select."""
        with sup.tempdir() as t:
            flagged = self._judge(
                Path(t),
                func="case_MANUAL",
                addopts='-p scripts.suite_performance.pytest_manual_deselect -m "not manual"',
                env={"PYTEST_ADDOPTS": '-m "not manual"'},
                decorators=("@pytest.mark.manual",),
            )
            self.assertEqual(len(flagged), 1)

    def test_ac1_only_the_listed_fixture_plugin_of_this_repository_is_re_added(self):
        # covers: TQ-100c-2-ii
        # angle: reachability
        """Against the real pytest.ini: the shared reference layout plugin and no other."""
        args = _linkage_downgrade._plugin_args(Path(__file__).resolve())
        self.assertEqual(args, ["-p", "scripts.suite_performance.pytest_shared_reference_layout"])


if __name__ == "__main__":
    unittest.main()
