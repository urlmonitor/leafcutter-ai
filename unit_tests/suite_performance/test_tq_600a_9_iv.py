"""
Tests for TQ-600a-9-iv -- the build-sharing timing check measures its
sharing-off baseline in the current checkout.

The defect: the TQ-600a-9 timing test took its baseline from a checkout of
``git merge-base HEAD origin/main``. Once the sharing change is on main that
is HEAD itself, so both timed runs had sharing ON and the ratio stayed ~1.0.

These tests run the timing test's OWN body with its process boundaries
replaced by a recorder (no real build.py, no wall-clock assertion: the clock
is a fake the recorder advances), and run the plugin it generates in a real
child pytest session over a tiny synthetic module.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from . import test_tq_600a_9 as target
from ._test_helpers_tq_600a_9 import (
    COLLISION_GROUP_FILE,
    COLLISION_GROUP_KEXPR,
    EXECUTION_LOG_ENV_VAR,
)

_TIMING_TEST = "test_tq600a_9_the_named_files_cost_at_most_two_thirds_of_their_baseline_MANUAL"


class _Recorder:
    """Stands in for every process the timing test would start.

    A run that loads an extra ``-p`` plugin is a sharing-OFF run; a run
    without one is a sharing-ON run. Each writes the given number of
    ``deploy_executed`` events to its execution log and advances a fake
    clock by the given number of seconds.
    """

    def __init__(self, *, off_builds=8, on_builds=2, off_seconds=30.0, on_seconds=8.0):
        self.off_builds, self.on_builds = off_builds, on_builds
        self.off_seconds, self.on_seconds = off_seconds, on_seconds
        self.now = 1000.0
        self.child_sessions: list[dict] = []
        self.merge_base_calls: list[list[str]] = []
        self.other_checkouts: list[tuple] = []
        self.direct_pytest_runs: list[str] = []
        self.plugins: dict[str, str] = {}

    def monotonic(self) -> float:
        return self.now

    def run_child_session(self, children_dir, *, extra_args=None, env_overrides=None, **_kw):
        args = [str(a) for a in (extra_args or [])]
        env = dict(env_overrides or {})
        modnames = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "-p"]
        # Read the generated plugin now: its scratch dir is removed at cleanup.
        for modname in modnames:
            for entry in env.get("PYTHONPATH", "").split(os.pathsep):
                source = Path(entry) / f"{modname}.py"
                if entry and source.is_file():
                    self.plugins[modname] = source.read_text(encoding="utf-8")
                    break
        sharing_off = bool(modnames)
        log_path = env.get(EXECUTION_LOG_ENV_VAR)
        if log_path:
            line = json.dumps({"event": "deploy_executed"}) + "\n"
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(line * (self.off_builds if sharing_off else self.on_builds))
        self.now += self.off_seconds if sharing_off else self.on_seconds
        self.child_sessions.append(
            {"target": str(children_dir), "args": args, "log": log_path, "off": sharing_off}
        )
        return subprocess.CompletedProcess(args, 0, stdout="4 passed", stderr="")

    def subprocess_run(self, cmd, *_args, **kwargs):
        argv = [str(part) for part in cmd]
        if "merge-base" in argv:
            self.merge_base_calls.append(argv)
        if "pytest" in argv:
            # A pytest run started around run_child_session (the old baseline).
            self.direct_pytest_runs.append(str(kwargs.get("cwd")))
            self.now += self.off_seconds
        return subprocess.CompletedProcess(argv, 0, stdout="0" * 40 + "\n", stderr="")

    def link_checkout(self, *args, **_kwargs):
        self.other_checkouts.append(args)


def _run_timing_test_body(recorder: _Recorder) -> unittest.TestResult:
    """Run the real timing test method with *recorder* at its boundaries."""
    result = unittest.TestResult()
    clock = types.SimpleNamespace(monotonic=recorder.monotonic, perf_counter=recorder.monotonic)
    with (
        mock.patch.object(target, "run_child_session", recorder.run_child_session),
        mock.patch.object(target, "time", clock, create=True),
        mock.patch.object(target, "link_checkout", recorder.link_checkout, create=True),
        mock.patch.object(target, "unlink_checkout", lambda *a, **k: None, create=True),
        mock.patch("subprocess.run", recorder.subprocess_run),
    ):
        target.TestTQ600a9BuildSubprocessReduction(_TIMING_TEST).run(result)
    return result


class TestTQ600a9ivBaselineInCurrentCheckout(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = Path(tmp.name)

    def test_tq600a9_iv_the_baseline_is_measured_in_the_current_checkout_with_sharing_off(self):
        # covers: TQ-600a-9-iv
        # angle: criterion
        """Both measurements go through the current checkout, only the
        baseline loads the sharing-off plugin, and no merge-base is used.
        NAMED MUTATION: restore the merge-base baseline."""
        recorder = _Recorder()
        result = _run_timing_test_body(recorder)

        self.assertEqual([], result.errors)
        self.assertEqual(
            [], recorder.merge_base_calls, "the baseline still comes from git merge-base"
        )
        self.assertEqual([], recorder.other_checkouts, "a second checkout was created")
        self.assertEqual([], recorder.direct_pytest_runs, "a run bypassed the current checkout")
        self.assertEqual(
            [False, True],
            sorted(run["off"] for run in recorder.child_sessions),
            "expected one sharing-off and one sharing-on child session",
        )
        for run in recorder.child_sessions:
            self.assertEqual(COLLISION_GROUP_FILE, run["target"])
            self.assertIn("-k", run["args"])
            self.assertEqual(COLLISION_GROUP_KEXPR, run["args"][run["args"].index("-k") + 1])
        logs = [run["log"] for run in recorder.child_sessions]
        self.assertNotIn(None, logs, "a measurement has no execution log")
        self.assertEqual(2, len(set(logs)), "the two measurements share one execution log")
        self.assertEqual([], result.failures, "8 builds, 2 builds, ratio 8/30 must pass")

        # Control: with correct counts, a ratio above two thirds still fails.
        slow = _run_timing_test_body(_Recorder(off_seconds=10.0, on_seconds=9.0))
        self.assertEqual([], slow.errors)
        self.assertEqual(1, len(slow.failures), "the 2/3 ratio is no longer enforced")

    def test_tq600a9_iv_the_sharing_off_plugin_makes_the_shared_fixture_run_once_per_test(self):
        # covers: TQ-600a-9-iv
        # angle: criterion
        """Load the plugin the timing test generates into a real child pytest
        run: the module-scoped fixture runs once per test with it, once per
        module without it. NAMED MUTATION: make the plugin hook do nothing."""
        recorder = _Recorder()
        _run_timing_test_body(recorder)
        self.assertEqual(
            1,
            len(recorder.plugins),
            "the timing test loads no generated sharing-off plugin",
        )
        ((modname, source),) = recorder.plugins.items()

        plugin_dir = self.tmp_path / "plugin"
        suite_dir = self.tmp_path / "suite"
        plugin_dir.mkdir()
        suite_dir.mkdir()
        (plugin_dir / f"{modname}.py").write_text(source, encoding="utf-8")
        (suite_dir / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        tests = "".join(
            f"def test_reader_{n}(_shared_collision_build):\n"
            f"    assert _shared_collision_build == 'built'\n\n"
            for n in range(4)
        )
        (suite_dir / "test_synthetic.py").write_text(
            "import os\n"
            "import pytest\n\n\n"
            "@pytest.fixture(scope='module')\n"
            "def _shared_collision_build():\n"
            "    with open(os.environ['BUILD_COUNT_FILE'], 'a') as handle:\n"
            "        handle.write('x')\n"
            "    return 'built'\n\n\n" + tests,
            encoding="utf-8",
        )

        for label, extra, expected in (("with", ["-p", modname], 4), ("without", [], 1)):
            count_file = self.tmp_path / f"builds_{label}"
            env = dict(os.environ)
            env.pop("PYTEST_ADDOPTS", None)
            env["PYTHONPATH"] = str(plugin_dir)
            env["BUILD_COUNT_FILE"] = str(count_file)
            child = subprocess.run(
                [sys.executable, "-m", "pytest", "test_synthetic.py", "-q",
                 "-p", "no:cacheprovider", *extra],
                cwd=str(suite_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = child.stdout + child.stderr
            self.assertEqual(0, child.returncode, f"{label} the plugin:\n{output}")
            self.assertIn("4 passed", child.stdout, f"{label} the plugin:\n{output}")
            self.assertEqual(
                expected,
                len(count_file.read_text(encoding="utf-8")),
                f"fixture executions {label} the plugin:\n{output}",
            )

    def test_tq600a9_iv_a_baseline_that_did_not_unshare_fails_on_the_build_count(self):
        # covers: TQ-600a-9-iv
        # angle: failure
        """A wrong build count fails the timing test even though the ratio
        (8/30) passes. NAMED MUTATION: drop the baseline count assertion."""
        for label, recorder, expected, measured in (
            ("baseline did not unshare", _Recorder(off_builds=2), "8", "2"),
            ("after run did not share", _Recorder(on_builds=8), "2", "8"),
        ):
            result = _run_timing_test_body(recorder)
            self.assertEqual([], result.errors, label)
            self.assertEqual(
                1,
                len(result.failures),
                f"{label}: the timing test passed on the ratio instead of "
                "failing on the build count",
            )
            message = result.failures[0][1].split("AssertionError:", 1)[-1]
            self.assertRegex(message, rf"\b{expected}\b", f"{label}: {message}")
            self.assertRegex(message, rf"\b{measured}\b", f"{label}: {message}")


if __name__ == "__main__":
    unittest.main()
