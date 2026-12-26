"""
MODULE: kernel.graphs.resuming.handover
GOAL: A hold on a file that a new process has from the moment it is created.
BUSINESS CONTEXT: DK-900f-2 / -2-i. The command that starts a run's process may be killed before
    that process has taken the run's lock; the run must still read as alive and not be started
    again.
ARCHITECTURE: The starter takes the file and hands the open handle to the new process, which
    closes it once it holds process.lock; the system closes it if the process dies. POSIX: an
    flock, which lives as long as any descriptor of the open file does (so nothing unlocks it).
    Windows: a handle that shares reading only, so nobody else opens the file for writing until
    its last copy is closed, and whoever copies the run's folder can still read it (a byte lock
    would not pass to the new process). The handle's number travels in the environment.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import _winapi
else:
    import fcntl

logger = logging.getLogger(__name__)

_VARIABLE = "LEAFCUTTER_START_HOLD"
_POLL_SECONDS = 0.05
_OPEN_ALWAYS = 4
_NORMAL = 0x80
_SHARE_READ = 1


if sys.platform == "win32":
    def _take(path: Path) -> int | None:
        """Open the file as its only writer; None while somebody else writes it."""
        try:
            return _winapi.CreateFile(
                str(path), _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, _SHARE_READ, 0,
                _OPEN_ALWAYS,
                _NORMAL, 0)
        except PermissionError as exc:
            logger.debug("%s is in use: %s", path, exc)
            return None

    def _in_use(path: Path) -> bool:
        """Say whether somebody holds the file: it cannot be opened for writing then."""
        try:
            with open(path, "r+b"):
                return False
        except PermissionError as exc:
            logger.debug("%s is in use: %s", path, exc)
            return True

    def _passing(number: int) -> dict[str, Any]:
        """Popen arguments that give the new process the handle."""
        os.set_handle_inheritable(number, True)
        return {"startupinfo": subprocess.STARTUPINFO(
            lpAttributeList={"handle_list": [number]})}

    _close = _winapi.CloseHandle
else:
    def _take(path: Path) -> int | None:
        """Lock the file; None while somebody else has it locked."""
        number = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            logger.debug("%s is in use: %s", path, exc)
            os.close(number)
            return None
        return number

    def _in_use(path: Path) -> bool:
        """Say whether somebody has the file locked."""
        try:
            with open(path, "rb") as handle:
                fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            logger.debug("%s is in use: %s", path, exc)
            return True
        return False

    def _passing(number: int) -> dict[str, Any]:
        """Popen arguments that give the new process the descriptor."""
        return {"pass_fds": (number,)}

    _close = os.close


@contextmanager
def holding(path: Path, timeout: float) -> Iterator[dict[str, Any]]:
    """Hold the file; a process started with the yielded Popen arguments holds it too.

    The hold of this process ends with the block, that of the new one lasts until `release`.

    Raises:
        TimeoutError: If somebody else still has it after `timeout` seconds.
        OSError: If it cannot be opened.
    """
    deadline = time.monotonic() + timeout
    while (number := _take(path)) is None:
        if time.monotonic() >= deadline:
            reason = f"{path} is still held after {timeout} seconds"
            raise TimeoutError(reason)
        time.sleep(_POLL_SECONDS)
    try:
        yield {"env": {**os.environ, _VARIABLE: str(number)}, **_passing(number)}
    finally:
        _close(number)


def held(path: Path, timeout: float) -> bool:
    """Say whether somebody still holds the file after waiting up to `timeout` seconds.

    A file that was never made is free; one that cannot be looked at counts as held.
    """
    deadline = time.monotonic() + timeout
    while path.is_file():
        try:
            if not _in_use(path):
                return False
        except OSError as exc:
            logger.warning("cannot look at the hold %s: %s", path, exc)
            return True
        if time.monotonic() >= deadline:
            return True
        time.sleep(_POLL_SECONDS)
    return False


def release() -> None:
    """In the new process: give up the hold it was started with, if it was started with one."""
    value = os.environ.pop(_VARIABLE, None)
    if value is None:
        return
    try:
        _close(int(value))
    except (OSError, ValueError) as exc:
        logger.warning("cannot close the start hold %s: %s", value, exc)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A hold the new process has from its creation, so a killed starter
#   leaves it alive. (#DK-900f-2) (#DK-900f-2-i)
# ====================================================================
