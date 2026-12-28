"""
MODULE: scripts/build_orchestration/_wvr_copy_files.py
GOAL: Decide which files of the workspace go into the throwaway copy, refuse when the ignored
    ones are over the size limit, and copy them byte for byte.
BUSINESS CONTEXT: TQ-500g-1-xxvii. Altered code is applied and run only in a copy outside the
    workspace, so the copy must hold what a test needs: every tracked and untracked file and the
    ignored ones (settings, generated folders, .env), without virtual environments and caches,
    node_modules only for the vitest projects in scope. 2 GB of ignored content is the default
    limit (user decision 2026-12-22).
    Known limit: a tracked relative link that points outside the workspace is remade with an absolute
    target, so git in the copy shows it as changed.
ARCHITECTURE: ``plan`` lists and measures (git ls-files plus a walk), ``copy`` writes. No link in
    the copy leads into the workspace: a link to a place inside it is made again inside the copy,
    and replaced by the content when it cannot be made. Standard library only.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

_LOG = logging.getLogger("wrong_version_runner")
LIMIT_ENV = "LEAFCUTTER_WRONG_VERSION_COPY_LIMIT_MB"
DEFAULT_LIMIT_MB = 2048
_THREADS = 8  # one at a time took over 180 s for 20,000 files on Windows, eight under 20 s
_MB = 1024 * 1024
_CACHES = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
_VENVS = frozenset({".venv", "venv"})
_PRIVATE = frozenset({".leafcutter/wrong-version", ".leafcutter/paused_runs"})


class CopyError(Exception):
    """The throwaway copy cannot be made; ``str(exc)`` is the reason the work does not pass."""


@dataclass
class Plan:
    """What goes into the copy: files and folders (repo-relative POSIX) and what was left out."""

    paths: list[str] = field(default_factory=list)
    left_out: set[str] = field(default_factory=set)


def limit_bytes() -> int:
    """The size limit on the ignored files that are copied.

    Raises:
        CopyError: When the environment variable is set to anything but a whole number.
    """
    raw = os.environ.get(LIMIT_ENV)
    if raw is None:
        return DEFAULT_LIMIT_MB * _MB
    if not raw.strip().isdecimal():
        msg = f"the copy was not made: {LIMIT_ENV} must be a whole number of megabytes, not {raw!r}"
        raise CopyError(msg)
    return int(raw.strip()) * _MB


def _listed(root: Path, *args: str) -> list[str]:
    """The NUL-separated paths of one ``git ls-files`` call in *root*."""
    try:
        proc = subprocess.run(["git", "ls-files", "-z", *args], cwd=root, capture_output=True, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        msg = f"the files to copy could not be listed: {exc}"
        raise CopyError(msg) from exc
    if proc.returncode != 0:
        msg = f"the files to copy could not be listed: {proc.stderr.decode('utf-8', 'replace').strip()[:300]}"
        raise CopyError(msg)
    return [os.fsdecode(p) for p in proc.stdout.split(b"\0") if p]


def is_link(path: Path) -> bool:
    """True for a symbolic link or a Windows junction."""
    junction = getattr(os.path, "isjunction", None)
    return os.path.islink(path) or bool(junction and junction(path))


def _left_out(root: Path, rel: str, node_projects: set[str]) -> bool:
    """True for an ignored folder that is not copied."""
    name = rel.rpartition("/")[2]
    if name in _CACHES or name in _VENVS or rel in _PRIVATE:
        return True
    if (root / rel / "pyvenv.cfg").is_file():
        return True
    if name != "node_modules":
        return False
    parts = rel.split("/")
    parent = "/".join(parts[: parts.index("node_modules")])  # nested ones belong to the outermost
    return not any(p == parent or not parent or p.startswith(parent + "/") for p in node_projects)


def in_venv(root: Path, rel: str) -> bool:
    """True when *rel* is, or lies inside, a virtual environment (never copied)."""
    parts = rel.split("/")
    return any(part in _VENVS or root.joinpath(*parts[: i + 1], "pyvenv.cfg").is_file() for i, part in enumerate(parts))


def _walk(root: Path, rel: str, node_projects: set[str], plan: Plan) -> Iterator[tuple[str, int]]:
    """Yield ``(path, size in bytes)`` of *rel* and everything under it that is copied."""
    path = root / rel
    if is_link(path):
        yield rel, 0
        return
    if not os.path.isdir(path):
        if os.path.lexists(path):
            yield rel, os.lstat(path).st_size
        return
    if _left_out(root, rel, node_projects):
        if rel.rpartition("/")[2] not in _CACHES:
            plan.left_out.add(rel)
        return
    yield rel, 0
    with os.scandir(path) as entries:
        for entry in list(entries):
            if entry.name == ".git":  # a folder, or the file that points into the workspace's git directory
                continue
            child = f"{rel}/{entry.name}"
            if entry.is_dir(follow_symlinks=False) or is_link(Path(entry.path)):
                yield from _walk(root, child, node_projects, plan)
            else:
                yield child, entry.stat(follow_symlinks=False).st_size


def plan(root: Path, node_projects: set[str]) -> Plan:
    """List what the copy of *root* holds.

    Args:
        root: The workspace root.
        node_projects: Repo-relative folders of the vitest projects in scope (``""`` for the root).

    Raises:
        CopyError: When listing fails, the limit is unreadable or the ignored files exceed it.
    """
    limit = limit_bytes()
    out = Plan()
    sizes: dict[str, int] = {}
    try:
        for listed in _listed(root, "-co", "--exclude-standard"):
            rel = listed.rstrip("/")
            if os.path.isdir(root / rel) and not is_link(root / rel):  # a submodule or a nested repository
                out.paths += [p for p, _size in _walk(root, rel, node_projects, out)]
            elif os.path.lexists(root / rel):  # a deleted tracked file stays absent
                out.paths.append(rel)
        for listed in _listed(root, "-o", "-i", "--exclude-standard", "--directory"):
            top = listed.rstrip("/")
            for path, size in _walk(root, top, node_projects, out):
                out.paths.append(path)
                sizes[top] = sizes.get(top, 0) + size
    except OSError as exc:
        msg = f"the files to copy could not be read: {exc}"
        raise CopyError(msg) from exc
    if sum(sizes.values()) > limit:
        folders = [t for t in sizes if os.path.isdir(root / t)] or list(sizes)
        largest = max(folders, key=sizes.__getitem__)
        msg = (f"the copy was not made: the ignored files to copy are larger than the limit of {limit // _MB} MB "
               f"({LIMIT_ENV}); the largest folder is {largest}: {sizes[largest] / _MB:.1f} MB ({sizes[largest]} bytes)")
        raise CopyError(msg)
    return out


def within(path: str | Path, folder: Path) -> bool:
    """True when *path* resolves to *folder* or a place inside it."""
    child = os.path.normcase(os.path.realpath(path))
    parent = os.path.normcase(os.path.realpath(folder))
    return child == parent or child.startswith(parent + os.sep)


def _make_link(target: Path, dst: Path, directory: bool) -> None:
    """Create a symbolic link, or on Windows a junction for a folder when links are not allowed."""
    try:
        os.symlink(target, dst, target_is_directory=directory)
    except OSError as exc:
        if sys.platform != "win32" or not directory:
            raise
        try:
            import _winapi  # noqa: PLC0415 -- Windows only
        except ImportError:  # guarded, so the install check does not take it for a file of this package
            raise exc from None
        _winapi.CreateJunction(os.path.normpath(os.path.join(dst.parent, target)), str(dst))


def _copy_link(src: Path, dst: Path, root: Path, tree: Path, seen: set[str]) -> None:
    """Remake the link *src* at *dst*, pointing inside the copy when it pointed inside the workspace."""
    target = Path(os.path.realpath(src))
    wanted = target
    if within(target, root):
        wanted = tree / os.path.relpath(target, os.path.realpath(root))
        text = os.readlink(src)  # a relative link keeps its text, so git in the copy sees no change
        if not os.path.isabs(text) and within(os.path.normpath(dst.parent / text), tree):
            wanted = Path(text)
    try:
        _make_link(wanted, dst, target.is_dir())
    except OSError as exc:
        _LOG.warning("link %s cannot be made again (%s); its content is copied", src, exc)
        if target.is_file():
            shutil.copy2(target, dst)
        elif target.is_dir() and str(target) not in seen:
            seen.add(str(target))
            shutil.copytree(target, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", *_CACHES))


def _copy_contents(pairs: dict[Path, Path]) -> None:
    """Copy each ``{destination: source}`` file, several at a time; the first failure drops the rest.

    Raises:
        OSError: When a file cannot be copied.
    """
    pool = ThreadPoolExecutor(max_workers=_THREADS)
    try:
        for _ in pool.map(shutil.copy2, pairs.values(), pairs.keys()):
            pass
    finally:
        pool.shutdown(cancel_futures=True)


def copy(root: Path, tree: Path, planned: Plan) -> None:
    """Copy every planned path of *root* into *tree*.

    Raises:
        CopyError: When a file or folder cannot be written.
    """
    seen: set[str] = set()
    files: dict[Path, Path] = {}  # by destination: no file is written by two threads
    try:
        for rel in planned.paths:
            src, dst = root / rel, tree / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if is_link(src):
                if not os.path.lexists(dst):
                    _copy_link(src, dst, root, tree, seen)
            elif os.path.isdir(src):
                dst.mkdir(exist_ok=True)
            elif os.path.isfile(src):
                files[dst] = src
        _copy_contents(files)
    except (OSError, shutil.Error) as exc:
        msg = f"the copy of the code as written could not be made: {exc}"
        raise CopyError(msg) from exc


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/TQ-500g-1-xxvii]: Created: the file list, size limit and copy of the throwaway copy.
# - 2026-12-25 [python-coder]: Review findings: relative links keep their text, nested node_modules are copied, a .git file is not. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-28 [python-coder]: Files are copied by several threads. (#TICKETLESS reason=dk-900b-1-build-run-gate-verdict)
# ====================================================================
