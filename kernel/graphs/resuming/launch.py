"""
MODULE: kernel.graphs.resuming.launch
GOAL: Start a run's process, and keep the run held until that process has it.
BUSINESS CONTEXT: DK-900f-2 / -2-i. Between the start of a process and its taking the run's lock
    the run must neither read as dead nor be started a second time.
ARCHITECTURE: The caller holds start.lock (`starting`) around `launch`. launch writes
    start.pending, takes start.child and hands it to the process it spawns, and returns once the new process has removed it (it holds process.lock
    then) or has ended. A process that ends before that leaves every lock free, so the run reads
    as dead and can be continued. A starter that dies releases start.lock with it; the new
    process still holds start.child, so the run stays alive and is not started again.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from kernel.graphs.resuming import handover, liveness

logger = logging.getLogger(__name__)

#: How long a new process may take to get the run's lock before it is ended.
_TAKE_SECONDS = 120
_POLL_SECONDS = 0.05
#: How long an earlier process of the run may take to end before another is refused.
_EARLIER_SECONDS = 30


@contextmanager
def starting(run_dir: Path, wait: float = _TAKE_SECONDS + 30) -> Iterator[None]:
    """Hold the right to start a process for a run.

    Raises:
        liveness.Taken: If somebody else is starting one for longer than `wait` seconds.
    """
    with liveness.taking(run_dir / liveness.START_LOCK, wait):
        yield


def spawn_detached(command: list[str], log: Path, cwd: Path, **handed: Any) -> subprocess.Popen:
    """Start a process so that nothing of the caller's end can reach it.

    Windows: a hidden console of its own (its children then open no window), its own process
    group and, where the caller's job allows it, outside that job. Elsewhere: its own session.
    Only the log and `handed` (the hold on start.child) go down, so a caller reading our output
    is not kept waiting.

    Raises:
        OSError: If the log cannot be opened or the process cannot be started.
    """
    try:
        with open(log, "ab") as output:
            streams: dict[str, Any] = {
                "stdin": subprocess.DEVNULL, "stdout": output, "stderr": subprocess.STDOUT,
                "cwd": cwd, "close_fds": True, **handed}
            if sys.platform != "win32":
                return subprocess.Popen(command, start_new_session=True, **streams)
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            try:
                return subprocess.Popen(
                    command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                    **streams)
            except PermissionError as exc:
                logger.warning("the caller's job keeps its processes, starting inside it: %s",
                               exc)
                return subprocess.Popen(command, creationflags=flags, **streams)
    except OSError as exc:
        logger.warning("cannot start %s with its output in %s: %s", command[0], log, exc)
        raise


def launch(command: list[str], run_dir: Path, log_name: str) -> bool:
    """Start a run's process and wait until it holds the run. Call inside `starting`.

    Args:
        command: The program and arguments of the process.
        run_dir: The run's folder, also its working folder.
        log_name: The file below it that takes the process's output.

    Returns:
        bool: False if the process ended without ever taking the run.

    Raises:
        OSError: If it cannot be started, or (TimeoutError) did not take the run in time and
            was ended.
        liveness.Taken: If another process of the run is starting or has not ended yet.
    """
    pending = run_dir / liveness.PENDING
    pending.touch()
    with ExitStack() as holds:
        try:
            passed = holds.enter_context(
                handover.holding(run_dir / liveness.START_CHILD, _EARLIER_SECONDS))
        except TimeoutError as exc:
            logger.warning("%s: %s", run_dir.name, exc)
            raise liveness.Taken(str(run_dir / liveness.START_CHILD)) from exc
        process = spawn_detached(command, run_dir / log_name, run_dir, **passed)
    deadline = time.monotonic() + _TAKE_SECONDS
    while pending.exists() and process.poll() is None:
        if time.monotonic() >= deadline:
            process.kill()
            process.wait()
            reason = f"the process did not take the run within {_TAKE_SECONDS} seconds"
            logger.warning("%s: %s", run_dir.name, reason)
            raise TimeoutError(reason)
        time.sleep(_POLL_SECONDS)
    taken = not pending.exists()
    pending.unlink(missing_ok=True)
    return taken


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The spawn moved here from kernel.graphs.worker; the starter now
#   waits for the run's lock to be taken. (#DK-900f-2) (#DK-900f-2-i)
# - 2026-12-26 [python-coder]: The new process holds start.child from its creation. (#DK-900f-2-i)
# ====================================================================
