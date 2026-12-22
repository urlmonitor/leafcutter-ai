"""Shared support for the TQ-700b-4 tests: a dirty git workspace and a before-and-after request.

The workspace is committed twice (B, then C, B an ancestor of C), then left with one uncommitted
edit to ``src/mod.py`` and one untracked ``notes.txt``. It also holds an ignored ``.venv`` whose
interpreter is a wrapper around the running python, so the workspace's resolved interpreter path
differs from every fallback; a checkout of B cannot hold that ``.venv``.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as G  # noqa: E402

TEST_FILE = "tests/test_ok.py"
BASE_TAG = "base-point"
MOD_PATH = "src/mod.py"
NOTES_PATH = "notes.txt"


def git(root: Path, *args: str) -> str:
    """``git -C root args`` stdout; a failure fails the setup or the probe loudly."""
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
    return proc.stdout


@dataclass
class Workspace:
    root: Path
    base_sha: str
    head_sha: str


def make_workspace(root: Path) -> Workspace:
    """Commit B and C, then leave one uncommitted edit and one untracked file."""
    G.make_project(root, {"test_ok.py": G.PASSING})
    (root / "src").mkdir()
    (root / MOD_PATH).write_text("VALUE = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n.venv/\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "B")
    base_sha = git(root, "rev-parse", "HEAD").strip()
    git(root, "tag", BASE_TAG)
    (root / MOD_PATH).write_text("VALUE = 2\n", encoding="utf-8")
    (root / "tests" / "test_more.py").write_text("def test_more():\n    assert True\n",
                                                 encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "C")
    head_sha = git(root, "rev-parse", "HEAD").strip()
    assert base_sha != head_sha and len(base_sha) == 40 and len(head_sha) == 40
    (root / MOD_PATH).write_text("VALUE = 3  # uncommitted edit\n", encoding="utf-8")
    (root / NOTES_PATH).write_bytes(b"untracked notes\r\n\x00bytes\n")
    wrapper = root / ".venv" / "bin" / "python"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return Workspace(root, base_sha, head_sha)


def snapshot(ws: Workspace) -> dict:
    """Everything the comparison must leave exactly as found."""
    root = ws.root
    return {
        "head": git(root, "rev-parse", "HEAD").strip(),
        "branch": git(root, "branch", "--show-current").strip(),
        "mod_bytes": (root / MOD_PATH).read_bytes(),
        "notes_bytes": (root / NOTES_PATH).read_bytes(),
        "status": git(root, "status", "--porcelain=v1", "--untracked-files=all"),
        "cached_diff": git(root, "diff", "--cached"),
        "stash": git(root, "stash", "list"),
        "worktrees": git(root, "worktree", "list", "--porcelain"),
        "branches": git(root, "branch", "--list", "--all"),
        "tags": git(root, "tag", "--list"),
    }


def compare_answer(layout: Path, ws: Workspace) -> tuple[dict, subprocess.CompletedProcess]:
    """Run the deployed step against the base tag; return the comparison answer and the process."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    proc = subprocess.run(
        [sys.executable, str(G.step_script(layout)), "--test-root", str(ws.root),
         "--paths", TEST_FILE, "--compare-base", BASE_TAG],
        capture_output=True, text=True, timeout=300, check=False, env=env)
    return G.one_object(proc), proc
