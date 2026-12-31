"""
MODULE: unit_tests/build_orchestration/test_bo_4500a_4_x_timed_out_commit_process_tree.py
GOAL: BO-4500a-4-x -- a supervised commit that passes commit_time_limit_seconds is
      answered refused / step_timed_out and ended with everything it started, on
      Windows too.

The REAL step runs as a subprocess against a REAL scratch git repository. A REAL
pre-commit hook starts a child process that keeps appending to a heartbeat file
outside the repository; only a heartbeat that stops proves the grandchild of git
was ended, which the answer alone cannot.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bo4500a3_support import scenario3  # noqa: E402
from _bo4500a4_support import write_config_copy  # noqa: E402
from _commit_step_support import STEP, StepScenario  # noqa: E402

RUN_ID = "quick-fix-bo-4500a-4-x"
# Long enough for git, the hook and the child to start on a loaded machine.
TIME_LIMIT_S = 8
# Safety net only: the child ends by itself even if the cleanup never runs.
CHILD_LIFETIME_S = 120

# argv: heartbeat file, stop file, lifetime in seconds.
HEARTBEAT_CHILD = """\
import os
import sys
import time

beat, stop, lifetime = sys.argv[1], sys.argv[2], float(sys.argv[3])
end = time.monotonic() + lifetime
while time.monotonic() < end and not os.path.exists(stop):
    with open(beat, "a", encoding="utf-8") as handle:
        handle.write(".")
    time.sleep(0.1)
"""


def _size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def _end_leftover_child(beat: Path, stop: Path) -> None:
    """Ask the child to stop and wait until it has, so no test run leaves it behind."""
    stop.write_text("stop", encoding="utf-8")
    deadline = time.monotonic() + 20
    last = -1
    while time.monotonic() < deadline and _size(beat) != last:
        last = _size(beat)
        time.sleep(1.0)


def _install_heartbeat_check(case: unittest.TestCase, sc: StepScenario) -> Path:
    """A pre-commit hook that starts the heartbeat child and waits for it."""
    child = sc.scratch / "heartbeat_child.py"
    child.write_text(HEARTBEAT_CHILD, encoding="utf-8")
    beat = sc.scratch / "heartbeat"
    stop = sc.scratch / "heartbeat.stop"
    sc.install_hook(
        f"'{Path(sys.executable).as_posix()}' '{child.as_posix()}' "
        f"'{beat.as_posix()}' '{stop.as_posix()}' {CHILD_LIFETIME_S} &\n"
        "wait\n"
    )
    # Registered after the scenario's rmtree cleanup, so it runs before it.
    case.addCleanup(_end_leftover_child, beat, stop)
    return beat


class TestTimedOutCommitEndsItsWholeProcessTree(unittest.TestCase):
    def test_bo_4500a_4_x_timed_out_commit_is_answered_and_its_whole_process_tree_is_ended(self):
        # covers: BO-4500a-4-x
        # angle: criterion
        """AC: at the limit the step answers step_timed_out, records nothing, ends all it started.

        must_catch: os.killpg on Windows (no answer of step_timed_out); proc.kill()
        ending only git (the heartbeat keeps growing); a heartbeat that never started.
        """
        sc = scenario3(self)
        beat = _install_heartbeat_check(self, sc)
        write_config_copy(sc, commit_time_limit_seconds=TIME_LIMIT_S)
        head_before = sc.head()

        proc = subprocess.run(
            [sys.executable, str(STEP),
             "--message-file", str(sc.message_file), "--supervised", "--run", RUN_ID, "a.py"],
            cwd=sc.repo, env=sc.env, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=90, check=False,
        )

        self.assertGreater(
            _size(beat), 0,
            f"the check's child never started, so nothing is proven: stdout={proc.stdout!r} "
            f"stderr={proc.stderr[-800:]!r}",
        )
        try:
            answer = json.loads(proc.stdout)
        except json.JSONDecodeError:
            self.fail(f"stdout was not one JSON answer: rc={proc.returncode} "
                      f"stdout={proc.stdout!r} stderr={proc.stderr[-800:]!r}")
        self.assertEqual(answer["status"], "refused", answer)
        self.assertEqual(answer["reason_code"], "step_timed_out", answer)
        self.assertIn(f"{TIME_LIMIT_S}s", answer["reason"])
        self.assertIn("commit_time_limit_seconds", answer["reason"])

        time.sleep(0.5)
        size_after_answer = _size(beat)
        time.sleep(3.0)
        self.assertEqual(
            _size(beat), size_after_answer,
            "the process the check started is still working after the answer",
        )
        self.assertEqual(sc.head(), head_before, "no commit may be recorded")


if __name__ == "__main__":
    unittest.main()
