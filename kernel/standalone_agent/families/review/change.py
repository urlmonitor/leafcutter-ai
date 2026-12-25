"""
MODULE: kernel.standalone_agent.families.review.change
GOAL: Take the change under review from git: everything between the merge base of the named
    base and HEAD, and the working tree, including untracked files that git does not ignore.
BUSINESS CONTEXT: DK-700a-5. The runner takes the diff itself, so a caller cannot choose what
    is judged. Starting at the merge base keeps commits that only the base gained out of it.
ARCHITECTURE: Read-only git calls with fixed arguments: no external diff, no textconv, no
    renames, no index write. They use Popen, apart from the provider's subprocess.run boundary,
    so replacing that boundary never replaces the diff. Renames are shown as delete and add.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import subprocess
from typing import NoReturn

from kernel.standalone_agent.errors import fail_admission

Refusal = Callable[[str], NoReturn]
_SECONDS = 120
_GIT = ("git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
        "-c", "core.quotepath=false")
_DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color",
         "--ignore-submodules=none", "--submodule=short")
_PATCH = ("--full-index", "-U3", "--inter-hunk-context=0", "--src-prefix=a/", "--dst-prefix=b/")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
UNTRACKED = "untracked"
DELETED = "D"


@dataclass(frozen=True)
class FileDiff:
    """One changed file: its diff text and the line numbers a finding may point to.

    The lines are those of the new side inside the hunks; a deleted file has only old ones.
    """

    status: str
    text: str
    lines: frozenset[int]


def _run(workspace: Path, arguments: tuple[str, ...], fail: Refusal) -> tuple[int, str]:
    """One git call in ``workspace``: its exit code and standard output."""
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    try:
        with subprocess.Popen([*_GIT, *arguments], cwd=workspace, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            try:
                out, _ = process.communicate(timeout=_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                fail(f"git {arguments[0]} exceeded its time limit")
    except OSError as exc:
        fail(f"git could not start: {type(exc).__name__}")
    return process.returncode, out.decode("utf-8", "replace")


def _git(workspace: Path, arguments: tuple[str, ...], fail: Refusal) -> str:
    """The output of a git call that must succeed."""
    code, out = _run(workspace, arguments, fail)
    if code:
        fail(f"git {arguments[0]} failed (exit {code})")
    return out


def merge_base(workspace: Path, base: object, fail: Refusal = fail_admission) -> str:
    """The commit the change is measured from.

    Args:
        workspace: The resolved consumer workspace; it must be the root of a git work tree.
        base: The caller's ref.
        fail: How to refuse.

    Returns:
        str: The merge base of ``base`` and HEAD.
    """
    code, top = _run(workspace, ("rev-parse", "--show-toplevel"), fail)
    if code or Path(top.strip()).resolve() != workspace:
        fail("The workspace is not the root of a git work tree")
    if not isinstance(base, str) or not base.isprintable() or base.startswith("-") or not base:
        fail(f"base {base!r} is not a ref name")
    code, commit = _run(
        workspace, ("rev-parse", "--verify", "--quiet", "--end-of-options", f"{base}^{{commit}}"),
        fail)
    if code:
        fail(f"Unknown base '{base}': it is not a commit of this git repository")
    code, found = _run(workspace, ("merge-base", commit.strip(), "HEAD"), fail)
    if code:
        fail(f"base '{base}' and HEAD have no common ancestor")
    return found.strip()


def changed_paths(workspace: Path, start: str, fail: Refusal = fail_admission) -> dict[str, str]:
    """Each changed path with its status letter, or 'untracked'."""
    listed = _git(workspace, (*_DIFF, "--name-status", "-z", start, "--"), fail).split("\0")
    paths = dict(zip(listed[1::2], listed[0::2], strict=False))
    others = _git(workspace, ("ls-files", "--others", "--exclude-standard", "-z"), fail)
    paths.update({path: UNTRACKED for path in others.split("\0") if path})
    return dict(sorted(paths.items()))


def _new_file(workspace: Path, path: str, fail: Refusal) -> FileDiff:
    """An untracked file written as the diff that adds it."""
    try:
        data = (workspace / path).read_bytes()
    except OSError as exc:
        fail(f"Cannot read the untracked file '{path}': {type(exc).__name__}")
    head = f"diff --git a/{path} b/{path}\nnew file\n"
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        text = "\0"
    if "\0" in text:
        digest = hashlib.sha256(data).hexdigest()
        return FileDiff(UNTRACKED, f"{head}Binary file b/{path} (sha256 {digest})\n", frozenset())
    rows = text.split("\n")
    if rows[-1] == "":
        rows.pop()
    body = "".join(f"+{row}\n" for row in rows)
    hunk = f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(rows)} @@\n{body}"
    return FileDiff(UNTRACKED, head + hunk, frozenset(range(1, len(rows) + 1)))


def _hunk_lines(text: str, status: str) -> frozenset[int]:
    """The line numbers inside the hunks: of the old side for a deleted file."""
    first = 1 if status == DELETED else 3
    lines: set[int] = set()
    for hunk in _HUNK.finditer(text):
        start, count = hunk.group(first), hunk.group(first + 1)
        lines.update(range(int(start), int(start) + int(count or 1)))
    return frozenset(lines)


def _is_text(path: Path, fail: Refusal) -> bool:
    """True for an existing file that is UTF-8 text without a NUL byte."""
    if not path.is_file():
        return False
    try:
        data = path.read_bytes()
    except OSError as exc:
        fail(f"Cannot read the changed file '{path.name}': {type(exc).__name__}")
    return b"\0" not in data and data.decode("utf-8", "replace").encode("utf-8") == data


def _patch(workspace: Path, start: str, path: str, fail: Refusal) -> str:
    """The diff of one tracked path, as text whenever the file is text."""
    arguments = (*_DIFF, *_PATCH)
    text = _git(workspace, (*arguments, start, "--", path), fail)
    # An attribute such as -diff or binary hides a text file's lines from git, and from us.
    if "\nBinary files " in text and _is_text(workspace / path, fail):
        return _git(workspace, (*arguments, "--text", start, "--", path), fail)
    return text


def file_diffs(
    workspace: Path, start: str, paths: dict[str, str], fail: Refusal = fail_admission,
) -> dict[str, FileDiff]:
    """The diff of every changed path.

    Args:
        workspace: The resolved consumer workspace.
        start: The merge base.
        paths: The answer of changed_paths.
        fail: How to refuse.

    Returns:
        dict[str, FileDiff]: By path, in path order.
    """
    found = {}
    for path, status in paths.items():
        if status == UNTRACKED:
            found[path] = _new_file(workspace, path, fail)
            continue
        text = _patch(workspace, start, path, fail)
        found[path] = FileDiff(status, text, _hunk_lines(text, status))
    return found


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: New module. (#DK-700a-5)
# - 2026-12-25 [python-coder]: A text file git would call binary is diffed as text: an added
#   one marked -diff was neither sent nor named. (#DK-900b-2)
# ====================================================================
