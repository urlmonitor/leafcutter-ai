"""
MODULE: kernel.graphs.worker
GOAL: Start a run in its own process, and be that process.
BUSINESS CONTEXT: DK-900e-1 / ADR-084 section 1.3. The caller gets the run id at once and takes
    no further part: no step result passes back through it and it chooses no next step.
ARCHITECTURE: start_run refuses before anything is written (unknown route, unreadable or
    refused request, route not installed), writes the run record and <run>/request.json, then
    starts the worker detached with an argument list (kernel.graphs.resuming.launch); its output
    goes to <run>/worker.log.
    main is the worker: it rebuilds the request and calls the route's start entry. Loads no
    LangGraph itself. The starting channel is read from the caller's environment and arguments:
    it is recorded, it proves nothing about who called. The worker holds the run's process.lock
    for its whole life, so a killed one is seen (kernel.graphs.resuming.liveness).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import subprocess
import sys
from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from kernel.contracts.base import sha256_hex, utc_now
from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control
from kernel.graphs.answering.continuation import RunHeld, resume_run
from kernel.graphs.record_fields import started_change
from kernel.graphs.resuming import continuation, launch, liveness
from kernel.graphs.resuming.workspace import WorkspaceUnavailable
from kernel.graphs.routes import ROUTES, Route
from kernel.graphs.run_control import Refusal
from kernel.persistence.base import NodeFailure, RunAlreadyExists, RunRecord, StartChannel
from kernel.persistence.fsutil import atomic_write_bytes
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_REQUEST_FILE = "request.json"
LOG_FILE = "worker.log"
_RESUME = "--resume"
_OPTIONS = ("--request", "--workspace", "--started-via")
_USAGE = "'run' takes: " + " ".join(run_control.COMMANDS["run"]["arguments"])
_ATTEMPTS = 5
_KERNEL_ROOT = Path(__file__).resolve().parents[2]
_BOOTSTRAP = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
    "from kernel.graphs.worker import main; "
    "sys.exit(main(sys.argv[3:], install_root=Path(sys.argv[2])))")


class RouteNotInstalled(LookupError):
    """The worker was handed a run of a route its install does not register."""

    def __init__(self, name: str) -> None:
        """Build the message from the route name."""
        super().__init__(f"the route '{name}' is not registered in this install")


def _parse(argv: Sequence[str]) -> tuple[str, list[str], dict[str, str]]:
    """Split the arguments of `run` into route, subject ids and options, or refuse."""
    if not argv or argv[0].startswith("-"):
        raise Refusal("usage", _USAGE)
    subjects: list[str] = []
    options: dict[str, str] = {}
    rest = iter(argv[1:])
    for word in rest:
        if not word.startswith("-"):
            subjects.append(word)
            continue
        value = next(rest, None)
        if word not in _OPTIONS or word in options or value is None:
            raise Refusal("usage", _USAGE)
        options[word] = value
    atlas = run_control.ATLAS_START_ARGUMENTS
    if options.get(atlas[0], atlas[1]) != atlas[1]:
        raise Refusal("usage", _USAGE)
    return argv[0], subjects, options


def _channel(options: Mapping[str, str]) -> StartChannel:
    """Return the channel to record: a host-CLI marker wins over the Atlas arguments."""
    if any(os.environ.get(marker) for marker in run_control.HOST_CLI_MARKERS):
        return "session"
    return "atlas" if run_control.ATLAS_START_ARGUMENTS[0] in options else "terminal"


def _request_fields(path: str | None) -> dict[str, Any]:
    """Return the fields of the --request file, or refuse."""
    if path is None:
        return {}
    try:
        fields = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("cannot read the request file %s: %s", path, exc)
        raise Refusal("request_refused", f"The request file cannot be read: {exc}") from exc
    if not isinstance(fields, dict):
        text = "The request file must contain a JSON object."
        raise Refusal("request_refused", text)
    return fields


def _workspace(named: str | None) -> Path:
    """Return the workspace of the run: the named folder or the caller's, or refuse."""
    path = Path(os.path.abspath(named or os.getcwd()))
    if not path.is_dir():
        raise Refusal("request_refused", f"There is no workspace folder {path}.")
    return path


def _resolve(registry: Mapping[str, Route], name: str) -> Route:
    """Return the route of exactly this name, or refuse naming the registered ones."""
    route = registry.get(name)
    if route is None:
        registered = list(registry)
        text = f"There is no route '{name}'. Registered routes: {', '.join(registered)}."
        raise Refusal("unknown_route", text, requested=name, registered=registered)
    return route


def _check_request(route: Route, subjects: list[str], fields: dict[str, Any]) -> None:
    """Let the route say whether it takes this request, before anything is written."""
    try:
        factory, _ = route.load()
    except ImportError as exc:
        logger.warning("route %s cannot be loaded: %s", route.name, exc)
        text = f"The route '{route.name}' is not part of this install: {exc}"
        raise Refusal("route_unavailable", text) from exc
    try:
        factory(*subjects, **fields)
    except (ValueError, TypeError) as exc:
        logger.warning("route %s refused the request: %s", route.name, exc)
        raise Refusal("request_refused", str(exc)) from exc


def _create_record(
    store: FileRunStore, route: str, subjects: list[str], channel: StartChannel
) -> str:
    """Write the run record under a new run id and return the id."""
    now = utc_now()
    change = started_change(now).model_copy(
        update={"channel": None if channel == "session" else channel})
    for _ in range(_ATTEMPTS):
        run_id = f"gr-{route.split('-')[0]}-{secrets.randbelow(10**8):08d}"
        record = RunRecord(
            run_id=run_id, root_task_id=f"route:{route}", route=route, subject_ids=subjects,
            started_at=now, started_via=channel, created_at=now, updated_at=now,
            last_status_change=change)
        try:
            store.create_run(record)
        except RunAlreadyExists:
            logger.warning("run id %s is taken, drawing another", run_id)
            continue
        except OSError as exc:
            logger.warning("cannot write the run record of %s: %s", run_id, exc)
            text = f"The run record cannot be written: {exc}"
            raise Refusal("run_root_unwritable", text) from exc
        return run_id
    text = "No free run id was found."
    raise Refusal("run_root_unwritable", text)


def _restartable_answer(
    registry: Mapping[str, Route], store: FileRunStore, run_id: str
) -> bool:
    """Say whether a failed continuation of this run can be continued again."""
    route = registry.get(store.get_run(run_id).route or "")
    return route is not None and route.restartable_answer


def _fail(
    store: FileRunStore, run_id: str, code: str, remedy: str, *, restartable: bool = False
) -> None:
    """Record that a run that still says running has failed; any other state is kept."""
    for _ in range(_ATTEMPTS):
        record = store.get_run(run_id)
        if record.status is not RunStatus.RUNNING:
            return
        node = record.route or "start"
        failure = NodeFailure(
            node=node, kind="crashed", code=code, attempt=1, handling="M3",
            restartable=restartable,
            input_fingerprint=f"sha256:{sha256_hex(f'{node} {record.subject_ids}')}",
            remedy=remedy)
        now = utc_now()
        change = started_change(now).model_copy(update={"why": remedy})
        updated = record.model_copy(update={
            "status": RunStatus.FAILED, "failure": failure, "updated_at": now,
            "last_status_change": change})
        if store.compare_and_update(updated, record.state_revision):
            return
    logger.warning("run %s kept changing; its failure %s is not recorded", run_id, code)


def start_run(
    argv: Sequence[str], install_root: Path, routes: Mapping[str, Route] | None = None,
    worker_command: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Start a run in its own process and answer at once.

    Args:
        argv: The arguments after `run`.
        install_root: The deployed .leafcutter install root.
        routes: The route registry; the installed one when None.
        worker_command: The program and arguments that run the worker; the install's when None.

    Returns:
        dict: {run_id, status, route, run_dir}.

    Raises:
        Refusal: If the run cannot be started; nothing is left saying running.
    """
    name, subjects, options = _parse(argv)
    route = _resolve(ROUTES if routes is None else routes, name)
    fields = _request_fields(options.get("--request"))
    workspace = _workspace(options.get("--workspace"))
    _check_request(route, subjects, fields)
    store = run_control.open_store(install_root)
    run_id = _create_record(store, name, subjects, _channel(options))
    run_dir = store.run_dir(run_id)
    command = worker_line(install_root, worker_command)
    job = {"route": name, "subject_ids": subjects, "fields": fields,
           "workspace": str(workspace)}
    try:
        with launch.starting(run_dir):
            atomic_write_bytes(
                run_dir / _REQUEST_FILE, json.dumps(job, indent=2).encode("utf-8"))
            launch.launch([*command, run_id], run_dir, LOG_FILE)
    except (OSError, ValueError, subprocess.SubprocessError, liveness.Taken) as exc:
        logger.warning("cannot start the worker of run %s: %s", run_id, exc)
        text = f"The run's process could not be started: {exc}"
        _fail(store, run_id, "worker_start_failed", text)
        raise Refusal("worker_start_failed", text) from exc
    return {"run_id": run_id, "status": "running", "route": name, "run_dir": str(run_dir)}


def worker_line(install_root: Path, worker_command: Sequence[str] | None) -> list[str]:
    """Return the program and arguments that a run id is appended to."""
    return list(worker_command or (
        sys.executable, "-I", "-B", "-u", "-X", "utf8", "-c", _BOOTSTRAP, str(_KERNEL_ROOT),
        str(install_root)))


def requested_workspace(store: FileRunStore, run_id: str) -> Path | None:
    """Return the workspace a run was started in, or None for a run without a request.

    Raises:
        OSError: If the request cannot be read.
        ValueError: If it is no JSON.
    """
    path = store.run_dir(run_id) / _REQUEST_FILE
    if not path.is_file():
        return None
    named = json.loads(path.read_text(encoding="utf-8")).get("workspace")
    return Path(named) if named else None


def start_continuation(
    store: FileRunStore, run_id: str, interaction_id: str, install_root: Path,
    worker_command: Sequence[str] | None = None, routes: Mapping[str, Route] | None = None,
) -> None:
    """Start the process that continues an answered run; the caller holds launch.starting.

    Raises:
        Refusal: If the process cannot be started; the run is then recorded as failed.
    """
    run_dir = store.run_dir(run_id)
    line = [*worker_line(install_root, worker_command), run_id, _RESUME, interaction_id]
    try:
        launch.launch(line, run_dir, LOG_FILE)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logger.warning("cannot continue run %s: %s", run_id, exc)
        text = f"The answer is recorded, but the run's process could not be started: {exc}"
        registry = ROUTES if routes is None else routes
        _fail(store, run_id, "worker_start_failed", text,
              restartable=_restartable_answer(registry, store, run_id))
        raise Refusal("worker_start_failed", text) from exc


def _drive(
    registry: Mapping[str, Route], job: Mapping[str, Any], install_root: Path, run_id: str
) -> None:
    """Rebuild the request and hand the run to its route."""
    route = registry.get(job["route"])
    if route is None:
        raise RouteNotInstalled(job["route"])
    factory, start = route.load()
    request = factory(*job["subject_ids"], **job["fields"])
    start(request, install_root=install_root, workspace=Path(job["workspace"]), run_id=run_id)


def main(
    args: list[str], *, install_root: Path, routes: Mapping[str, Route] | None = None
) -> int:
    """Be the process of one run.

    Args:
        args: The run id, for an answered run `--resume <interaction-id>` and for a continued
            one `--continue`.
        install_root: The deployed .leafcutter install root.
        routes: The route registry; the installed one when None.

    Returns:
        int: 0 when the route's entry returned, 1 when it raised, could not be called or another
            process has the run.
    """
    run_id = args[0]
    try:
        store = run_control.open_store(install_root)
        resumed, continued = args[1:2] == [_RESUME], args[1:2] == [continuation.FLAG]
        request = store.run_dir(run_id) / _REQUEST_FILE
        job = {} if resumed or (continued and not request.is_file()) else json.loads(
            request.read_text(encoding="utf-8"))
    except (Refusal, OSError, ValueError):
        logger.exception("the worker of run %s cannot read its request", run_id)
        return 1
    registry = ROUTES if routes is None else routes
    try:
        with liveness.own_run(store.run_dir(run_id)):
            return _carry_out(registry, store, job, install_root, args)
    except liveness.Taken as exc:  # its holder writes how the run stands
        logger.warning("run %s is left to the process that has it: %s", run_id, exc)
        return 1
    except OSError as exc:
        logger.warning("the worker of run %s cannot take the run: %s", run_id, exc)
        _fail(store, run_id, "worker_failed", f"The run's lock cannot be taken: {exc}")
        return 1


def _carry_out(
    registry: Mapping[str, Route], store: FileRunStore, job: Mapping[str, Any],
    install_root: Path, args: list[str],
) -> int:
    """Do the run's work; a failure is recorded while the process still holds the run."""
    run_id, how = args[0], args[1:2]
    try:
        if how == [_RESUME]:
            resume_run(registry, store, run_id, args[2], install_root)
        elif how == [continuation.FLAG]:
            continuation.continue_run(
                registry, store, run_id, install_root,
                partial(_drive, registry, job, install_root, run_id))
        else:
            _drive(registry, job, install_root, run_id)
    except RunHeld as exc:
        logger.warning("run %s is left to the process that drives it: %s", run_id, exc)
        return 1
    except WorkspaceUnavailable as exc:
        logger.warning("run %s: %s", run_id, exc)
        _fail(store, run_id, "workspace_not_ready", str(exc), restartable=True)
        return 1
    except Exception as exc:
        logger.exception("run %s failed in its worker", run_id)
        # A ValueError is a refusal whose own text tells the person what to change.
        remedy = str(exc) if isinstance(exc, ValueError) else (
            f"{type(exc).__name__}; read {LOG_FILE} in the run's folder.")
        _fail(store, run_id, "worker_failed", remedy,
              restartable=bool(how) and _restartable_answer(registry, store, run_id))
        return 1
    return 0

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The process holds the run while it lives and also continues a
#   stopped run. (#DK-900f-2)
# - 2026-12-25 [python-coder]: A worker that finds the run held writes nothing. (#DK-900d-2)
# - 2026-12-25 [python-coder]: A continuation that fails stays restartable where the route
#   says so, so the recorded answer is not stranded. (#DK-900d-2)
# - 2026-12-25 [python-coder]: The process also continues an answered run. (#DK-900f-1)
# - 2026-12-25 [python-coder]: One run, one detached process. The start and the worker share
#   this module: run_control.py was full and kernel/graphs is near its folder limit. (#DK-900e-1)
# ====================================================================
