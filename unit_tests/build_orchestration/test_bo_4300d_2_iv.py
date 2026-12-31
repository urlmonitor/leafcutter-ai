"""
MODULE: unit_tests/build_orchestration/test_bo_4300d_2_iv.py
AC: BO-4300d-2-iv -- Lock files left by a killed git step do not stop the next request from
    finishing
Real-subprocess proof against the DEPLOYED maker (real temp repos, real bare hub, no git mock).
The half-made workspace comes from a really interrupted request (the maker's abort seam, right
after the clone, so the next request still has to fetch). The ref lock files are left by real
git: an `update-ref` transaction is prepared (locks taken) and the process is then killed.
Helpers live in test_bo_4300d_1.py / test_bo_4300c_1.py.

DECISION HISTORY
====================================================================
- 2026-12-23 [test-writer/quick-fix, BO-4300d-2-iv]: Created the red baseline. (#BO-4300d-2-iv)
====================================================================
"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from unit_tests.build_orchestration.test_bo_4300c_1 import MakerTestCase, ensure, git_out
from unit_tests.build_orchestration.test_bo_4300d_1 import (
    SLUG,
    interrupt,
    kill_tree,
    project,
    raw_env,
    where,
)

NEW_HUB_BRANCHES = ("topic/a", "topic/b", "topic/c")
LOCKED_WS_REFS = ("refs/remotes/origin/main", *(f"refs/remotes/origin/{b}" for b in NEW_HUB_BRANCHES))


def kill_git_holding_ref_locks(repo: Path, refs) -> list[Path]:
    """Let real git lock *refs* in *repo*, kill it mid-transaction; return the lock files left."""
    sha = git_out(["rev-parse", "HEAD"], repo)
    proc = subprocess.Popen(["git", "update-ref", "--stdin"], cwd=str(repo), env=raw_env(),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None and proc.stdout is not None  # both are PIPE
        script = "start\n" + "".join(f"update {ref} {sha}\n" for ref in refs) + "prepare\n"
        proc.stdin.write(script.encode("utf-8"))  # bytes: update-ref rejects the CRLF of text mode
        proc.stdin.flush()
        replies = [proc.stdout.readline().decode().strip(), proc.stdout.readline().decode().strip()]
    finally:
        kill_tree([proc.pid])  # while stdin is still open, so git cannot clean up after itself
        proc.communicate(timeout=60)
    if replies != ["start: ok", "prepare: ok"]:
        msg = f"git did not take the ref locks: {replies}"
        raise AssertionError(msg)
    locks = [repo / ".git" / f"{ref}.lock" for ref in refs]
    missing = [str(p) for p in locks if not p.is_file()]
    if missing:
        msg = f"the killed git step left no lock file at {missing}"
        raise AssertionError(msg)
    return locks


class TestStaleRefLocks(MakerTestCase):
    def interrupted(self) -> dict:
        """Half-made workspace for alpha (cloned, never fetched); the hub has moved on since."""
        fx = project(self.tmp)
        interrupt(fx, "after_clone")
        ws = where(fx)
        self.assertTrue((ws / ".git").is_dir(), "the interrupted request left no half-made workspace")
        main_copy = fx["project"]
        (main_copy / "LATER.txt").write_text("later\n", encoding="utf-8", newline="\n")
        git_out(["add", "LATER.txt"], main_copy)
        git_out(["commit", "-q", "-m", "hub moves on"], main_copy)
        git_out(["push", "-q", "origin", "main", *(f"main:refs/heads/{b}" for b in NEW_HUB_BRANCHES)], main_copy)
        fx["ws"] = ws
        return fx

    def assert_completed(self, res: dict) -> None:
        ans = res["answer"]
        self.assertNotEqual(ans.get("code"), "FETCH_FAILED", ans)
        self.assertEqual((ans.get("status"), res["exit_code"]), ("ok", 0), ans)
        self.assertEqual(ans.get("workspace_action"), "completed", ans)

    def test_leftover_ref_locks_do_not_block_completion(self):
        # covers: BO-4300d-2-iv
        # angle: criterion
        """Ref locks left by a killed git step: the next request is ok, 'completed', and fetched."""
        fx = self.interrupted()
        locks = kill_git_holding_ref_locks(fx["ws"], LOCKED_WS_REFS)
        res = ensure(fx, SLUG)
        self.assert_completed(res)
        self.assertEqual(res["answer"].get("fetch"), "ok", res["answer"])
        self.assertEqual(git_out(["rev-parse", "origin/main"], fx["ws"]),
                         git_out(["rev-parse", "main"], fx["hub"]))
        self.assertEqual([str(p) for p in locks if p.exists()], [])

    def test_leftover_packed_refs_lock_does_not_block_completion(self):
        # covers: BO-4300d-2-iv
        # angle: boundary
        """A leftover packed-refs.lock (needed to prune a branch the hub dropped) does not block."""
        fx = self.interrupted()
        ws = fx["ws"]
        git_out(["update-ref", "refs/remotes/origin/gone", git_out(["rev-parse", "HEAD"], ws)], ws)
        lock = ws / ".git" / "packed-refs.lock"
        lock.write_bytes(b"")
        self.assert_completed(ensure(fx, SLUG))
        self.assertFalse(lock.exists())
        self.assertEqual(git_out(["for-each-ref", "refs/remotes/origin/gone"], ws), "")

    def test_main_copy_lock_files_are_left_alone(self):
        # covers: BO-4300d-2-iv
        # angle: boundary
        """Completion removes no lock in the main copy, none outside the refs, none in a ready one."""
        fx = self.interrupted()
        ws, main_copy = fx["ws"], fx["project"]
        kill_git_holding_ref_locks(ws, LOCKED_WS_REFS)
        kept = kill_git_holding_ref_locks(main_copy, ("refs/heads/main", "refs/remotes/origin/main"))
        for extra in (main_copy / ".git" / "packed-refs.lock", ws / ".git" / "not_a_ref.lock"):
            extra.write_bytes(b"")
            kept.append(extra)
        self.assert_completed(ensure(fx, SLUG))
        self.assertEqual([str(p) for p in kept if not p.is_file()], [], "a lock out of scope was removed")

        ready_lock = ws / ".git" / "refs" / "remotes" / "origin" / "someone_elses.lock"
        ready_lock.write_bytes(b"")
        again = ensure(fx, SLUG)["answer"]
        self.assertEqual(again.get("workspace_action"), "re-readied", again)
        self.assertTrue(ready_lock.is_file(), "a ready workspace's lock file was removed")
        self.assertEqual([str(p) for p in kept if not p.is_file()], [])


if __name__ == "__main__":
    unittest.main()
