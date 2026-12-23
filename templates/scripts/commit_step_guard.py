#!/usr/bin/env python3
"""
MODULE: commit_step_guard
GOAL: The cross-process guard that makes the git write portion of commits in a shared
    workspace mutually exclusive, and nothing else (BO-1600a-1). Lives beside the
    commit step (commit_step_*.py siblings are deployed with it); the public entry
    point and CLI is git_write_guard.py.
BUSINESS CONTEXT: Parallel supervisors committing into one worktree once left a
    zero-byte loose object that corrupted the index. Only the git write portion is
    serialised; planning, editing and test runs stay parallel.
ARCHITECTURE: Stdlib only. An exclusive advisory lock (fcntl.flock, msvcrt.locking on
    Windows) on a file inside the workspace's git directory. The operating system drops
    the lock when the holding process ends, so a crashed holder strands nothing.
    Importable as the context manager ``git_write_guard(workspace)``.

DECISION HISTORY:
  - 2026-12-23 [python-coder/BO-1600a-1]: Created for BO-4500a-4-ii. OS file lock chosen
    over a lock-file-exists scheme so a killed holder cannot deadlock later callers.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt

_LOCK_NAME = "leafcutter_git_write.lock"


class GuardUnavailableError(OSError):
    """The guard's repository could not be found, so the guard cannot be taken."""

    def __init__(self, workspace: Path, detail: str) -> None:
        super().__init__(f"git-write guard unavailable for {workspace}: {detail}")


def _git_dir(workspace: Path) -> Path:
    """Return the absolute git directory of *workspace*'s repository."""
    try:
        proc = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=workspace, capture_output=True,
                              text=True, check=False)
    except OSError as exc:
        raise GuardUnavailableError(workspace, str(exc)) from exc
    if proc.returncode != 0:
        raise GuardUnavailableError(workspace, proc.stderr.strip())
    return Path(proc.stdout.strip())


def _lock(handle) -> None:
    """Block until the exclusive lock on *handle* is held."""
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    else:  # pragma: no cover - Windows
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)


def _unlock(handle) -> None:
    """Release the lock on *handle*."""
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    else:  # pragma: no cover - Windows
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def git_write_guard(workspace: str | Path) -> Iterator[None]:
    """Hold the workspace's git-write guard for the body; raise OSError if it cannot be taken."""
    path = _git_dir(Path(workspace)) / _LOCK_NAME
    try:
        handle = open(path, "a+b")  # noqa: SIM115 - closed in the finally below
    except OSError as exc:
        print(f"[git_write_guard] warning: cannot open {path}: {exc}", file=sys.stderr)
        raise
    try:
        try:
            _lock(handle)
        except OSError as exc:
            print(f"[git_write_guard] warning: cannot take {path}: {exc}", file=sys.stderr)
            raise
        try:
            yield
        finally:
            _unlock(handle)
    finally:
        handle.close()
