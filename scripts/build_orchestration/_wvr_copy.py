"""
MODULE: scripts/build_orchestration/_wvr_copy.py
GOAL: The throwaway copy of the code as written, outside the workspace: make it, point the test
    environment at it, remove it, and remove the copy a killed run left behind.
BUSINESS CONTEXT: TQ-500g-1-xxvii. A wrong version applied in the workspace could be committed as
    the fix when a run dies. Altered code therefore exists only in a copy; a failure to make the
    copy stops the work and is never answered by altering the workspace.
ARCHITECTURE: ``throwaway`` (one copy per step) and ``lazy`` (made only on first use). Files come
    from ``_wvr_copy_files``; git is a repository of its own that borrows the workspace's objects
    (``git clone --shared --no-checkout``) with its refs, HEAD, index and local settings, and a
    remote that reaches nothing. The place is recorded under
    ``<gate dir>/copies/<run id>.json`` BEFORE the copy is made; the folder carries a marker with
    the run id and a locked file that says its run is alive, and the repository lies in ``tree/repo``.
    ``tree/`` is removed first, so a removal that fails part-way keeps marker and lock.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from _cs_runs import _rmtree
from _wvg_progress import PROGRESS_ENV
from _wvr_copy_files import CopyError, copy, in_venv, plan, within
from _wvr_gate import atomic_write_bytes

__all__ = ["Copy", "CopyError", "lazy", "stuck_copies", "sweep", "throwaway"]

_LOG = logging.getLogger("wrong_version_runner")
_MARKER = "leafcutter-copy.json"
_LOCK = "owner.lock"
_NOWHERE = "leafcutter-copy-has-no-remote://nothing"
_GIT_PLACE_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")
_OWN_KEYS = ("core.repositoryformatversion", "core.bare", "core.worktree", "core.hookspath", "remote.", "include",
             "extensions.")
_STUCK: set[str] = set()  # what this process failed to remove
# A URL naming a local path: scheme and slashes, the path, then query or fragment.
_URL = re.compile(r"([A-Za-z][A-Za-z0-9+.-]+://(?:localhost)?/*)((?<=/)[A-Za-z]:[^?#]*|/[^?#]*)(.*)", re.DOTALL)


@dataclass
class Copy:
    """One copy: its repository root, the folders left out and, after removal, the path that stayed."""

    tree: Path
    left_out: list[str] = field(default_factory=list)
    stuck: str = ""


def _git(cwd: Path, *args: str, stdin: str | None = None, ok: tuple[int, ...] = (0,)) -> str:
    """Run git in *cwd*; return stdout.

    Raises:
        CopyError: When git cannot run or fails.
    """
    env = {k: v for k, v in os.environ.items() if k not in _GIT_PLACE_VARS}
    try:
        proc = subprocess.run(["git", *args], cwd=cwd, input=None if stdin is None else stdin.encode("utf-8"),
                              capture_output=True, timeout=600, env=env, check=False)  # bytes: no CRLF on Windows
    except (OSError, subprocess.TimeoutExpired) as exc:
        msg = f"the copy of the code as written could not be made: git {args[0]} could not run: {exc}"
        raise CopyError(msg) from exc
    if proc.returncode not in ok:
        msg = f"the copy of the code as written could not be made: git {args[0]} failed: {proc.stderr.decode('utf-8', 'replace').strip()[:300]}"
        raise CopyError(msg)
    return proc.stdout.decode("utf-8", "surrogateescape")


def _git_file(root: Path, name: str) -> Path:
    """The path of *name* inside the git directory of *root*."""
    return root / _git(root, "rev-parse", "--git-path", name).strip()


def _copy_refs(root: Path, tree: Path) -> None:
    """Give the copy the workspace's refs and HEAD."""
    updates, symbolic = [], []
    for line in _git(root, "for-each-ref", "--format=%(objectname)%09%(refname)%09%(symref)").splitlines():
        sha, ref, target = line.split("\t")
        if target:
            symbolic.append((ref, target))
        else:
            updates.append(f"update {ref} {sha}\n")
    _git(tree, "update-ref", "--stdin", stdin="".join(updates))
    head = _git(root, "symbolic-ref", "-q", "HEAD", ok=(0, 1)).strip()
    if head:
        symbolic.append(("HEAD", head))
    else:
        _git(tree, "update-ref", "--no-deref", "HEAD", _git(root, "rev-parse", "HEAD").strip())
    for ref, target in symbolic:
        _git(tree, "symbolic-ref", ref, target)


def _copy_settings(root: Path, tree: Path) -> None:
    """Give the copy the workspace's local git settings and exclude file, and a remote that reaches nothing."""
    listed = _git(root, "config", "--local", "--null", "--list")
    seen: set[str] = set()
    for item in filter(None, listed.split("\0")):
        key, _sep, value = item.partition("\n")
        if not key.startswith(_OWN_KEYS):
            _git(tree, "config", *(["--add"] if key in seen else ["--replace-all"]), key, value)
            seen.add(key)
    _git(tree, "config", "remote.origin.url", _NOWHERE)
    _git(tree, "config", "remote.origin.pushurl", _NOWHERE)
    if os.name == "nt":
        _git(tree, "config", "core.longpaths", "true")


def _copy_git(root: Path, tree: Path) -> None:
    """Make *tree* a repository of its own that borrows the objects of *root*."""
    _git(root, "clone", "--shared", "--no-checkout", "--quiet", str(root), str(tree))
    _git(tree, "remote", "remove", "origin")
    _copy_refs(root, tree)
    _copy_settings(root, tree)
    try:
        index = _git_file(root, "index")
        for source, name in [(index, "index"), *((p, p.name) for p in index.parent.glob("sharedindex.*"))]:
            if source.is_file():
                taken = source.stat()  # before the read: git judges "changed in the same second" by the index's time
                (tree / ".git" / name).write_bytes(source.read_bytes())
                os.utime(tree / ".git" / name, ns=(taken.st_atime_ns, taken.st_mtime_ns))
        exclude = _git_file(root, "info/exclude")
        if exclude.is_file():
            (tree / ".git" / "info").mkdir(exist_ok=True)
            (tree / ".git" / "info" / "exclude").write_bytes(exclude.read_bytes())
    except OSError as exc:
        msg = f"the copy of the code as written could not be made: {exc}"
        raise CopyError(msg) from exc


def _new_folder(run_id: str) -> Path:
    """A new, private folder: a scratch item when the scratch home is deployed, else a temp folder."""
    scripts = Path(__file__).resolve().parents[1]
    if (scripts / "scratch.py").is_file():
        if str(scripts) not in sys.path:
            sys.path.append(str(scripts))
        import scratch  # noqa: PLC0415 -- present only in a deployed tree

        return Path(scratch.new_item(run_id, "wrong-version-copy")).resolve()
    return Path(tempfile.mkdtemp(prefix="leafcutter_wvr_copy_")).resolve()


def _lock(path: Path) -> IO[bytes] | None:
    """Lock *path* for this process; ``None`` when another live process holds it. Freed when a process dies."""
    try:
        handle = open(path, "a+b")  # noqa: SIM115 -- held open for as long as the copy is used
    except OSError as exc:  # raised, never None: a file that cannot be opened is not a live run's
        _LOG.warning("the lock file %s could not be opened: %s", path, exc)
        raise
    try:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        _LOG.info("%s is held by a live run (%s)", path, exc)
        handle.close()
        return None
    except BaseException:  # anything else goes on to the caller, without an open handle
        handle.close()
        raise
    return handle


def _remove(folder: Path) -> str:
    """Remove a copy, ``tree/`` first: marker, lock and folder go only once it is gone. Return what stayed."""
    for part in (folder / "tree", folder):
        if part.exists():
            _rmtree(part)
        if part.exists():
            stayed = os.path.realpath(part)
            _STUCK.add(stayed)
            _LOG.warning("the throwaway copy could not be removed: %s", stayed)
            return stayed
    return ""


def stuck_copies() -> list[str]:
    """The copies this process tried to remove and that are still there."""
    return sorted(p for p in _STUCK if os.path.exists(p))


def sweep(gate_dir: Path) -> None:
    """Remove every recorded copy that carries its run's marker and that no live run owns."""
    for record in sorted((gate_dir / "copies").glob("*.json")):
        folder = None
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
            folder, run_id = Path(data["folder"]), data["run_id"]
            if folder.is_dir() and any(folder.iterdir()):
                marker = json.loads((folder / _MARKER).read_text(encoding="utf-8"))
                handle = _lock(folder / _LOCK) if marker.get("run_id") == run_id else None
                if handle is None:
                    continue
                handle.close()
            if not _remove(folder):
                record.unlink()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _LOG.warning("the copy recorded in %s was not removed: %s", record, exc)
            if folder is not None and folder.exists():
                _STUCK.add(os.path.realpath(folder))


def _in_copy(value: str, root: Path, tree: Path, keep: tuple[list[str], Path]) -> str:
    """The copy's counterpart of one absolute path inside the workspace (existing or not), else *value*.

    *keep* holds what stays: paths into a virtual environment that was left out of the copy, and the
    runner's gate folder itself, which holds the journal and is no part of the code.
    """
    if not os.path.isabs(value) or not within(value, root):
        return value
    venvs, gate_dir = keep
    rel = os.path.relpath(os.path.realpath(value), os.path.realpath(root))
    posix = Path(rel).as_posix()
    if os.path.realpath(value) == os.path.realpath(gate_dir) or any(posix == v or posix.startswith(v + "/") for v in venvs):
        return value
    return str(tree / rel) + (value[-1] if value.endswith(("/", os.sep)) else "")


def _repoint(value: str, root: Path, tree: Path, keep: tuple[list[str], Path]) -> str:
    """*value* re-pointed: a URL keeps scheme, slashes and query; anything else is read as a path list."""
    url = _URL.fullmatch(value)
    if url is None:
        return os.pathsep.join(_in_copy(p, root, tree, keep) for p in value.split(os.pathsep))
    head, path, tail = url.groups()
    moved = _in_copy(path, root, tree, keep)
    return value if moved == path else head + moved.replace(os.sep, "/") + tail


@contextlib.contextmanager
def _pointed_at(root: Path, tree: Path, keep: tuple[list[str], Path]) -> Iterator[None]:
    """Re-point the environment variables that name a place inside the workspace, for the test processes.

    Git's place variables are removed; every other value (URL, path, path list) is re-pointed. Only
    the gate's progress file stays: the runner itself appends to it while the copy is in use.
    """
    saved = dict(os.environ)
    for name, value in saved.items():
        if name in _GIT_PLACE_VARS:
            del os.environ[name]
        elif name != PROGRESS_ENV:
            moved = _repoint(value, root, tree, keep)
            if moved != value:
                os.environ[name] = moved
    try:
        yield
    finally:
        for name, value in saved.items():
            if os.environ.get(name) != value:
                os.environ[name] = value


def _outside(root: Path, run_id: str) -> Path:
    """Create the copy's folder outside *root*."""
    folder = _new_folder(run_id)
    if within(folder, root):
        _rmtree(folder)
        msg = f"the copy of the code as written could not be made: {folder} lies inside the workspace"
        raise CopyError(msg)
    return folder


@contextlib.contextmanager
def throwaway(root: Path, gate_dir: Path, node_projects: frozenset[str] | set[str] = frozenset()) -> Iterator[Copy]:
    """A copy of the code as written in *root*, removed however the block ends.

    Args:
        root: The workspace root; only read.
        gate_dir: ``<git-dir>/leafcutter/wrong-version-runs``.
        node_projects: Repo-relative folders of the vitest projects whose node_modules are needed.

    Raises:
        CopyError: When the copy cannot be made.
    """
    sweep(gate_dir)
    planned = plan(root, set(node_projects))
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}-{time.monotonic_ns()}"
    record = gate_dir / "copies" / f"{run_id}.json"
    try:
        folder = _outside(root, run_id)
    except OSError as exc:
        msg = f"the copy of the code as written could not be made: {exc}"
        raise CopyError(msg) from exc
    made = Copy(folder / "tree" / "repo", sorted(planned.left_out))
    handle = None
    try:
        try:  # marker and lock before the record: a concurrent sweep never sees an unowned new folder
            (folder / _MARKER).write_text(json.dumps({"run_id": run_id}), encoding="utf-8")
            handle = _lock(folder / _LOCK)
            record.parent.mkdir(parents=True, exist_ok=True)
            data = {"folder": str(folder), "run_id": run_id, "pid": os.getpid()}
            atomic_write_bytes(record, json.dumps(data).encode("utf-8"))
        except OSError as exc:
            msg = f"the copy of the code as written could not be made: {exc}"
            raise CopyError(msg) from exc
        _copy_git(root, made.tree)
        copy(root, made.tree, planned)
        venvs = [p for p in made.left_out if in_venv(root, p)]
        with _pointed_at(root, made.tree, (venvs, gate_dir)):
            yield made
    finally:
        if handle is not None:
            handle.close()
        made.stuck = _remove(folder)
        if not made.stuck:
            with contextlib.suppress(FileNotFoundError):
                record.unlink()


class Lazy:
    """A copy that is made on first use."""

    def __init__(self, stack: contextlib.ExitStack, root: Path, gate_dir: Path) -> None:
        self._stack, self._root, self._gate_dir = stack, root, gate_dir
        self._made: Copy | None = None

    def get(self) -> Copy:
        """The copy, made now if it was not yet."""
        if self._made is None:
            self._made = self._stack.enter_context(throwaway(self._root, self._gate_dir))
        return self._made


@contextlib.contextmanager
def lazy(root: Path, gate_dir: Path) -> Iterator[Lazy]:
    """At most one copy for the block, made only when asked for."""
    with contextlib.ExitStack() as stack:
        yield Lazy(stack, root, gate_dir)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: The copied index keeps the workspace index's time. (#TICKETLESS reason=dk-900b-1-build-run-gate-verdict)
# - 2026-12-24 [python-coder/TQ-500g-1-xxvii]: Created: altered code runs only in a throwaway copy
#   outside the workspace (user decision 2026-12-22).
# - 2026-12-25 [python-coder]: Review findings: tree/ is removed first, every copy that stays is remembered and named,
#   marker and lock precede the record, and every environment value into the workspace is re-pointed. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-25 [python-coder]: Second review: URL values keep scheme and slashes; only left-out virtual environments
#   and the gate folder itself keep a workspace path. (#fast-lane/TQ-500g-1-xxvii)
# ====================================================================
