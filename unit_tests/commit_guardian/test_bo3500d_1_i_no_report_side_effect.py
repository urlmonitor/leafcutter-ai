"""RED test for BO-3500d-1-i -- the commit-guardian hook path never produces
(or waits on) the buildability report.

Executes a real hook through its real runner (``run_hook.py``) in a child
process whose python is spied (sitecustomize wrapper, see
``unit_tests/build_orchestration/_bo3500d_support.py``) and asserts the report
entry point ``_fl_backlog_report.build_buildability_report`` was never called.
A positive control proves the spy sees the report subcommand when it IS run.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent.parent
_SUPPORT_PATH = _REPO / "unit_tests" / "build_orchestration" / "_bo3500d_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d_support"] = S
_spec.loader.exec_module(S)


class TestCommitAndRoutineChecksDoNotProduceReport(unittest.TestCase):
    def test_commit_and_routine_checks_do_not_produce_the_report(self) -> None:
        # covers: BO-3500d-1-i
        # angle: failure
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            ac_root = tmp / "ac"
            ac_root.mkdir()
            S.write_known_split(ac_root)
            env, marker = S.install_report_spy(tmp)

            control = subprocess.run(
                [sys.executable, str(S.FAST_LANE_PY), S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root)],
                capture_output=True, text=True, timeout=120, env=env,
            )
            self.assertEqual(control.returncode, 0, control.stderr)
            self.assertEqual(S.spy_calls(marker), 1, "spy must observe a real report invocation")
            marker.unlink()

            staged = next(ac_root.rglob("FLR-B1.yaml"))
            hook_env = dict(env)
            hook_env["HOOK_TEST_STAGED_FILES"] = str(staged)
            hook = subprocess.run(
                [
                    sys.executable,
                    str(_REPO / "scripts" / "commit_guardian" / "run_hook.py"),
                    str(_REPO / "scripts" / "commit_guardian" / "check_ac_schema.py"),
                ],
                capture_output=True, text=True, timeout=120, env=hook_env, cwd=str(_REPO),
            )
            self.assertNotIn("can't open file", hook.stderr)
            self.assertIn(hook.returncode, (0, 1), hook.stderr)
            self.assertEqual(S.spy_calls(marker), 0, "a commit-guardian hook must not produce the report")


if __name__ == "__main__":
    unittest.main()
