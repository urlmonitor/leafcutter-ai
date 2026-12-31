"""
MODULE: kernel.graphs.planning.checks.trial_copy
GOAL: A throwaway copy of the authoring workspace, in the run's folder, that the store's
    scripts generate and check in.
BUSINESS CONTEXT: DK-900d-1. A check must neither delete a person's edits nor show them at a
    gate, so it never writes into the workspace.
ARCHITECTURE: Its own repository that borrows the workspace's git objects. The two stores are
    checked out from HEAD (what a person has not committed is not in them); every other file git
    does not ignore is copied, never linked, so no script can reach an original and a read-only
    file stops nothing. All of them: the validator imports the project's own packages and the
    rule check looks for any declared path. No git worktree, so the workspace's repository learns nothing about the copy.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import shutil
import stat
import time
from typing import Any

from kernel.graphs.planning import workspace

logger = logging.getLogger(__name__)

#: The copy's folder in the run's folder; short, so its paths grow little.
FOLDER = "t"
#: Files are copied side by side: a virus scanner holds each new file for a while.
_COPIERS = 16


def _remove(folder: Path) -> None:
    """Remove the copy; only the repository's own read-only files are made writable."""
    def writable(function: Any, path: str, error: BaseException) -> None:
        if ".git" not in Path(path).relative_to(folder).parts:
            raise error
        os.chmod(path, stat.S_IWRITE)
        function(path)

    if folder.exists():
        try:
            shutil.rmtree(folder, onexc=writable)
        except OSError as exc:
            logger.warning("cannot remove the trial copy %s: %s", folder, exc)
            raise


def _repository(root: Path, folder: Path) -> None:
    """Make an empty repository at the workspace's HEAD, borrowing its objects."""
    folder.mkdir(parents=True)
    workspace.git(folder, "init", "-q")
    workspace.git(folder, "config", "core.longpaths", "true")
    autocrlf = workspace.git_config(root, "core.autocrlf")
    if autocrlf:
        workspace.git(folder, "config", "core.autocrlf", autocrlf)
    objects = workspace.git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    workspace.write_text(folder / ".git" / "objects" / "info" / "alternates",
                         objects.strip() + "\n")
    workspace.git(folder, "update-ref", "HEAD",
                  workspace.git(root, "rev-parse", "HEAD").strip())
    workspace.git(folder, "read-tree", "HEAD")


def _copy(source: Path, target: Path) -> None:
    """Copy one file's content; the copy is writable whatever the original is."""
    try:
        shutil.copyfile(source, target)
    except OSError as exc:
        logger.warning("cannot copy %s for the check: %s", source, exc)
        raise


def _copy_the_rest(root: Path, folder: Path) -> int:
    """Copy every file outside the two stores that git does not ignore."""
    listed = workspace.git(
        root, "ls-files", "-z", "-co", "--exclude-standard", "--", ".",
        *(f":(exclude){store}" for store in workspace.STORES))
    pairs = [(root / relative, folder / relative)
             for relative in filter(None, listed.split("\0"))]
    pairs = [(source, target) for source, target in pairs
             if source.is_file() and not source.is_relative_to(folder)]
    for parent in {target.parent for _, target in pairs}:
        parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(_COPIERS) as pool:
        list(pool.map(_copy, *zip(*pairs, strict=True)) if pairs else ())
    return len(pairs)


@contextmanager
def trial_copy(root: Path, folder: Path, *, others: bool = True) -> Iterator[Path]:
    """Yield a copy of the workspace at ``folder``; remove it afterwards, also on failure.

    With ``others`` False the copy holds the two stores only.
    """
    _remove(folder)  # what a killed process left
    started = time.monotonic()
    try:
        _repository(root, folder)
        copied = _copy_the_rest(root, folder) if others else 0
        tracked = [store for store in workspace.STORES
                   if workspace.git(root, "ls-tree", "-d", "--name-only", "HEAD", "--", store)]
        if tracked:
            workspace.git(folder, "checkout", "-q", "HEAD", "--", *tracked)
        logger.info("trial copy of %s: %d copied files, %.1fs", root, copied,
                    time.monotonic() - started)
        yield folder
    finally:
        _remove(folder)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: The check runs in a copy of the workspace. (#DK-900d-1)
# - 2026-12-25 [python-coder]: Copies instead of hard links. (#DK-900d-1)
# - 2026-12-25 [python-coder]: Sixteen copiers; one took over two minutes on a busy machine.
#   (#DK-900d-1)
# - 2026-12-28 [python-coder]: A copy of the stores alone, for the build run's done mark.
#   (#ACD-600c-3)
# ====================================================================
