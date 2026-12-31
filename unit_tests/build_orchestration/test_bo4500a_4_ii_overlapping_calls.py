"""
MODULE: unit_tests/build_orchestration/test_bo4500a_4_ii_overlapping_calls.py
GOAL: Red tests for BO-4500a-4-ii: two overlapping calls of the shared commit step
      (templates/scripts/commit_changes.py) in one workspace each record only their
      own commit, because the step takes BO-1600a-1's git-write guard
      (templates/scripts/git_write_guard.py) around the whole staging-to-recording span.

Every test runs the REAL step as real subprocesses against a REAL scratch git
repository and reads the result back from git. The "project's checks" are a fixture
pre-commit hook. Nothing is mocked.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bo4500a3_support import install_checks, scenario3  # noqa: E402
from _commit_step_support import STEP, StepScenario  # noqa: E402

GUARD = STEP.parent / "git_write_guard.py"
MSG_A = "feat: caller A records a.py\n"
MSG_B = "feat: caller B records b.py\n"


def _start(sc: StepScenario, caller: str, path: str, message: str) -> subprocess.Popen:
    """Start one real step process for *caller*, naming only *path*, with its own message."""
    message_file = sc.scratch / f"message_{caller}.txt"
    message_file.write_text(message, encoding="utf-8")
    env = {**sc.env, "STEP_CALLER": caller}
    return subprocess.Popen(
        [sys.executable, str(STEP), "--message-file", str(message_file), path],
        cwd=sc.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def _answer(case: unittest.TestCase, proc: subprocess.Popen) -> dict:
    try:
        out, err = proc.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        case.fail(f"step did not answer within 60s: stdout={out!r} stderr={err[-300:]!r}")
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        case.fail(f"step stdout was not one JSON object: {out!r} stderr={err[-300:]!r}")


def _commit_files(sc: StepScenario, rev: str) -> list[str]:
    out = sc.git("show", "--name-status", "--format=", rev)
    return sorted(line for line in out.splitlines() if line)


class TestOverlappingCalls(unittest.TestCase):
    def test_two_overlapping_calls_each_record_only_their_own_commit(self) -> None:
        # covers: BO-4500a-4-ii
        # angle: criterion
        """AC: two real overlapping steps naming a.py and b.py give two commits, one file each."""
        sc = StepScenario(self)
        sc.seed_and_commit({"a.py": "a\n", "b.py": "b\n"})
        sc.write("a.py", "a changed\n")
        sc.write("b.py", "b changed\n")
        install_checks(sc, "sleep 1\nexit 0\n")  # keeps both calls inside their check at once
        before = sc.commit_count()
        proc_a = _start(sc, "A", "a.py", MSG_A)
        proc_b = _start(sc, "B", "b.py", MSG_B)
        ans_a, ans_b = _answer(self, proc_a), _answer(self, proc_b)
        self.assertEqual((ans_a["status"], ans_b["status"]), ("committed", "committed"), (ans_a, ans_b))
        self.assertNotEqual(ans_a["sha"], ans_b["sha"])
        self.assertEqual(sc.commit_count(), before + 2)
        by_message = {sc.git("log", "-1", "--format=%B", rev).strip(): rev for rev in ("HEAD", "HEAD~1")}
        self.assertEqual(sorted(by_message), sorted([MSG_A.strip(), MSG_B.strip()]))
        self.assertEqual(_commit_files(sc, by_message[MSG_A.strip()]), ["M\ta.py"])
        self.assertEqual(_commit_files(sc, by_message[MSG_B.strip()]), ["M\tb.py"])
        self.assertEqual({sc.git("rev-parse", r).strip() for r in by_message.values()}, {ans_a["sha"], ans_b["sha"]})
        # Both files really ended up in the final tree with the callers' content.
        self.assertEqual(sc.committed_text("a.py"), "a changed\n")
        self.assertEqual(sc.committed_text("b.py"), "b changed\n")

    def test_second_call_waits_for_the_first_before_staging(self) -> None:
        # covers: BO-4500a-4-ii
        # angle: discrimination
        """B's first staging action is seen only after A is released and recorded; A is held in its check."""
        sc = StepScenario(self)
        sc.seed_and_commit({"a.py": "a\n", "b.py": "b\n"})
        sc.write("a.py", "a changed\n")
        sc.write("b.py", "b changed\n")
        shim_log = sc.scratch / "git_calls.log"
        bin_dir = sc.scratch / "shimbin"
        bin_dir.mkdir()
        real_git = subprocess.run(["which", "git"], capture_output=True, text=True, check=True, env=sc.env).stdout.strip()
        shim = bin_dir / "git"
        shim.write_text(
            f'#!/bin/sh\necho "$(date +%s.%N) ${{STEP_CALLER:-?}} $1" >> "{shim_log}"\nexec "{real_git}" "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
        sc.env["PATH"] = f"{bin_dir}{os.pathsep}{sc.env['PATH']}"
        in_hook, release = sc.scratch / "a_in_hook", sc.scratch / "release"
        install_checks(
            sc,
            f'if [ "$STEP_CALLER" = "A" ]; then\n  touch "{in_hook}"\n  i=0\n'
            f'  while [ ! -f "{release}" ] && [ $i -lt 300 ]; do sleep 0.1; i=$((i+1)); done\nfi\nexit 0\n',
        )
        proc_a = _start(sc, "A", "a.py", MSG_A)
        deadline = time.time() + 30
        while not in_hook.exists():
            self.assertLess(time.time(), deadline, "caller A never reached its check")
            time.sleep(0.05)
        proc_b = _start(sc, "B", "b.py", MSG_B)
        time.sleep(2.0)  # B has had ample time to stage if nothing holds it back
        staging = ("read-tree", "update-index")
        b_staged_early = [ln for ln in shim_log.read_text().splitlines() if " B " in ln and ln.split()[-1] in staging]
        self.assertEqual(b_staged_early, [], "B staged while A sat between staging and recording")
        release.touch()
        ans_a, ans_b = _answer(self, proc_a), _answer(self, proc_b)
        self.assertEqual((ans_a["status"], ans_b["status"]), ("committed", "committed"), (ans_a, ans_b))
        b_staged = [ln for ln in shim_log.read_text().splitlines() if " B " in ln and ln.split()[-1] in staging]
        self.assertGreaterEqual(len(b_staged), 1, "B never staged after A finished")
        self.assertEqual(sc.git("rev-parse", "HEAD~1").strip(), ans_a["sha"])  # A recorded first, B built on it
        self.assertEqual(sc.git("rev-parse", "HEAD").strip(), ans_b["sha"])
        self.assertEqual(_commit_files(sc, "HEAD"), ["M\tb.py"])
        self.assertEqual(_commit_files(sc, "HEAD~1"), ["M\ta.py"])

    def test_guard_is_released_after_a_refused_or_failed_call(self) -> None:
        # covers: BO-4500a-4-ii
        # angle: failure
        """The step holds BO-1600a-1's real guard while checking; a failed call strands nothing."""
        sc = scenario3(self)
        install_checks(
            sc,
            f"timeout 2 '{sys.executable}' '{GUARD}' --workspace \"$PWD\" -- true >/dev/null 2>&1\n"
            'echo "probe $?" >> "$S/probe.log"\n'
            "report judge-py Failed\necho '- hook id: judge-py'\necho 'a.py: cannot be judged acceptable'\nexit 1\n",
        )
        failed = _answer(self, _start(sc, "A", "a.py", MSG_A))
        self.assertEqual(failed["status"], "hook_failed", failed)
        probe = (sc.scratch / "probe.log").read_text().split()
        self.assertEqual(probe, ["probe", "124"], "the step did not hold the guard while its checks ran")
        refused = sc.run_raw(["--message-file", str(sc.message_file)])  # no paths: a refusal
        self.assertEqual(json.loads(refused.stdout)["status"], "refused")
        started = time.time()
        after = subprocess.run(
            [sys.executable, str(GUARD), "--workspace", str(sc.repo), "--", "true"],
            cwd=sc.repo, env=sc.env, capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertLess(time.time() - started, 10, "a following call waited on a stranded guard")
        install_checks(sc, "exit 0\n")
        again = _answer(self, _start(sc, "A", "a.py", MSG_A))
        self.assertEqual(again["status"], "committed", again)


if __name__ == "__main__":
    unittest.main()
