"""
MODULE: kernel.graphs.resuming.liveness
GOAL: The run's locks, and the one rule that says whether a run's process is still alive.
BUSINESS CONTEXT: DK-900f-2. A dead process shown as running leaves the person waiting for ever;
    a living one shown as dead invites a second process.
ARCHITECTURE: Operating-system locks in the run's folder, which the system releases when their
    holder dies; no stored process id, heartbeat or age. process.lock: the run's process, for its
    whole life. drive.lock: whoever drives the graph (kernel.graphs.answering.continuation).
    start.lock: whoever is starting a process for the run, held until that process has
    process.lock or has ended. start.child: the new process from its creation until it has
    process.lock (kernel.graphs.resuming.handover), so a killed starter does not leave it
    unseen. Only a run that says running is judged: a waiting run has no
    process by design.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from kernel.contracts.enums import RunStatus
from kernel.graphs.resuming import handover
from kernel.persistence.base import RunRecord
from kernel.persistence.fsutil import file_lock
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

PROCESS_LOCK = "process.lock"
DRIVE_LOCK = "drive.lock"
START_LOCK = "start.lock"
START_CHILD = "start.child"
#: The starter's note of the run's request, from which a run without a saved step starts again.
REQUEST_FILE = "request.json"
#: Written by the starter and removed by the new process once it holds process.lock.
PENDING = "start.pending"
ROUTE_KINDS = ("planning", "build")

#: The order matters: a hold is released only after the next one in this list is taken.
_LOCKS = (START_LOCK, START_CHILD, PROCESS_LOCK, DRIVE_LOCK)
#: Longer than another look holds a lock, so two looks do not take each other for a process.
_PROBE_SECONDS = 0.2
_PROCESS_WAIT_SECONDS = 30


class Taken(Exception):
    """The lock is held by somebody else."""


@contextmanager
def taking(path: Path, timeout: float) -> Iterator[None]:
    """Hold a lock for the block.

    Raises:
        Taken: If it is still held after `timeout` seconds. A time-out inside the block is not.
    """
    with ExitStack() as held_locks:
        try:
            held_locks.enter_context(file_lock(path, timeout=timeout))
        except TimeoutError as exc:
            logger.debug("%s is held: %s", path, exc)
            raise Taken(str(path)) from exc
        yield


def held(path: Path, timeout: float = _PROBE_SECONDS) -> bool:
    """Say whether somebody holds a lock; a lock that was never made is free.

    A lock that cannot be looked at counts as held: a living run is never called dead.
    """
    if path.name == START_CHILD:
        return handover.held(path, timeout)
    if not path.is_file():
        return False
    try:
        with taking(path, timeout):
            return False
    except Taken:
        return True
    except OSError as exc:
        logger.warning("cannot look at the lock %s: %s", path, exc)
        return True


def busy(folder: Path) -> bool:
    """Say whether a process has the run or is being started for it."""
    return any(held(folder / name) for name in _LOCKS)


def is_route_run(record: RunRecord) -> bool:
    """Say whether a run is one a process of a route drives (a decision run is not)."""
    return bool(record.route) or record.run_kind in ROUTE_KINDS


def alive(store: FileRunStore, record: RunRecord) -> bool | None:
    """Say whether the process of a running run lives.

    Returns:
        bool | None: None for a run that does not say running, is no route run, never had a lock
            or changed while it was looked at.
    """
    if record.status is not RunStatus.RUNNING or not is_route_run(record):
        return None
    folder = store.run_dir(record.run_id)
    locks = [folder / name for name in _LOCKS]
    if not any(lock.is_file() for lock in locks):
        return None
    if any(held(lock) for lock in locks):
        return True
    # A process that wrote its outcome and ended since the record was read is not a dead one.
    now = store.get_run(record.run_id)
    same = now.status is RunStatus.RUNNING and now.state_revision == record.state_revision
    return False if same else None


def has_checkpoint(store: FileRunStore, run_id: str) -> bool:
    """Say whether the run's graph was ever opened; the database itself is not opened."""
    return (store.run_dir(run_id) / "checkpoints.sqlite").is_file()


def continuable(store: FileRunStore, record: RunRecord) -> bool:
    """Say whether a stopped run can be continued at all.

    A saved step needs its route's fingerprint. A run that still says running and saved none
    needs its request: without it there is nothing to start it from.
    """
    if has_checkpoint(store, record.run_id):
        return record.route_fingerprint is not None
    return (record.status is not RunStatus.RUNNING
            or (store.run_dir(record.run_id) / REQUEST_FILE).is_file())


@contextmanager
def own_run(run_dir: Path) -> Iterator[None]:
    """Be the run's process: hold process.lock and tell the starter so.

    Raises:
        Taken: If another process has the run.
    """
    with taking(run_dir / PROCESS_LOCK, _PROCESS_WAIT_SECONDS):
        handover.release()
        (run_dir / PENDING).unlink(missing_ok=True)
        yield


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: busy: any of the run's locks is held. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: One liveness rule over the run's locks. (#DK-900f-2)
#   (#DK-900f-2-i)
# - 2026-12-26 [python-coder]: start.child is read too; a run without a request and without a
#   saved step is not offered as continuable while it says running. (#DK-900f-2)
# ====================================================================
