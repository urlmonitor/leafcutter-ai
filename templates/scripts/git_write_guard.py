#!/usr/bin/env python3
"""
MODULE: git_write_guard
GOAL: Public entry point of the cross-process git-write guard (BO-1600a-1): a CLI that
    runs a command inside the guard, and the importable context manager of the same name.
BUSINESS CONTEXT: Parallel supervisors committing into one worktree once left a
    zero-byte loose object that corrupted the index. Only the git write portion is
    serialised; planning, editing and test runs stay parallel.
ARCHITECTURE: Thin facade over commit_step_guard.py (the lock itself), which is deployed
    beside the commit step. Stdlib only.

CLI: git_write_guard.py --workspace DIR -- COMMAND [ARG ...]
    Takes the guard, runs COMMAND with the caller's stdout/stderr, releases the guard on
    every exit path and exits with COMMAND's exit code (2 usage, 3 guard unavailable).

DECISION HISTORY:
  - 2026-12-23 [python-coder/BO-1600a-1]: Created for BO-4500a-4-ii. Lock lives in
    commit_step_guard.py so the commit step's isolated copies carry it with their siblings.
"""

from __future__ import annotations

import subprocess
import sys

from commit_step_guard import GuardUnavailableError, git_write_guard

__all__ = ["GuardUnavailableError", "git_write_guard", "main"]


def main(argv: list[str] | None = None) -> int:
    """CLI entry: run COMMAND inside the guard and return its exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 4 or args[0] != "--workspace" or args[2] != "--":
        sys.stderr.write("usage: git_write_guard.py --workspace DIR -- COMMAND [ARG ...]\n")
        return 2
    workspace, command = args[1], args[3:]
    try:
        with git_write_guard(workspace):
            return subprocess.run(command, check=False).returncode
    except OSError as exc:
        print(f"[git_write_guard] {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
