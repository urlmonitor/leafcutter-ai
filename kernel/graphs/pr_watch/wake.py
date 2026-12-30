"""
MODULE: kernel.graphs.pr_watch.wake
GOAL: Hand the news of its pull request to a waiting build run, and tell a passing problem from
    a lasting one when that fails.
BUSINESS CONTEXT: DK-900e-1-iii. A rebuild of the install, a full disk or a busy database must
    not fail a run that was only waiting; the next look tries again.
ARCHITECTURE: While the run was never taken up (it still waits and its last status change is the
    one read before), a failure leaves it waiting and is returned as a reason. Code loaded broken
    (missing or cut-off module) cannot recover in this process: CannotWake. The one lasting cause
    that fails the run before it is taken up is a checkpoint file that is missing or is no
    database. Errors after the run was taken up are recorded as its failure. The waking process
    is the run's process meanwhile (process.lock, kernel.graphs.resuming.liveness): the run
    reads as alive and `resume` refuses it; killed, it reads as dead and `resume` continues it.
    Importing this module loads no LangGraph.
"""

from __future__ import annotations

import logging
from pathlib import Path
import traceback
from types import ModuleType
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.graphs.resuming import liveness
from kernel.graphs.resuming.failure import record_worker_failure
from kernel.graphs.routes import ROUTES
from kernel.graphs.run_list import sign_off
from kernel.persistence.base import RunRecord, RunRecordContended
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_LOG_FILE = "watch.log"
_CHECKPOINT = "checkpoints.sqlite"  # kernel.persistence.checkpointer loads LangGraph
_SQLITE_HEADER = b"SQLite format 3\x00"
#: A run process that just started the watching may still be ending.
_PROCESS_SECONDS = 5


def waits(record: RunRecord) -> bool:
    """Say whether this run waits for its pull request and nobody has cancelled it."""
    return (record.run_kind == "build" and record.status is RunStatus.WAITING_HOST
            and record.cancel is None)


def awaited(run_dir: Path, record: RunRecord) -> bool:
    """Say whether this run is to be watched and woken: a signed-off run is neither."""
    return waits(record) and sign_off.read(run_dir, record.run_id) is None


class CannotWake(Exception):
    """This process cannot wake the run; another one has to."""

    @classmethod
    def on(cls, what: str, exc: BaseException) -> "CannotWake":
        """The reason when doing `what` with the build run raised `exc` here."""
        return cls(f"this process cannot {what} the build run: {exc}")


def _lost_checkpoint(run_dir: Path) -> str | None:
    """Return why the run's checkpoint can never be read again, or None when that is not sure."""
    path = run_dir / _CHECKPOINT
    try:
        with path.open("rb") as handle:
            head = handle.read(len(_SQLITE_HEADER))
    except FileNotFoundError:
        return "The checkpoint of the run is missing; it cannot go on."
    except OSError as exc:
        logger.warning("cannot look at %s: %s", path, exc)
        return None
    if head == _SQLITE_HEADER:
        return None
    return "The checkpoint of the run is not a database; it cannot go on."


def _record(store: FileRunStore, run_id: str, exc: Exception,
            among: tuple[RunStatus, ...], *, resumable: bool) -> None:
    """Record the failure on the run, the way its own process does."""
    record_worker_failure(
        ROUTES, store, run_id, exc, resumed=resumable, log=_LOG_FILE, among=among)


def _failed(store: FileRunStore, before: RunRecord, exc: Exception, refusal: type) -> str | None:
    """Deal with a failed wake-up; return why it is tried again, or None.

    Raises:
        CannotWake: If the run was not taken up and this process holds broken code.
    """
    run_id = before.run_id
    record = store.get_run(run_id)
    refused = isinstance(exc, refusal)
    # A refusal is nothing to note while somebody holds the run or it no longer waits.
    if refused and (isinstance(exc.__cause__, TimeoutError) or not waits(record)):
        logger.warning("run %s did not take the notification: %s", run_id, exc)
        return None
    # The frames only: the message of an error may hold anything, a token included.
    logger.warning("the wake-up of run %s failed: %s\n%s", run_id, type(exc).__name__,
                   "".join(traceback.format_tb(exc.__traceback__)))
    if not (waits(record) and record.last_status_change == before.last_status_change):
        _record(store, run_id, exc, (RunStatus.RUNNING, RunStatus.WAITING_HOST), resumable=True)
        return None
    if isinstance(exc, ImportError | SyntaxError):
        raise CannotWake.on("run", exc) from exc
    # A ValueError is a refusal whose own text tells the person what to change.
    return str(exc) if isinstance(exc, ValueError) else (
        f"{type(exc).__name__}; read {_LOG_FILE} in the run's folder.")


def _hand_over(store: FileRunStore, run_id: str, event: dict[str, Any], install: Path,
               build_run: ModuleType) -> tuple[bool, str | None]:
    """Do the wake-up as the run's process; the caller holds process.lock."""
    before = store.get_run(run_id)
    if not awaited(store.run_dir(run_id), before):
        return False, None
    lost = _lost_checkpoint(store.run_dir(run_id))
    if lost:
        logger.warning("run %s cannot be woken any more: %s", run_id, lost)
        # Not resumable: a continue without a checkpoint would start the run over.
        _record(store, run_id, ValueError(lost), (RunStatus.WAITING_HOST,), resumable=False)
        return False, None
    try:
        build_run.resume_build_run(run_id, event, install_root=install)
    except RunRecordContended as exc:
        logger.warning("run %s is being written, trying again: %s", run_id, exc)
        return False, "The run is being written by somebody else; it is tried again."
    except Exception as exc:  # noqa: BLE001 - noted on the run or in watch.json, and logged
        return False, _failed(store, before, exc, build_run.DecisionRefused)
    return True, None


def wake(store: FileRunStore, run_id: str, event: dict[str, Any],
         install: Path) -> tuple[bool, str | None]:
    """Hand the event to the run.

    Returns:
        (True, None) once the run took it; (False, why) when the wake-up failed, the run still
        waits and the next look tries again; (False, None) when there is nothing to note.

    Raises:
        CannotWake: If this process cannot load or run the build run.
        RunNotFound: If the run is gone.
    """
    try:
        from kernel.graphs import build_run  # noqa: PLC0415 - loads LangGraph
    except Exception as exc:  # noqa: BLE001 - whatever broke the import stays broken here
        logger.warning("run %s cannot be woken in this process: %s", run_id, exc)
        raise CannotWake.on("load", exc) from exc
    try:
        with liveness.taking(store.run_dir(run_id) / liveness.PROCESS_LOCK, _PROCESS_SECONDS):
            return _hand_over(store, run_id, event, install, build_run)
    except liveness.Taken as exc:  # its holder writes how the run stands
        logger.warning("run %s has a process, trying again: %s", run_id, exc)
        return False, "Another process has the run; it is tried again."
    except OSError as exc:  # before or after the hand-over, which notes its own errors
        logger.warning("run %s cannot be woken, trying again: %s", run_id, exc)
        return False, f"{type(exc).__name__}; read {_LOG_FILE} in the run's folder."


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A signed-off run is not woken. (#BO-4600f-5)
# - 2026-12-27 [python-coder]: The woken run counts as alive, so `resume` cannot drive it a
#   second time. (#DK-900e-1-iii) (#DK-900f-2)
# - 2026-12-27 [python-coder]: A wake-up tried again for a busy run or a file error left no
#   reason in the watch block. (#DK-900e-1-iii)
# - 2026-12-27 [python-coder]: A passing problem at the wake-up failed the waiting run; it now
#   keeps waiting and is tried again. (#DK-900e-1-iii)
# ====================================================================
