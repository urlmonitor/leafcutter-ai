"""
MODULE: scripts/build_orchestration/_wvr_changes.py
GOAL: The one list of files the work changed against the base commit, for the fix
    undone and the derived scope of the wrong-version runner.
BUSINESS CONTEXT: TQ-500g-1-x / -xxvii. The list must describe the state that was
    copied: a commit or a revert in the workspace after the copy must not change it,
    and an edit made in the same second as git's last index write must not be missed.
    Listing must not read every unchanged file either (DK-900b-1).
ARCHITECTURE: ``pinned_commit`` names the base commit BEFORE the copy;
    ``copy_changes`` lists the copy, which nothing else edits, with one ``git diff``.
    A copied file keeps size and modification time but not inode or creation time, so
    git compares only the former, against an index that keeps the workspace index's
    time (``_wvr_copy``): its same-second protection still holds. An edit that leaves
    size and modification time exactly as they were is not seen. Standard library only.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

_LOG = logging.getLogger("wrong_version_runner")
_UNREADABLE = (OSError, UnicodeDecodeError, subprocess.TimeoutExpired)
_COPY_SETTINGS = ("-c", "core.checkStat=minimal", "-c", "core.trustctime=false", "-c", "core.fsmonitor=false")


def git_bytes(root: Path, *args: str) -> bytes:
    """Run git in *root* and return raw stdout bytes (raises ``OSError`` on failure)."""
    try:
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"git {' '.join(args)} could not run: {exc}"
        raise OSError(msg) from exc
    if proc.returncode != 0:
        msg = f"git {' '.join(args)} failed: {proc.stderr.decode('utf-8', 'replace').strip()[:300]}"
        raise OSError(msg)
    return proc.stdout


class DiffCache:
    """The one ``git diff --name-status`` of a run, read at most once and shared (TQ-500g-1-x).

    A failure is cached too, so every later reader sees the same error and git is not run again.
    """

    def __init__(self, root: Path, base_ref: str, settings: tuple[str, ...] = ()) -> None:
        """*settings* are ``git -c`` options for the listing."""
        self.root, self.base_ref, self.settings = root, base_ref, settings
        self._done = False
        self._value: list[tuple[str, str]] = []
        self._error: Exception | None = None

    def get(self) -> list[tuple[str, str]]:
        """Return ``[(status, path)]`` of the working tree against the base ref (``--no-renames``).

        Raises:
            OSError, UnicodeDecodeError, subprocess.TimeoutExpired: When git or the decoding fails.
        """
        if not self._done:
            self._done = True
            try:
                self._value = self._listed()
            except _UNREADABLE as exc:
                self._error = exc
        if self._error is not None:
            raise self._error
        return self._value

    def _listed(self) -> list[tuple[str, str]]:
        """Ask git once."""
        raw = git_bytes(self.root, *self.settings, "--no-optional-locks", "diff", "--name-status", "-z", "--no-renames",
                        self.base_ref, "--")
        tokens = raw.decode("utf-8").split("\0")
        return list(zip(tokens[0::2], tokens[1::2]))

    def read_now(self) -> DiffCache:
        """Read at this moment; a failure is kept for the readers. Returns itself."""
        try:
            self.get()
        except _UNREADABLE as exc:
            _LOG.warning("the files changed since %s could not be listed: %s", self.base_ref, exc)
        return self


def pinned_commit(root: Path, base_ref: str) -> str:
    """The commit *base_ref* names now; a ref that names none is kept, so its readers report it by name."""
    try:
        return git_bytes(root, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}").decode("ascii").strip()
    except OSError as exc:
        _LOG.warning("the base ref %r names no commit: %s", base_ref, exc)
        return base_ref


def copy_changes(tree: Path, base_ref: str) -> DiffCache:
    """List the copy *tree* now, before anything runs in it."""
    return DiffCache(tree, base_ref, _COPY_SETTINGS).read_now()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: DiffCache moved here from _wvr_scope; the base commit is pinned before the
#   copy and the list is read from the copy. (#TICKETLESS reason=dk-900b-1-build-run-gate-verdict)
