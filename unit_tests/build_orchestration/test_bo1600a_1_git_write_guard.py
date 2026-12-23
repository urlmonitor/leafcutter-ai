"""
MODULE: unit_tests/build_orchestration/test_bo1600a_1_git_write_guard.py
GOAL: Red tests for BO-1600a-1: one cross-process guard serialises the git write
      portion of commits in a shared workspace and nothing else.

CONTRACT PINNED FOR THE CODER (nothing below exists yet):

    python templates/scripts/git_write_guard.py --workspace DIR -- COMMAND [ARG ...]

  Takes the workspace's git-write guard (cross-process, scoped to DIR's git
  repository), runs COMMAND with the caller's stdout/stderr, releases the guard on
  every exit path, and exits with COMMAND's exit code. The same guard is also
  importable as a context manager ``git_write_guard.git_write_guard(workspace)``
  from templates/scripts/ (the commit step uses that form).

Every test drives the REAL script as subprocesses against a REAL scratch git
repository; nothing is mocked.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD = REPO_ROOT / "templates" / "scripts" / "git_write_guard.py"

# Child program: record enter/exit instants (monotonic-safe wall clock) around a hold.
_HOLD = (
    "import sys,time;log,tag,hold=sys.argv[1],sys.argv[2],float(sys.argv[3]);"
    "f=open(log,'a');f.write(f'{tag} enter {time.time()}\\n');f.flush();time.sleep(hold);"
    "f=open(log,'a');f.write(f'{tag} exit {time.time()}\\n');f.flush()"
)


class GuardCase(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = Path(tempfile.mkdtemp(prefix="bo1600a1_"))
        self.addCleanup(shutil.rmtree, str(self.scratch), True)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", "-b", "feature/x"], cwd=self.repo, env=env, check=True)
        self.env = env
        self.log = self.scratch / "events.log"

    def guarded(self, *command: str, guard: bool = True) -> subprocess.Popen:
        argv = [sys.executable, str(GUARD), "--workspace", str(self.repo), "--", *command] if guard else list(command)
        return subprocess.Popen(argv, cwd=self.repo, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def hold(self, tag: str, seconds: float, guard: bool = True) -> subprocess.Popen:
        return self.guarded(sys.executable, "-c", _HOLD, str(self.log), tag, str(seconds), guard=guard)

    def events(self) -> list[tuple[str, str, float]]:
        rows = []
        for line in self.log.read_text().splitlines() if self.log.exists() else []:
            tag, kind, stamp = line.split()
            rows.append((tag, kind, float(stamp)))
        return rows

    def interval(self, tag: str) -> tuple[float, float]:
        mine = {kind: stamp for t, kind, stamp in self.events() if t == tag}
        self.assertEqual(sorted(mine), ["enter", "exit"], f"{tag} did not run to completion: {self.events()}")
        return mine["enter"], mine["exit"]


class TestGitWriteGuard(GuardCase):
    def test_ac1_two_processes_are_never_inside_the_guard_together(self) -> None:
        # covers: BO-1600a-1
        # angle: criterion
        """AC-1: two supervisors' git write portions in one workspace never overlap."""
        a = self.hold("A", 0.8)
        b = self.hold("B", 0.8)
        for proc in (a, b):
            _, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, f"guarded command failed: {err!r}")
        (a_in, a_out), (b_in, b_out) = self.interval("A"), self.interval("B")
        disjoint = a_out <= b_in or b_out <= a_in
        self.assertTrue(disjoint, f"the two holders overlapped: A={a_in}..{a_out} B={b_in}..{b_out}")
        # The second holder really waited: its hold began after the first one ended.
        self.assertGreaterEqual(max(a_in, b_in), min(a_out, b_out))

    def test_ac1_three_holders_in_sequence_have_no_pairwise_overlap(self) -> None:
        # covers: BO-1600a-1
        # angle: discrimination
        """AC-1: exact count of three non-overlapping holders; catches a lock that admits two."""
        procs = [self.hold(tag, 0.4) for tag in ("A", "B", "C")]
        for proc in procs:
            proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0)
        spans = sorted(self.interval(tag) for tag in ("A", "B", "C"))
        self.assertEqual(len(spans), 3)
        for (_, first_out), (second_in, _) in zip(spans, spans[1:], strict=False):
            self.assertLessEqual(first_out, second_in, f"overlap in {spans}")

    def test_ac1_non_git_work_is_not_held_behind_the_guard(self) -> None:
        # covers: BO-1600a-1
        # angle: criterion
        """AC-1: a process that does not take the guard runs freely while another holds it."""
        holder = self.hold("A", 1.5)
        deadline = time.time() + 20
        while not any(t == "A" and k == "enter" for t, k, _ in self.events()):
            self.assertLess(time.time(), deadline, "holder never entered the guard")
            time.sleep(0.05)
        free = self.hold("FREE", 0.0, guard=False)
        free.communicate(timeout=20)
        holder.communicate(timeout=60)
        a_in, a_out = self.interval("A")
        f_in, f_out = self.interval("FREE")
        self.assertTrue(a_in <= f_in and f_out <= a_out, "unguarded work was serialised behind the guard")

    def test_ac1_guard_is_released_when_the_guarded_command_fails(self) -> None:
        # covers: BO-1600a-1
        # angle: failure
        """AC-1: a failing command exits with its own code and strands no guard for the next holder."""
        failing = self.guarded(sys.executable, "-c", "import sys; sys.exit(7)")
        failing.communicate(timeout=30)
        self.assertEqual(failing.returncode, 7, "the guard must pass the command's exit code through")
        started = time.time()
        nxt = self.hold("NEXT", 0.0)
        nxt.communicate(timeout=30)
        self.assertEqual(nxt.returncode, 0)
        self.assertLess(time.time() - started, 10, "next holder waited on a stranded guard")
        self.interval("NEXT")

    def test_ac1_cli_runs_the_command_and_relays_its_output(self) -> None:
        # covers: BO-1600a-1
        # angle: reachability
        """AC-1: the real CLI runs the guarded command and its stdout is what the caller reads."""
        proc = self.guarded(sys.executable, "-c", "print('inside-the-guard')")
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(out.strip(), "inside-the-guard")


if __name__ == "__main__":
    unittest.main()
