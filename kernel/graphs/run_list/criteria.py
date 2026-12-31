"""
MODULE: kernel.graphs.run_list.criteria
GOAL: Read the priority of acceptance criteria from committed content of a run's branch.
BUSINESS CONTEXT: BO-4600f-2. A priority read from an edited working tree or another branch
    would order the runs by something nobody approved.
ARCHITECTURE: Refs are read from the repository files, so no process is started per branch or
    workspace. All objects come from one `git cat-file --batch` process in the main checkout,
    which sees the workspaces' objects as alternates (DK-900e-2: the number of git processes
    does not grow with the runs). Nothing is fetched or written. The main line is used only
    when the branch cannot be found. A missing or damaged object spoils only the criteria that
    need it.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

logger = logging.getLogger(__name__)

_STORE = ("docs", "acceptance-criteria")
_MAIN_LINE = (("refs/remotes/origin/main", "origin/main"), ("refs/heads/main", "main"))
_PRIORITY = re.compile(rb"^priority:[ \t]*['\"]?([a-z]+)", re.MULTILINE)
_TIMEOUT_SECONDS = 30
#: A damaged object ends the reading process; after this many starts no more are made.
_MOST_STARTS = 8
_TREE_MODE = b"40000"


class CriteriaUnreadable(RuntimeError):
    """git or a repository file could not answer, so nothing is known about the criteria."""


@dataclass(frozen=True)
class Source:
    """A commit to read criteria from, and the name of the place."""

    commit: str
    place: str


@dataclass
class Reading:
    """What one commit says: stored priorities, and the ids that could not be read."""

    found: dict[str, str | None] = field(default_factory=dict)
    unreadable: set[str] = field(default_factory=set)


def _common_dir(folder: Path) -> Path | None:
    """Return the repository directory that holds a work tree's refs and objects, or None.

    Only `.git` in the folder itself counts: a repository around it is not the folder's.

    Raises:
        OSError: If a repository file cannot be read.
    """
    found = folder / ".git"
    if found.is_file():  # a linked work tree names its directory
        found = folder / found.read_text(encoding="utf-8").removeprefix("gitdir:").strip()
    if not found.is_dir():
        return None
    shared = found / "commondir"
    if shared.is_file():
        found = found / shared.read_text(encoding="utf-8").strip()
    return found.resolve()


class _Objects:
    """One `git cat-file --batch` process, asked one object at a time."""

    def __init__(self, repository: Path, alternates: Iterable[Path]) -> None:
        """Bind to a repository and the other object folders it may read."""
        self._command = ["git", "-C", str(repository), "cat-file", "--batch"]
        self._env = {key: value for key, value in os.environ.items() if key not in (
            "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")}
        self._env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
                         GIT_ALTERNATE_OBJECT_DIRECTORIES=os.pathsep.join(map(str, alternates)))
        self._process: subprocess.Popen[bytes] | None = None
        self._timer: threading.Timer | None = None
        self._starts = 0
        self._broken: set[str] = set()

    def _pipes(self) -> tuple[IO[bytes], IO[bytes]]:
        """Return the pipes of the running process, starting one if there is none."""
        if self._process is None:
            if self._starts >= _MOST_STARTS:
                message = "git ended too often while reading the criteria"
                raise CriteriaUnreadable(message)
            self._starts += 1
            try:
                self._process = subprocess.Popen(
                    self._command, env=self._env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError as exc:
                logger.warning("git cat-file cannot be started: %s", exc)
                raise CriteriaUnreadable(str(exc)) from exc
            self._timer = threading.Timer(_TIMEOUT_SECONDS, self._process.kill)
            self._timer.start()
        assert self._process.stdin is not None and self._process.stdout is not None
        return self._process.stdin, self._process.stdout

    def get(self, name: str) -> bytes | None:
        """Return the content of an object; None when the repository does not have it.

        Raises:
            CriteriaUnreadable: If git ends over it, as it does for a damaged object.
        """
        if name in self._broken:
            message = f"git cannot read {name}"
            raise CriteriaUnreadable(message)
        requests, answers = self._pipes()
        try:
            requests.write(f"{name}\n".encode())
            requests.flush()
            header = answers.readline().split()
            if header[-1:] == [b"missing"]:
                return None
            size = int(header[2]) if len(header) == 3 else -1
            body = answers.read(size + 1) if size >= 0 else b""
        except (OSError, ValueError) as exc:
            logger.warning("git cat-file failed at %s: %s", name, exc)
            header, size, body = [], -1, b""
        if size < 0 or len(body) != size + 1:
            logger.warning("git cannot read %s", name)
            self._broken.add(name)
            self.close()
            message = f"git cannot read {name}"
            raise CriteriaUnreadable(message)
        return body[:size]

    def close(self) -> None:
        """End the process, if one runs."""
        if self._process is None:
            return
        process, self._process = self._process, None
        try:
            process.communicate(timeout=_TIMEOUT_SECONDS)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            logger.warning("git cat-file did not end cleanly: %s", exc)
            process.kill()
        if self._timer is not None:
            self._timer.cancel()


class _Store:
    """The criteria files of commits; a folder shared by several commits is read once."""

    def __init__(self, objects: _Objects, wanted: Collection[str]) -> None:
        """Bind to the object reader and the ids that are asked for."""
        self._objects = objects
        self._wanted = frozenset(wanted)
        self._trees: dict[bytes, tuple[dict[str, str], bool]] = {}
        self._priorities: dict[str, tuple[str | None]] = {}

    def _entries(self, name: str, oid_bytes: int) -> list[tuple[bytes, bytes, bytes]]:
        """Return (mode, name, oid) of every entry of a tree."""
        data = self._objects.get(name)
        if data is None:
            message = f"the repository lacks {name}"
            raise CriteriaUnreadable(message)
        entries, at = [], 0
        while at < len(data):
            end = data.index(b"\0", at)
            mode, _, entry = data[at:end].partition(b" ")
            entries.append((mode, entry, data[end + 1:end + 1 + oid_bytes]))
            at = end + 1 + oid_bytes
        return entries

    def _files(self, oid: bytes) -> tuple[dict[str, str], bool]:
        """Return ({wanted id: blob}, whether every folder below this tree could be read)."""
        if oid not in self._trees:
            files: dict[str, str] = {}
            complete = True
            try:
                for mode, entry, child in self._entries(oid.hex(), len(oid)):
                    if mode == _TREE_MODE:
                        below, whole = self._files(child)
                        files.update(below)
                        complete = complete and whole
                        continue
                    stem, _, suffix = entry.decode("utf-8", "replace").rpartition(".")
                    if suffix == "yaml" and stem in self._wanted:
                        files[stem] = child.hex()
            except CriteriaUnreadable:  # logged where it failed
                complete = False
            self._trees[oid] = files, complete
        return self._trees[oid]

    def _priority(self, blob: str) -> str | None:
        """Return the priority a criteria file stores."""
        if blob not in self._priorities:
            body = self._objects.get(blob)
            if body is None:
                message = f"the repository lacks {blob}"
                raise CriteriaUnreadable(message)
            match = _PRIORITY.search(body)
            self._priorities[blob] = (match.group(1).decode("ascii") if match else None,)
        return self._priorities[blob][0]

    def read(self, commit: str, ac_ids: Collection[str]) -> Reading:
        """Return the priorities of these ids at a commit.

        Raises:
            CriteriaUnreadable: If the commit itself cannot be read.
        """
        oid_bytes = len(commit) // 2
        entries = self._entries(f"{commit}^{{tree}}", oid_bytes)
        for folder in _STORE:
            found = [oid for mode, name, oid in entries
                     if mode == _TREE_MODE and name == folder.encode()]
            if not found:
                return Reading()
            if folder != _STORE[-1]:
                entries = self._entries(found[0].hex(), oid_bytes)
        files, complete = self._files(found[0])
        reading = Reading()
        for ac_id in ac_ids:
            if ac_id not in files:
                if not complete:
                    reading.unreadable.add(ac_id)
                continue
            try:
                reading.found[ac_id] = self._priority(files[ac_id])
            except CriteriaUnreadable:  # logged where it failed
                reading.unreadable.add(ac_id)
        return reading


class CriteriaReader:
    """The criteria of one project, as committed on the branches its runs work on."""

    def __init__(self, project: Path) -> None:
        """Bind to the project's main checkout."""
        self.project = project
        self._objects: set[Path] = set()
        self._packed: dict[Path, dict[str, str]] = {}

    def _commit(self, repository: Path, ref: str) -> str | None:
        """Return the commit of a ref, or None when there is no such ref."""
        if (repository / "reftable").is_dir():
            message = f"the reftable refs of {repository} are not read"
            raise CriteriaUnreadable(message)
        if ".." in ref:
            return None
        loose = repository / ref
        if loose.is_file():
            return loose.read_text(encoding="utf-8").strip()
        if repository not in self._packed:
            packed = repository / "packed-refs"
            lines = packed.read_text(encoding="utf-8").splitlines() if packed.is_file() else []
            self._packed[repository] = {
                name: commit for commit, _, name in (line.partition(" ") for line in lines)}
        return self._packed[repository].get(ref)

    def source(self, branch: str | None, folders: Sequence[str]) -> Source | None:
        """Return where the criteria of a run are read, or None when nowhere.

        The branch in one of the run's workspace folders, else in the main checkout or its
        remote-tracking branch; the main line when the branch cannot be found.

        Raises:
            CriteriaUnreadable: If the repository cannot be read.
        """
        places: list[tuple[Path, str, str]] = []
        if branch:
            places += [(Path(folder), f"refs/heads/{branch}", branch) for folder in folders
                       if Path(folder).is_dir()]
            places += [(self.project, f"{prefix}/{branch}", branch)
                       for prefix in ("refs/heads", "refs/remotes/origin")]
        places += [(self.project, ref, name) for ref, name in _MAIN_LINE]
        try:
            if _common_dir(self.project) is None:
                message = f"{self.project} is no git repository"
                raise CriteriaUnreadable(message)
            for folder, ref, name in places:
                repository = _common_dir(folder)
                commit = None if repository is None else self._commit(repository, ref)
                if repository is not None and commit is not None:
                    self._objects.add(repository / "objects")
                    return Source(commit, name)
        except (OSError, ValueError) as exc:
            logger.warning("cannot read the refs for branch %s: %s", branch, exc)
            raise CriteriaUnreadable(str(exc)) from exc
        return None

    def read(self, wanted: dict[Source, set[str]]) -> dict[Source, Reading]:
        """Return what each source says about its ids, from one reading process.

        A source whose commit cannot be read has every one of its ids unreadable.
        """
        if not wanted:
            return {}
        objects = _Objects(self.project, sorted(self._objects))
        store = _Store(objects, set().union(*wanted.values()))
        readings = {}
        try:
            for source, ac_ids in wanted.items():
                try:
                    readings[source] = store.read(source.commit, ac_ids)
                except (CriteriaUnreadable, ValueError) as exc:
                    logger.warning("cannot read the criteria at %s: %s", source.place, exc)
                    readings[source] = Reading(unreadable=set(ac_ids))
        finally:
            objects.close()
        return readings


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: One reading process whatever the number of branches and
#   workspaces; a bad object spoils only what needs it. (#BO-4600f-2) (#DK-900e-2)
# - 2026-12-25 [python-coder]: Committed priorities, in batches, without a fetch.
#   (#BO-4600f-2)
# ====================================================================
