"""
MODULE: kernel.graphs.build_run.file_choice.git_read
GOAL: Read commits and blobs of the repository a folder lies in, and say clearly when that
    is not possible.
BUSINESS CONTEXT: DK-900b-6-i. A wrong folder or revision must end with a message; an empty
    answer would look like a requirement without files.
ARCHITECTURE: git is run with argument lists and no shell. Variables such as GIT_DIR, which a
    git hook hands down, are left out, so the named folder alone decides the repository.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess

logger = logging.getLogger(__name__)

#: Would point git at another repository than the named folder.
_REDIRECTS = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_NAMESPACE",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_GRAFT_FILE",
    "GIT_SHALLOW_FILE", "GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS"})


class GitReadError(RuntimeError):
    """git did not give what was asked for."""


def _command(folder: Path | str, *args: str) -> list[str]:
    """The git command line for a folder."""
    return ["git", "-C", str(folder), *args]


def _environment() -> dict[str, str]:
    """This process's variables without those that name another repository."""
    return {name: value for name, value in os.environ.items() if name not in _REDIRECTS}


def run_git(folder: Path | str, *args: str, stdin: str | None = None) -> str:
    """Run one git command in the folder and return what it printed."""
    try:
        done = subprocess.run(
            _command(folder, *args), capture_output=True, check=True, env=_environment(),
            input=None if stdin is None else stdin.encode("utf-8"))
    except subprocess.CalledProcessError as exc:
        reason = exc.stderr.decode("utf-8", "replace").strip()
        message = f"git {args[0]} failed in {folder}: {reason}"
        raise GitReadError(message) from exc
    except OSError as exc:
        message = f"git did not start in {folder}: {exc}"
        raise GitReadError(message) from exc
    return done.stdout.decode("utf-8", "replace")


def top_folder(folder: Path | str) -> str:
    """The top of the repository the folder lies in."""
    return run_git(folder, "rev-parse", "--show-toplevel").strip()


def commit_of(folder: Path | str, rev: str) -> str:
    """The full id of the commit a revision names."""
    message = f"there is no commit '{rev}' in {folder}"
    if not rev or rev.startswith("-"):
        raise GitReadError(message)
    try:
        return run_git(folder, "rev-parse", "--verify", f"{rev}^{{commit}}").strip()
    except GitReadError as exc:
        raise GitReadError(message) from exc


class BlobReader:
    """One running 'git cat-file --batch' that hands out blobs by sha."""

    def __init__(self, folder: Path | str) -> None:
        """Start git in the folder."""
        try:
            self._process = subprocess.Popen(
                _command(folder, "cat-file", "--batch"), env=_environment(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        except OSError as exc:
            message = f"git cat-file did not start in {folder}: {exc}"
            raise GitReadError(message) from exc

    def read(self, sha: str) -> bytes:
        """Return the content of one blob."""
        message = f"git cannot read object {sha}"
        source, sink = self._process.stdout, self._process.stdin
        if source is None or sink is None:
            raise GitReadError(message)
        sink.write(sha.encode("ascii") + b"\n")
        sink.flush()
        header = source.readline().split()
        if len(header) != 3:
            raise GitReadError(message)
        data = source.read(int(header[2]))
        source.read(1)
        return data

    def __enter__(self) -> BlobReader:
        """Enter the context."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the pipes and wait for git to end."""
        self._process.communicate()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Split from snapshot.py; failures carry git's own reason.
#   (#DK-900b-6-i)
# ====================================================================
