#!/usr/bin/env python3
"""
MODULE: commit_step_operation
GOAL: Find the merge, cherry-pick or revert in progress in the workspace the shared
    commit step works in, work out what it brought in, refuse a call that would
    lose any of it, and stage the named files as the operation left them.
BUSINESS CONTEXT: KI-BO-20261222 -- a merge recorded with a partial file list had
    two parents, lost every unlisted file of main and was answered committed
    (BO-4500a-6, -i..-v). The step names what is missing and adds nothing.
ARCHITECTURE: Stdlib only; lives beside commit_changes.py, which calls it inside the
    git-write guard. "Brought in" is derived from HEAD and the operation's own commits
    with `git merge-tree --write-tree` (never from the index or the work tree) plus the
    files git records as unresolved. Fail closed: an operation whose result cannot be
    derived is refused, never treated as no operation. No file list is passed on a
    command line by the lookup.

DECISION HISTORY:
  - 2026-12-24 12:00 [python-coder/BO-4500a-6]: Created. merge-tree chosen over reading the
    staged entries, which miss a file put back to HEAD and count other callers' work.
    A named brought-in file without unstaged change takes the operation's staged mode
    and blob, so modes a filesystem cannot show and line endings survive. (#TICKETLESS reason=fast-lane-BO-4500a-6)
"""

from __future__ import annotations

import contextlib
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from commit_step_base import StepRefusal, git, git_out

# (file git keeps in the workspace's own git directory, the operation's name)
_MARKERS = (("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"))


class _UnderivableError(Exception):
    """What the operation brought in cannot be determined; the text says why."""

    def __init__(self, subject: str, problem: str = "") -> None:
        super().__init__(f"{subject} {problem}".strip())


def _nul_list(text: str) -> list[str]:
    """The non-empty entries of NUL-separated git output."""
    return [item for item in text.split("\0") if item]


class Operation(NamedTuple):
    """The operation in progress when the call started; ``name`` is None when there is none."""

    name: str | None = None
    brought_in: frozenset[str] = frozenset()
    unresolved: tuple[str, ...] = ()
    problem: str | None = None

    def require_usable(self, covered: list[str]) -> None:
        """Refuse an operation that cannot be read or still has unresolved files."""
        if self.problem is not None:
            raise StepRefusal("step_operation_unreadable", f"what the {self.name} in progress brought in could not be determined: {self.problem}")
        if self.unresolved:
            raise StepRefusal(
                "policy_operation_unresolved",
                f"the {self.name} in progress has unresolved files: {', '.join(self.unresolved)}; resolve them and mark them resolved",
                unresolved_paths=list(self.unresolved), missing_paths=self._missing(covered),
            )

    def require_complete(self, covered: list[str]) -> None:
        """Refuse a call whose files do not cover everything the operation brought in."""
        missing = self._missing(covered)
        if missing:
            raise StepRefusal(
                "policy_operation_paths_missing",
                f"a {self.name} is in progress and {len(missing)} file(s) it brought in are not named; name them too",
                missing_paths=missing,
            )

    def _missing(self, covered: list[str]) -> list[str]:
        """Brought-in files that are not in *covered*, sorted."""
        return sorted(self.brought_in - set(covered))


def _single_parent(root: Path, commit: str) -> str:
    """The one parent of *commit*; a merge or root commit has no unique result to apply."""
    proc = git(["rev-list", "--parents", "-n", "1", commit, "--"], root)
    if proc.returncode != 0:
        raise _UnderivableError(proc.stderr.strip())
    parents = proc.stdout.split()[1:]
    if len(parents) != 1:
        raise _UnderivableError(f"commit {commit}", f"has {len(parents)} parents, so its result is not unique")
    return parents[0]


def _merge_arguments(root: Path, name: str, incoming: list[str]) -> list[str]:
    """The ``merge-tree`` arguments that reproduce the operation's own result on HEAD."""
    if len(incoming) != 1:
        raise _UnderivableError(f"it names {len(incoming)} incoming commits,", "so its result is not unique")
    commit = incoming[0]
    if name == "merge":
        return ["--allow-unrelated-histories", "HEAD", commit]
    parent = _single_parent(root, commit)
    base, theirs = (parent, commit) if name == "cherry-pick" else (commit, parent)
    return [f"--merge-base={base}", "HEAD", theirs]


def _brought_in(root: Path, name: str, marker: Path) -> set[str]:
    """Every file the operation's own result changes against HEAD or leaves in conflict."""
    try:
        incoming = marker.read_text(encoding="utf-8").split()
    except (OSError, UnicodeError) as exc:
        raise _UnderivableError(marker.name, f"cannot be read: {exc}") from exc
    proc = git(["merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", *_merge_arguments(root, name, incoming)], root)
    output = _nul_list(proc.stdout)
    if proc.returncode not in (0, 1) or not output:  # 1 = the result has conflicts
        raise _UnderivableError(proc.stderr.strip())
    tree, conflicted = output[0], output[1:]
    changed = git(["diff-tree", "-r", "-z", "--name-only", "HEAD", tree], root)
    if changed.returncode != 0:
        raise _UnderivableError(changed.stderr.strip())
    return {*conflicted, *_nul_list(changed.stdout)}


def read_operation(root: Path) -> Operation:
    """Look for an operation in the work tree at *root* (a linked workspace has its own)."""
    git_dir = Path(git_out(["rev-parse", "--absolute-git-dir"], root).strip())
    found = next(((git_dir / file, name) for file, name in _MARKERS if (git_dir / file).exists()), None)
    if found is None:
        return Operation()
    marker, name = found
    records = _nul_list(git_out(["ls-files", "-u", "-z"], root))
    unresolved = tuple(sorted({record.split("\t", 1)[1] for record in records}))
    try:
        files = _brought_in(root, name, marker)
    except _UnderivableError as exc:
        return Operation(name, unresolved=unresolved, problem=str(exc))
    return Operation(name, frozenset(files | set(unresolved)), unresolved)


@contextlib.contextmanager
def naming_operation(name: str | None) -> Iterator[None]:
    """Put ``operation`` on every refusal raised after the step has looked for one."""
    try:
        yield
    except StepRefusal as refusal:
        refusal.fields.setdefault("operation", name)
        raise
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, RuntimeError) as exc:
        if name is None:
            raise
        raise StepRefusal("step_vcs_error", f"unexpected error: {exc!r}", operation=name) from exc


def _staged_entries(root: Path, wanted: set[str]) -> dict[str, str]:
    """path -> ``<mode> <blob>`` the shared index holds (stage 0) for the *wanted* paths."""
    entries: dict[str, str] = {}
    for record in _nul_list(git_out(["ls-files", "-s", "-z"], root)):
        meta, path = record.split("\t", 1)
        mode, blob, stage = meta.split()
        if stage == "0" and path in wanted:
            entries[path] = f"{mode} {blob}"
    return entries


def stage_named(root: Path, env: dict, operation: Operation, names: list[str]) -> None:
    """Add *names* to the private index named by *env*.

    A brought-in file starts from the entry the operation staged for it; only one with
    an unstaged change (or no staged entry) is then re-read from the work tree.
    """
    entries = _staged_entries(root, set(names) & operation.brought_in) if operation.brought_in else {}
    edited: set[str] = set()
    if entries:
        literal = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
        edited = set(_nul_list(git_out(["diff", "--no-renames", "--name-only", "-z", "--", *entries], root, literal)))
        info = "".join(f"{entry}\t{path}\0" for path, entry in entries.items())
        proc = git(["update-index", "-z", "--index-info"], root, env, stdin=info)
        if proc.returncode != 0:
            raise StepRefusal("step_vcs_error", f"git update-index failed: {proc.stderr.strip()}")
    rest = [path for path in names if path not in entries or path in edited]
    if rest:
        git_out(["update-index", "--add", "--remove", "--", *rest], root, env)
