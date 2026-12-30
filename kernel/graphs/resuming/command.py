"""
MODULE: kernel.graphs.resuming.command
GOAL: `resume <run-id>`: refuse what cannot be continued, else start the run's next process.
BUSINESS CONTEXT: DK-900f-2 / -2-i, ADR-084 section 9.4. The only restart verb, with no way to
    choose the restart point. It carries no decision, so an agent may give it (ADR-085 5.1).
ARCHITECTURE: Everything that can refuse runs first and only reads: the run's state, its locks,
    the route fingerprint (ADR-084 section 9.5) and the workspace. Then, still holding
    start.lock, the request is recorded as a run event and the process is started. The run keeps
    its id, folder and checkpoint.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from kernel.contracts.base import utc_now
from kernel.contracts.enums import RunStatus
from kernel.contracts.run import RunEvent
from kernel.graphs import run_control, run_facts, worker
from kernel.graphs.resuming import continuation, launch, liveness, workspace
from kernel.graphs.routes import ROUTES, Route, route_fingerprint
from kernel.graphs.run_control import Refusal
from kernel.graphs.run_list import sign_off
from kernel.persistence.base import RunRecord, RunRecordContended, StatusChange
from kernel.persistence.fsutil import file_lock
from kernel.persistence.run_store import FileRunStore, RunStoreCorrupt

logger = logging.getLogger(__name__)

_EVENT = "run.resume_requested"
#: A second caller that finds the run being started is refused; this only rides out a look.
_START_WAIT_SECONDS = 0.5
#: A process that has just recorded a failure still holds its locks while it ends.
_ENDING_SECONDS = 15
_ATTEMPTS = 5


def _still_running(run_id: str) -> Refusal:
    text = f"Run {run_id} is still running, so it is not continued."
    return Refusal("run_still_running", text)


def _require_stopped(store: FileRunStore, record: RunRecord) -> None:
    """Refuse a run that waits, has ended or failed for good, naming the right command."""
    run_id, status = record.run_id, record.status
    if record.cancel is not None or status is RunStatus.CANCELLED:
        code, text = "run_cancelled", f"was cancelled; `leafcutter result {run_id}` shows it"
    elif status is RunStatus.WAITING_HUMAN:
        code, text = "run_waits_for_answer", (
            "waits for the answer of a person; give it with `leafcutter answer`")
        asked = store.list_interactions(run_id)
        if asked and all(answered for _, answered in asked):
            text = ("says it waits although its question is answered; giving the same answer "
                    "again from Atlas starts it")
    elif status is RunStatus.WAITING_HOST:
        code, text = "run_waiting", (
            f"waits for something outside it, such as the checks of its pull request; follow it "
            f"with `leafcutter wait {run_id}`")
    elif status is RunStatus.COMPLETED:
        code, text = "run_completed", f"is completed; `leafcutter result {run_id}` shows it"
    elif status is RunStatus.RUNNING or (
            status is RunStatus.FAILED and record.failure is not None
            and record.failure.restartable):
        return
    else:
        code, text = "run_not_restartable", (
            f"ended as {status.value} and cannot be continued; `leafcutter result {run_id}` "
            "shows why, and `leafcutter run` starts a new one")
    raise Refusal(code, f"Run {run_id} {text}.")


def _require_open(store: FileRunStore, record: RunRecord, *, own_lock: bool = False) -> None:
    """Refuse a run a person signed off by hand."""
    if sign_off.of(store, record, own_lock=own_lock):
        raise Refusal("run_signed_off", sign_off.closed_text(record.run_id))


def _require_no_process(store: FileRunStore, record: RunRecord) -> None:
    """Refuse while a process has the run."""
    wait = {} if record.status is RunStatus.RUNNING else {"timeout": _ENDING_SECONDS}
    folder = store.run_dir(record.run_id)
    for name in (liveness.START_CHILD, liveness.PROCESS_LOCK, liveness.DRIVE_LOCK):
        if liveness.held(folder / name, **wait):
            raise _still_running(record.run_id)


def _require_same_route(
    registry: Mapping[str, Route], store: FileRunStore, record: RunRecord,
) -> None:
    """ADR-084 section 9.5: continue only on the route the run started on."""
    route = registry.get(record.route or "") or next(
        (item for item in registry.values() if item.run_kind == record.run_kind), None)
    if route is None or route.load_continue is None:
        text = f"This install cannot continue a run of the route of {record.run_id}."
        raise Refusal("route_unavailable", text)
    try:
        installed = route_fingerprint(route)
    except ImportError as exc:
        logger.warning("route %s cannot be loaded: %s", route.name, exc)
        text = f"The route '{route.name}' is not part of this install: {exc}"
        raise Refusal("route_unavailable", text) from exc
    recorded = record.route_fingerprint
    if recorded is None and liveness.has_checkpoint(store, record.run_id):
        text = (f"Run {record.run_id} recorded no route fingerprint, so it cannot be shown that "
                f"the installed route ({installed}) is the one it started on.")
        raise Refusal("route_fingerprint_missing", text)
    if recorded is not None and recorded != installed:
        text = (f"Run {record.run_id} cannot be continued: it started on route fingerprint "
                f"{recorded} and the installed route has {installed}.")
        raise Refusal("route_changed", text)


def _require_workspace(store: FileRunStore, record: RunRecord) -> None:
    """Refuse a run whose workspace is gone or on another branch."""
    try:
        folder = worker.requested_workspace(store, record.run_id)
        ledger = store.run_dir(record.run_id) / "ledger.json"
        branch = record.branch
        if branch is None and ledger.is_file():
            branch = json.loads(ledger.read_text(encoding="utf-8")).get("branch")
        if folder is None:
            if not liveness.has_checkpoint(store, record.run_id):
                text = f"Run {record.run_id} saved no step and no request to start it from."
                raise Refusal("run_not_continuable", text)
            return
        workspace.check(folder, branch)
    except workspace.WorkspaceUnavailable as exc:
        logger.warning("run %s: %s", record.run_id, exc)
        text = f"Run {record.run_id} is not continued: {exc}."
        raise Refusal("workspace_unavailable", text) from exc


def _record_request(store: FileRunStore, run_id: str) -> None:
    """Note on the run that it was asked to continue, and through which channel."""
    session = any(os.environ.get(marker) for marker in run_control.HOST_CLI_MARKERS)
    channel = "session" if session else "terminal"
    with file_lock(store.run_dir(run_id) / "run.lock"):
        seq = max((event.seq for event in store.read_events(run_id)), default=-1) + 1
        store.append_event(RunEvent(
            seq=seq, run_id=run_id, kind=_EVENT, at=utc_now(), refs={"channel": channel},
            detail="asked to continue"))


def _say_running(store: FileRunStore, run_id: str) -> None:
    """Show a failed run as running from now on; its failure stays for the route to read."""
    for _ in range(_ATTEMPTS):
        record = store.get_run(run_id)
        if record.status is not RunStatus.FAILED:
            return
        now = utc_now()
        change = StatusChange(by="runner", channel=None, at=now, why="continue requested")
        updated = record.model_copy(update={
            "status": RunStatus.RUNNING, "updated_at": now, "last_status_change": change})
        if store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


def _say_stopped_again(store: FileRunStore, before: RunRecord) -> None:
    """Undo `_say_running`: no process took the run, so it stays the failed run it was."""
    if before.status is not RunStatus.FAILED:
        return
    for _ in range(_ATTEMPTS):
        record = store.get_run(before.run_id)
        if record.status is not RunStatus.RUNNING or record.failure != before.failure:
            return
        now = utc_now()
        change = StatusChange(by="runner", channel=None, at=now, why="continue did not start")
        updated = record.model_copy(update={
            "status": before.status, "updated_at": now, "last_status_change": change})
        if store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(before.run_id)


def _start(
    store: FileRunStore, run_id: str, install_root: Path,
    worker_command: Sequence[str] | None,
) -> None:
    """Start the continued process; the caller holds start.lock."""
    _record_request(store, run_id)
    before = store.get_run(run_id)
    _say_running(store, run_id)
    command = [*worker.worker_line(install_root, worker_command), run_id, continuation.FLAG]
    taken = False
    try:
        try:
            taken = launch.launch(command, store.run_dir(run_id), worker.LOG_FILE)
        except OSError as exc:
            logger.warning("cannot continue run %s: %s", run_id, exc)
            text = f"The run's process could not be started: {exc}"
            raise Refusal("worker_start_failed", text) from exc
        if not taken:
            text = f"The run's process ended at once; read {worker.LOG_FILE} in the run's folder."
            raise Refusal("worker_start_failed", text)
    finally:
        if not taken:
            _say_stopped_again(store, before)


def resume(
    install_root: Path, run_id: str, routes: Mapping[str, Route] | None = None,
    worker_command: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Continue a stopped run in a new process and answer at once.

    Args:
        install_root: The deployed .leafcutter install root.
        run_id: The run.
        routes: The route registry; the installed one when None.
        worker_command: The program and arguments that run the worker; the install's when None.

    Returns:
        dict: {run_id, status, run_dir}.

    Raises:
        Refusal: If the run cannot be continued. Its status and steps are then as before; a
            start that failed stays noted in its events.
    """
    registry = ROUTES if routes is None else routes
    store = run_control.open_run_store(install_root, run_id)
    try:
        facts = run_facts.load(store, run_id)
        if facts.is_decision or not liveness.is_route_run(facts.record):
            text = (f"Run {run_id} is a decision run; continue it with "
                    "`python -m kernel resume`.")
            raise Refusal("not_a_route_run", text)
        _require_open(store, facts.record)
        _require_stopped(store, facts.record)
        with launch.starting(store.run_dir(run_id), _START_WAIT_SECONDS):
            record = store.get_run(run_id)
            _require_stopped(store, record)
            _require_no_process(store, record)
            _require_open(store, record, own_lock=True)
            _require_same_route(registry, store, record)
            _require_workspace(store, record)
            _start(store, run_id, install_root, worker_command)
    except liveness.Taken as exc:
        raise _still_running(run_id) from exc
    except (OSError, ValueError, LookupError, RunStoreCorrupt, RunRecordContended) as exc:
        logger.warning("cannot continue run %s: %s", run_id, type(exc).__name__)
        text = f"The run's records could not be read or written: {exc}"
        raise Refusal("run_unreadable", text) from exc
    return {"run_id": run_id, "status": "running", "run_dir": str(store.run_dir(run_id))}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A signed-off run is not continued. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: The `resume` command. (#DK-900f-2) (#DK-900f-2-i)
# - 2026-12-26 [python-coder]: A starting process counts as one; a start that fails leaves a
#   failed run failed. (#DK-900f-2) (#DK-900f-2-i)
# ====================================================================
