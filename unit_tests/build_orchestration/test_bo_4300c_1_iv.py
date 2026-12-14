"""
MODULE: unit_tests/build_orchestration/test_bo_4300c_1_iv.py
AC: BO-4300c-1-iv -- A person's own git line-ending setting never makes a new workspace look changed
Real-subprocess proof against the DEPLOYED maker, with core.autocrlf=true in an isolated global git
config (GIT_CONFIG_GLOBAL) -- the developer's own ~/.gitconfig is never read or touched.

The stub build writes a tracked file with exactly its committed LF bytes, as a real install build
regenerates committed files. Under an unpinned autocrlf=true clone that file was checked out with CRLF,
so the build changed its size: git status (which trusts the cached size) then listed it as modified
while git diff (which compares normalised content) did not, and ensure refused VERIFY_FAILED tree_clean.

DECISION HISTORY
====================================================================
- 2026-12-01 [claude/fix-worktree-maker-pin-line-endings, BO-4300c-1-iv]: Created the red baseline
  for the consumer report of 2026-12-01 (VERIFY_FAILED tree_clean under core.autocrlf=true).
====================================================================
"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from unit_tests.build_orchestration.test_bo_4300c_1 import (
    MakerTestCase,
    _isolated_git_env,
    _run_git,
    build_project,
    ensure,
    git_out,
    location,
)

GENERATED = "INSTALLED_MARKER.txt"  # the stub build writes exactly "installed\n" here
COMMITTED = b"installed\n"


def _autocrlf_true_env(tmp: Path) -> dict[str, str]:
    """The isolated git env plus a global config that turns core.autocrlf on."""
    env = _isolated_git_env()
    cfg = tmp / "autocrlf-true.gitconfig"
    base = Path(env["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8")
    cfg.write_text(base + "[core]\n\tautocrlf = true\n", encoding="utf-8")
    return {"GIT_CONFIG_GLOBAL": str(cfg)}


class TestUserLineEndingConfig(MakerTestCase):
    def test_global_autocrlf_true_still_yields_a_clean_ready_workspace(self):
        # covers: BO-4300c-1-iv
        # angle: real_artifact
        """Global core.autocrlf=true + a build that rewrites a tracked file with its committed LF bytes:
        ensure answers ok, tree_clean is true, git status lists no tracked change, and the file holds LF.
        Must implement: the maker's clone pins its own line-ending config before checkout.
        WRONG VERSION caught: a clone that inherits the person's global core.autocrlf (CRLF checkout)."""
        fx = build_project(self.tmp)
        project = fx["project"]
        (project / GENERATED).write_bytes(COMMITTED)
        _run_git(["add", "-f", GENERATED], project)
        _run_git(["commit", "-q", "-m", "commit the build's generated file"], project)
        _run_git(["push", "-q", "origin", "main"], project)
        hostile = _autocrlf_true_env(self.tmp)

        control = self.tmp / "control"
        subprocess.run(["git", "clone", "-q", str(fx["hub"]), str(control)], check=True,
                       env={**_isolated_git_env(), **hostile}, capture_output=True)
        self.assertEqual((control / GENERATED).read_bytes(), b"installed\r\n",
                         "precondition: the global autocrlf=true must reach an unpinned clone")

        res = ensure(fx, "eol", extra_env=hostile)
        ans = res["answer"]
        self.assertEqual((ans.get("status"), res["exit_code"]), ("ok", 0), f"{ans} stderr={res['stderr'][-800:]!r}")
        self.assertIs(ans["checks"]["tree_clean"], True, ans)
        ws = Path(location(ans))
        status = git_out(["status", "--porcelain", "--untracked-files=no"], ws)
        self.assertEqual(status, "", "a fresh workspace must list no tracked change")
        self.assertEqual((ws / GENERATED).read_bytes(), COMMITTED)
        self.assertEqual((ws / "README.md").read_bytes().count(b"\r"), 0, "checkout must carry the hub's LF")


if __name__ == "__main__":
    unittest.main()
