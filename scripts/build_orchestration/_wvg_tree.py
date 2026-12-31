"""
MODULE: scripts/build_orchestration/_wvg_tree.py
GOAL: Run a command through the guard program and stop its whole process tree when its time is up
    (TQ-500g-1-xxiv).
BUSINESS CONTEXT: A test process left behind keeps files, ports and the test database busy.
ARCHITECTURE: The guard is started isolated (``-I -S``), so nothing of the project (PYTHONPATH,
    sitecustomize) is loaded into it; the command gets the environment unchanged. ``run`` takes the arguments of ``subprocess.run`` that the gate uses and raises the
    same errors, so it can stand in for it. Stopping is SIGTERM to the guard on Linux and macOS (the
    guard then ends its group), and ending the guard on Windows (its job ends every descendant).
    Processes are only ever stopped through a guard this process started. Standard library only.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from pathlib import Path

from _wvg_guard import CANNOT_START, CANNOT_START_CODE, GRACE_SECONDS

_LOG = logging.getLogger("wrong_version_gate")
_GUARD = str(Path(__file__).resolve().with_name("_wvg_guard.py"))
_DRAIN_SECONDS = 15
_LIVE: set[subprocess.Popen] = set()
_LOCK = threading.Lock()


def stop(proc: subprocess.Popen) -> None:
    """End the guard *proc* and with it everything it started."""
    if proc.poll() is not None:
        return
    if sys.platform != "win32":
        proc.terminate()
        try:
            proc.wait(timeout=GRACE_SECONDS + 3)
        except subprocess.TimeoutExpired as exc:
            _LOG.warning("the guard did not end on request: %s", exc)
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=_DRAIN_SECONDS)
    except subprocess.TimeoutExpired as exc:
        _LOG.warning("the guard %s did not end: %s", proc.pid, exc)


def stop_all() -> None:
    """End every guard this process has running."""
    with _LOCK:
        live = list(_LIVE)
    for proc in live:
        stop(proc)


def _drain(proc: subprocess.Popen) -> None:
    """Take in what a stopped command had written."""
    try:
        proc.communicate(timeout=_DRAIN_SECONDS)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        _LOG.warning("the output of a stopped command could not be read: %s", exc)


def run(cmd: list[str], *, input: bytes | str | None = None, timeout: float | None = None,  # noqa: A002
        capture_output: bool = False, **kwargs) -> subprocess.CompletedProcess:
    """``subprocess.run`` for a command that must leave no process behind.

    Args:
        cmd: The command; it is started by the guard program.
        input: Bytes or text for its standard input; inherited when ``None``.
        timeout: Seconds after which the whole tree is stopped.
        capture_output: Capture standard output and standard error.
        **kwargs: Passed to ``Popen`` (``cwd``, ``env``, ``text``, ``stdout``, ``stderr``).

    Returns:
        The completed process.

    Raises:
        subprocess.TimeoutExpired: When the time ran out (the tree is stopped first).
        OSError: When the command could not be started.
    """
    if capture_output:
        kwargs["stdout"] = kwargs["stderr"] = subprocess.PIPE
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    try:
        started = subprocess.Popen([sys.executable, "-I", "-S", _GUARD, *cmd], **kwargs)  # noqa: S603
    except OSError as exc:
        _LOG.warning("the guard could not be started: %s", exc)
        raise
    with started as proc:
        with _LOCK:
            _LIVE.add(proc)
        try:
            out, err = proc.communicate(input, timeout=timeout)
        except BaseException:  # a time-out or an interrupt: nothing may go on running
            stop(proc)
            _drain(proc)
            raise
        finally:
            with _LOCK:
                _LIVE.discard(proc)
    if proc.returncode == CANNOT_START_CODE and err and CANNOT_START in str(err):
        msg = str(err).strip()
        raise OSError(msg)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 23:44 [python-coder]: New module: runs and stops whole process trees. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
