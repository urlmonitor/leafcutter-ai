"""
MODULE: kernel.graphs.workspace_steps.tree
GOAL: The one owner of what the run does to its workspace: the branch and HEAD it may work
    on, the ledger of the files it wrote, and writing and taking back those files.
BUSINESS CONTEXT: DK-900b-1. A person's files are never lost and never committed by a build:
    the commit holds exactly what the run wrote, and any other change stops the run.
ARCHITECTURE: The ledger (<run>/ledger.json) holds the branch and HEAD the run works on and,
    for each path the run writes, the content digests it may have. It is written BEFORE the
    file, so a killed process leaves no file the run cannot tell from a person's. git is run
    with argument lists and no shell.
"""

# criterion: DK-900b-1-x
from __future__ import annotations

from collections.abc import Iterable
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
from typing import Any

from kernel.graphs.workspace_steps.env import StageStop
from kernel.persistence.fsutil import atomic_write_bytes
from kernel.standalone_agent.families.build_paths import is_plain_relative, resolves_as_written

logger = logging.getLogger(__name__)

PROTECTED_BRANCHES = ("main", "master")
_NEVER_WRITTEN = frozenset({".git", ".leafcutter"})
_GIT_SECONDS = 300
#: The claim line of a requirement record; the group is what follows the value.
_CLAIMED = re.compile(
    rb"""work_status:[ \t]*["']?in_progress["']?((?:[ \t]+#[^\r\n]*)?[ \t]*\r?\n?)\Z""")
_CHANGED = ("the workspace holds changes this run did not make; commit, stash or remove them "
            "and continue the run: {paths}")
_REWRITTEN = ("these files of the run were changed by someone else; nothing of them is "
              "committed or removed until they are as the run left them: {paths}")


def git_result(workspace: Path, *args: str,
               index: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run one git command in the workspace; a command that cannot run stops the run.

    With ``index``, git works on that index file instead of the workspace's own.
    """
    environment = None if index is None else {**os.environ, "GIT_INDEX_FILE": str(index)}
    try:
        return subprocess.run(
            ["git", "-C", str(workspace), "-c", "core.quotepath=false", *args],
            capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            timeout=_GIT_SECONDS, check=False, env=environment)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git %s did not run in %s: %s", args[0], workspace, exc)
        raise StageStop("workspace", kind="workspace", code="git_unavailable",
                        remedy=f"git {args[0]} could not run in {workspace}: {exc}") from exc


def git(workspace: Path, *args: str, index: Path | None = None) -> str:
    """Return the output of a git command that must succeed."""
    done = git_result(workspace, *args, index=index)
    if done.returncode != 0:
        raise StageStop(
            "workspace", kind="workspace", code="git_failed",
            remedy=f"git {args[0]} failed in {workspace}: {done.stderr.strip()[-600:]}")
    return done.stdout


def index_with(workspace: Path, index: Path, names: Iterable[str]) -> None:
    """Make a private index file that holds HEAD and the given new, empty files."""
    index.parent.mkdir(parents=True, exist_ok=True)
    git(workspace, "read-tree", "HEAD", index=index)
    empty = git(workspace, "hash-object", "--stdin").strip()
    for name in names:
        git(workspace, "update-index", "--add", "--cacheinfo", f"100644,{empty},{name}",
            index=index)


def current_branch(workspace: Path, node: str) -> str:
    """Return the branch the workspace is on; refuse a detached HEAD and a default branch."""
    branch = git(workspace, "branch", "--show-current").strip()
    if not branch:
        raise StageStop(node, kind="workspace", code="detached_head",
                        remedy=f"{workspace} is on no branch; a build run needs its own branch")
    default = git_result(workspace, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    named = default.stdout.strip().removeprefix("origin/") if default.returncode == 0 else ""
    if branch in (*PROTECTED_BRANCHES, named):
        raise StageStop(node, kind="workspace", code="on_default_branch", remedy=(
            f"{workspace} is on {branch}; a build run never works on the default branch"))
    return branch


def head(workspace: Path) -> str:
    """Return the commit HEAD names."""
    return git(workspace, "rev-parse", "HEAD").strip()


def status(workspace: Path) -> dict[str, str]:
    """Return every changed or untracked, not ignored path with its two-letter status."""
    out = git(workspace, "status", "--porcelain", "-z", "-uall", "--no-renames")
    return {entry[3:]: entry[:2] for entry in out.split("\0") if entry}


def read_bytes(path: Path) -> bytes | None:
    """Return a file's bytes, or None if there is no file."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("cannot read %s: %s", path, exc)
        raise


def write_bytes(path: Path, data: bytes) -> None:
    """Write a file of the run's own folders or one the ledger already names."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, data)
    except OSError as exc:
        logger.warning("cannot write %s: %s", path, exc)
        raise


def digest(data: bytes | None) -> str | None:
    """Return the sha256 of a file's bytes, or None for an absent file."""
    return None if data is None else hashlib.sha256(data).hexdigest()


def tracked(workspace: Path, path: str) -> bool:
    """Whether HEAD holds the path."""
    return bool(git(workspace, "ls-tree", "-z", "HEAD", "--", path))


def _inside(workspace: Path, path: str) -> bool:
    """Whether the path names exactly one plain file of the workspace, outside git and installs.

    The run's own code steps also write the requirement record, so the canonical stores are
    closed to proposals (author_steps) and not here.
    """
    return (is_plain_relative(path) and resolves_as_written(workspace, path)
            and not _NEVER_WRITTEN & set(path.casefold().split("/")))


class Ledger:
    """What one run may find changed in its workspace."""

    def __init__(self, run_dir: Path, workspace: Path) -> None:
        """Bind the ledger file of a run to its workspace."""
        self.file = run_dir / "ledger.json"
        self.workspace = workspace

    def _load(self) -> dict[str, Any]:
        data = read_bytes(self.file)
        if data is None:
            raise StageStop("workspace", kind="workspace", code="ledger_missing", remedy=(
                f"{self.file} is missing, so the run cannot tell its own files"))
        return json.loads(data)

    def _save(self, data: dict[str, Any]) -> None:
        write_bytes(self.file, json.dumps(data, indent=2).encode("utf-8"))

    def begin(self, branch: str) -> None:
        """Remember the branch and HEAD of a start; the start checks the tree is clean."""
        self._save({"branch": branch, "head": head(self.workspace), "owned": {}})

    def current(self, path: str) -> str | None:
        """Return the digest of a workspace file as it is now."""
        return digest(read_bytes(self.workspace / path))

    def owned(self) -> list[str]:
        """Return the paths the run wrote or had its own code steps write."""
        return sorted(self._load()["owned"])

    def branch(self) -> str:
        """Return the branch the run works on."""
        return self._load()["branch"]

    def foreign(self) -> list[str]:
        """Return the changed files of the workspace the run did not write."""
        return sorted(set(status(self.workspace)) - set(self._load()["owned"]))

    def rewritten(self) -> list[str]:
        """Return the files of the run that somebody changed or removed since."""
        owned = self._load()["owned"]
        return sorted(path for path, allowed in owned.items()
                      if self.current(path) not in allowed)

    def theirs(self) -> list[str]:
        """Return the files that are not the run's and differ from the run's HEAD."""
        committed = git(self.workspace, "diff", "--name-only", "-z", "--no-renames",
                        self.head(), "HEAD", "--")
        found = {name for name in committed.split("\0") if name} | set(self.foreign())
        return sorted(found - set(self._load()["owned"]))

    def staged_claim(self, path: str) -> bool:
        """Whether the git index still holds a claim in the record."""
        staged = git_result(self.workspace, "show", f":{path}")
        return staged.returncode == 0 and any(
            _CLAIMED.match(line.encode("utf-8")) for line in staged.stdout.splitlines(True))

    def release_claim(self, path: str) -> bool:
        """Release the claim in a record somebody edited since, keeping every other edit.

        Returns:
            bool: True when the record no longer holds the claim; False when its claim line
                cannot be told, and the file is left as it is.
        """
        if not _inside(self.workspace, path):
            return False
        data = read_bytes(self.workspace / path)
        if data is None:  # a removed record claims nothing
            return True
        lines = data.splitlines(keepends=True)
        found = [at for at, line in enumerate(lines) if line.startswith(b"work_status:")]
        if len(found) != 1:
            return False
        claimed = _CLAIMED.match(lines[found[0]])
        if claimed is None:
            return b"in_progress" not in lines[found[0]]
        lines[found[0]] = b"work_status: todo" + claimed.group(1)
        write_bytes(self.workspace / path, b"".join(lines))
        return True

    def head(self) -> str:
        """Return the commit the run's branch should be at."""
        return self._load()["head"]

    def moved_to(self, commit: str) -> None:
        """Record a commit the run's own step made."""
        self._save({**self._load(), "head": commit})

    def on_branch(self, node: str) -> None:
        """Require the branch of the start and the HEAD the run left.

        Raises:
            StageStop: If the workspace is on another branch or somebody committed.
        """
        data = self._load()
        branch = current_branch(self.workspace, node)
        if branch != data["branch"]:
            raise StageStop(node, kind="workspace", code="branch_changed", remedy=(
                f"the workspace is on {branch}; the run was started on {data['branch']}"))
        now = head(self.workspace)
        if now != data["head"]:
            raise StageStop(node, kind="workspace", code="head_moved", remedy=(
                f"{branch} is at {now[:12]} but the run left it at {data['head'][:12]}; "
                "the run does not carry commits it did not make"))

    def verify(self, node: str) -> None:
        """Require the branch and no change the run did not make.

        Raises:
            StageStop: Naming the files.
        """
        self.on_branch(node)
        rewritten = self.rewritten()
        if rewritten:
            raise StageStop(node, kind="workspace", code="run_files_changed",
                            remedy=_REWRITTEN.format(paths=", ".join(rewritten)))
        others = self.foreign()
        if others:
            raise StageStop(node, kind="workspace", code="foreign_changes",
                            remedy=_CHANGED.format(paths=", ".join(others)))

    def _writable(self, node: str, path: str, data: dict[str, Any], new: str | None) -> None:
        """Refuse a path whose present content the run would destroy."""
        reason = None
        current = self.current(path)
        if not _inside(self.workspace, path):
            reason = "is not a path a build may write"
        elif path in data["owned"]:
            if current not in (*data["owned"][path], new):
                reason = "was changed by someone else after the run wrote it"
        elif current is not None and not tracked(self.workspace, path):
            reason = "exists and git does not track it"
        elif current is None and tracked(self.workspace, path):
            reason = "was removed by someone else"
        elif current is None and git_result(
                self.workspace, "check-ignore", "-q", "--", path).returncode == 0:
            reason = "is ignored by git, so it could never be committed"
        elif path in status(self.workspace):
            reason = "has changes the run did not make"
        if reason:
            raise StageStop(node, kind="workspace", code="file_not_writable",
                            remedy=f"the run will not write {path}: it {reason}")

    def write(self, node: str, path: str, content: bytes) -> None:
        """Write one file of the build: ledger first, then the file.

        Raises:
            StageStop: If the branch moved or the write would destroy a person's content.
        """
        self.on_branch(node)
        data = self._load()
        new = digest(content)
        self._writable(node, path, data, new)
        data["owned"][path] = [self.current(path), new]
        self._save(data)
        write_bytes(self.workspace / path, content)
        data["owned"][path] = [new]
        self._save(data)

    def adopt(self, paths: Iterable[str]) -> None:
        """Take over files a code step of the run has just written itself."""
        data = self._load()
        for path in paths:
            data["owned"][path] = [self.current(path)]
        self._save(data)

    def take_back(self, node: str, paths: Iterable[str]) -> list[str]:
        """Undo the run's own writes; a file somebody changed since is left and returned."""
        self.on_branch(node)
        data = self._load()
        left = []
        for path in paths:
            if path not in data["owned"]:
                continue
            if self.current(path) not in data["owned"][path]:
                left.append(path)
                continue
            if tracked(self.workspace, path):
                git(self.workspace, "checkout", "-q", "HEAD", "--", path)
            else:
                (self.workspace / path).unlink(missing_ok=True)
            del data["owned"][path]
            self._save(data)
        return left


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Branch and HEAD guard and the write-ahead ledger of the run's
#   files; anything else changed stops the run. (#DK-900b-1)
# - 2026-12-25 [python-coder]: A cancel releases the claim in a record a person edited.
#   (#DK-900b-1-ii)
# - 2026-12-31 [python-coder]: git can run on a private index, and index_with builds one from
#   HEAD plus new empty files for the folder check of a start. (#DK-900b-1-x)
# - 2027-01-02 [python-coder]: Moved here from build_run, for the test block. (#DK-1300a-1)
# ====================================================================
