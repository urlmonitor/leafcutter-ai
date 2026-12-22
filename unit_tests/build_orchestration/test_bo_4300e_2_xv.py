"""
MODULE: unit_tests/build_orchestration/test_bo_4300e_2_xv.py
AC: BO-4300e-2-xv -- the fetch before the unsent verdict prunes remote-tracking refs of branches
deleted on the hub, so a stale refs/remotes/origin/<branch> cannot hide unpushed commits.

Real git: a bare hub, a clone, a branch pushed then deleted on the hub, then a new local commit.
The maker's own ``unsent_work`` verdict must still count that commit as unsent.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "templates" / "scripts"


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_SYSTEM": os.devnull}
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _setup(root: Path, delete_on_hub: bool) -> tuple[Path, str]:
    hub = root / "hub.git"
    hub.mkdir()
    _git(hub, "init", "--bare", "-b", "main")
    ws = root / "ws"
    _git(root, "clone", str(hub), str(ws))
    _git(ws, "checkout", "-b", "main")
    (ws / "a.txt").write_text("a", encoding="utf-8")
    _git(ws, "add", "a.txt")
    _git(ws, "commit", "-m", "base")
    _git(ws, "push", "origin", "main")
    _git(ws, "checkout", "-b", "feat")
    (ws / "b.txt").write_text("b", encoding="utf-8")
    _git(ws, "add", "b.txt")
    _git(ws, "commit", "-m", "pushed")
    _git(ws, "push", "origin", "feat")
    if delete_on_hub:
        _git(hub, "branch", "-D", "feat")
    return ws, _git(ws, "rev-parse", "HEAD")


class TestStaleRemoteRefPruned(unittest.TestCase):
    def setUp(self) -> None:
        before = set(sys.modules)
        sys.path.insert(0, str(_SCRIPTS))
        self.addCleanup(self._forget_imports, before)
        import worktree_remove  # noqa: PLC0415
        self.mod = worktree_remove

    @staticmethod
    def _forget_imports(before: set[str]) -> None:
        """Drop the source-tree path and every maker module this test imported, so a later test that
        imports the DEPLOYED ``worktree_remove`` gets that copy, not this cached source copy."""
        sys.path.remove(str(_SCRIPTS))
        for name in set(sys.modules) - before:
            if name.startswith(("worktree", "leafcutter_sweep")):
                del sys.modules[name]

    def test_ac_xv_deleted_hub_branch_does_not_hide_unpushed_commit(self):
        # covers: BO-4300e-2-xv
        # angle: criterion
        """A branch deleted on the hub leaves a stale origin/<branch> at the tip; that work is no longer on the hub, so it is unsent."""
        with tempfile.TemporaryDirectory() as tmp:
            ws, head = _setup(Path(tmp), delete_on_hub=True)
            unsent, refusal = self.mod.unsent_work(ws)
            self.assertIsNone(refusal)
            self.assertIn(head, unsent["commits"])

    def test_ac_xv_control_branch_still_on_hub_counts_only_unpushed(self):
        # covers: BO-4300e-2-xv
        # angle: criterion
        """Negative control: with the hub branch alive, the pushed commit is sent, nothing is unsent."""
        with tempfile.TemporaryDirectory() as tmp:
            ws, _head = _setup(Path(tmp), delete_on_hub=False)
            unsent, refusal = self.mod.unsent_work(ws)
            self.assertIsNone(refusal)
            self.assertEqual(unsent["commits"], [])


if __name__ == "__main__":
    unittest.main()
