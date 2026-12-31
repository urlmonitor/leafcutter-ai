"""
MODULE: _scratch_removal
GOAL: Remove a test run's throwaway folders completely, read-only files
    included, without following a link and without changing anything outside
    the folder being removed; return what could not be removed.
BUSINESS CONTEXT: BO-4400f-2. ``shutil.rmtree(..., ignore_errors=True)`` kept
    read-only git objects silently, so scratch piled up after green runs.
ARCHITECTURE: Pure stdlib, no pytest. Used by ``_scratch_run_cleanup.py``. A
    removal is repeated after unblocking what failed, until it is complete or
    makes no more progress. Unblocking never clears a file's read-only flag:
    the flag belongs to the file, not to its name, so for a hard link (a local
    ``git clone`` makes them) that would also unlock the original outside the
    folder. Windows deletes the name and ignores the flag; POSIX needs write
    access to the containing folder only.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

_log = logging.getLogger(__name__)

LABEL_NAME = "label.json"
_LONG_PATH_PREFIX = "\\\\?\\"
_MAX_PASSES = 20
PATIENCE_S = 2.0
_FIRST_PAUSE_S = 0.05
_LONGEST_PAUSE_S = 0.4

# Path that could not be removed -> why.
Errors = dict[str, OSError]


def is_link(path: str | Path) -> bool:
    """True for a symlink or a Windows junction."""
    return os.path.islink(path) or os.path.isjunction(path)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _DELETE = 0x00010000
    _SHARE_ALL = 0x7
    _OPEN_EXISTING = 3
    # BACKUP_SEMANTICS opens folders, OPEN_REPARSE_POINT the link, not its target.
    _OPEN_FLAGS = 0x02000000 | 0x00200000
    _FILE_DISPOSITION_INFO_EX = 21
    # DELETE | POSIX_SEMANTICS | IGNORE_READONLY_ATTRIBUTE
    _DISPOSITION = 0x1 | 0x2 | 0x10
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.SetFileInformationByHandle.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def _unblock(path: str, root: str) -> None:
        """Delete one entry whatever its read-only flag says; the next pass judges."""
        del root  # only the POSIX variant touches a containing folder
        handle = _kernel32.CreateFileW(
            path, _DELETE, _SHARE_ALL, None, _OPEN_EXISTING, _OPEN_FLAGS, None
        )
        if handle == _INVALID_HANDLE:
            return
        disposition = wintypes.DWORD(_DISPOSITION)
        _kernel32.SetFileInformationByHandle(
            handle, _FILE_DISPOSITION_INFO_EX, ctypes.byref(disposition), ctypes.sizeof(disposition)
        )
        _kernel32.CloseHandle(handle)

else:

    def _unblock(path: str, root: str) -> None:
        """Give the owner access to the folders (never files) that block ``path``."""
        for folder in (path, os.path.dirname(path)):
            inside = folder == root or folder.startswith(root + os.sep)
            if not inside or is_link(folder) or not os.path.isdir(folder):
                continue
            try:
                os.chmod(folder, stat.S_IMODE(os.lstat(folder).st_mode) | stat.S_IRWXU)
            except OSError as exc:
                _log.warning("could not unlock %s for removal: %s", folder, exc)


def _extended(path: Path) -> str:
    """Return an absolute path that is not limited to 260 characters on Windows."""
    absolute = os.path.abspath(path)
    if sys.platform != "win32" or absolute.startswith("\\\\"):
        return absolute
    return _LONG_PATH_PREFIX + absolute


def _remove_once(target: str) -> Errors:
    """Try to remove ``target`` once; a link is removed, never followed."""
    errors: Errors = {}

    def collect(_func: object, path: str, exc: BaseException) -> None:
        if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            errors[str(path)] = exc

    if os.path.isdir(target) and not is_link(target):
        shutil.rmtree(target, onexc=collect)
        return errors
    try:
        Path(target).unlink(missing_ok=True)
    except OSError as exc:  # returned to the caller, which reports it
        errors[target] = exc
    return errors


def _patiently(attempt: Callable[[], Errors], patience_s: float) -> Errors:
    """Repeat ``attempt`` while something is left, for at most ``patience_s``.

    A process that is just ending may still hold its files. Waits only when
    something could not be removed, so the normal case costs nothing.
    """
    deadline = time.monotonic() + patience_s
    pause = _FIRST_PAUSE_S
    errors = attempt()
    while errors and time.monotonic() < deadline:
        time.sleep(pause)
        pause = min(pause * 2, _LONGEST_PAUSE_S)
        errors = attempt()
    return errors


def _remove_now(path: Path) -> Errors:
    """Remove ``path``, unblocking what fails, until done or without progress."""
    target = _extended(path)
    errors = _remove_once(target)
    for _ in range(_MAX_PASSES):
        if not errors:
            break
        failed = set(errors)
        for entry in errors:
            _unblock(entry, target)
        errors = _remove_once(target)
        if set(errors) == failed:
            break
    return {entry.removeprefix(_LONG_PATH_PREFIX): exc for entry, exc in errors.items()}


def _prune_now(folder: Path, keep: set[Path]) -> Errors:
    try:
        entries = [Path(entry.path) for entry in os.scandir(folder)]
    except FileNotFoundError:  # nothing there, nothing to remove
        return {}
    except OSError as exc:  # returned to the caller, which reports it
        return {str(folder): exc}
    errors: Errors = {}
    for path in entries:
        if path in keep:
            continue
        leads_to_kept = any(path in kept.parents for kept in keep)
        errors |= _prune_now(path, keep) if leads_to_kept and not is_link(path) else _remove_now(path)
    return errors


def remove_path(path: Path, patience_s: float = PATIENCE_S) -> Errors:
    """Remove a file, link or folder tree; return what is still there and why."""
    return _patiently(lambda: _remove_now(path), patience_s)


def remove_all(paths: Iterable[Path], patience_s: float = PATIENCE_S) -> Errors:
    """Remove every path; return the combined errors. The patience is for all together."""
    targets = list(paths)

    def attempt() -> Errors:
        errors: Errors = {}
        for path in targets:
            errors |= _remove_now(path)
        return errors

    return _patiently(attempt, patience_s)


def prune(folder: Path, keep: set[Path], patience_s: float = PATIENCE_S) -> Errors:
    """Remove everything below ``folder`` except the ``keep`` folders."""
    return _patiently(lambda: _prune_now(folder, keep), patience_s)


def remove_item(item: Path, patience_s: float = PATIENCE_S) -> Errors:
    """Remove a scratch item, its label last.

    While anything is left the label stays too, so the leftover keeps its owner
    and a later run can still tell whose it is.
    """
    return _patiently(
        lambda: _prune_now(item, {item / LABEL_NAME}) or _remove_now(item), patience_s
    )


# DECISION HISTORY
# ================================================================================
# - 2026-12-25 [python-coder]: Created for the clean-up after a test run. Own
#   removal instead of scratch.py's sweep(), which decides by age and also
#   covers third-party leftovers. (#BO-4400f-2)
