"""
MODULE: kernel.graphs.build_run.api
GOAL: The build route's public calls: start a run, continue it with a decision or after a
    failure, and read its state.
BUSINESS CONTEXT: DK-900b-1. One approved requirement is built as a run that code drives.
ARCHITECTURE: State and checkpoint live in the run's own folder under the shared run
    location, so a run outlives its process. One process drives a run at a time (drive.lock).
    Every check that can refuse runs before the first node, so before the first model call.
    Importing this module loads LangGraph.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
import logging
from pathlib import Path
import secrets
from typing import Any

from langgraph.types import Command

from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control, runtime
from kernel.graphs.build_run import preflight
from kernel.graphs.build_run.drive import (
    MERGE_WAIT,
    drive,
    fail,
    outcome,
    snapshot,
)
from kernel.graphs.build_run.gate_steps import gate_id, pending_stage, record_decision
from kernel.graphs.build_run.request import (
    BuildOutcome,
    BuildRefused,
    BuildRequest,
    DecisionRefused,
    StageStop,
)
from kernel.graphs.build_run.state import RunEnv
from kernel.graphs.build_run.tree import Ledger
from kernel.persistence.base import RunNotFound
from kernel.persistence.fsutil import file_lock

logger = logging.getLogger(__name__)

_RUN_KIND = "build"
_LOCK_SECONDS = 5


def _env(install_root: Path, run_id: str) -> RunEnv:
    """Bind one drive to the project's shared run location."""
    install = Path(install_root).resolve()
    store = run_control.open_store(install)
    return RunEnv(run_id, install, store, store.run_dir(run_id))


@contextmanager
def _driving(env: RunEnv, refusal: type[ValueError]) -> Iterator[None]:
    """Hold the run for this process; refuse while another one drives it."""
    env.run_dir.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(env.run_dir / "drive.lock", timeout=_LOCK_SECONDS):
            yield
    except TimeoutError as exc:
        logger.warning("run %s is being driven: %s", env.run_id, exc)
        message = f"run {env.run_id} is being driven by another process"
        raise refusal(message) from exc


def start_build_run(
    request: BuildRequest, *, install_root: Path, workspace: Path, run_id: str | None = None,
    settings_file: Path | None = None,
) -> BuildOutcome:
    """Build one requirement until the run waits, completes or fails.

    Args:
        request: The requirement.
        install_root: The deployed .leafcutter install root.
        workspace: A git work tree on its own branch.
        run_id: The run's id. A record that already exists (the `run` command writes it first)
            is adopted; without an id a new one is made.
        settings_file: Model step settings overriding model_steps.json.

    Returns:
        BuildOutcome: A start that is not allowed returns status "failed" with the reason on
            the run record; nothing was claimed, written or paid for.

    Raises:
        BuildRefused: If the run already has a checkpoint or is driven. Nothing is changed.
    """
    root = Path(workspace).resolve()
    env = _env(install_root, run_id or f"gr-build-{secrets.randbelow(10**8):08d}")
    settings = Path(settings_file).resolve() if settings_file else None
    with _driving(env, BuildRefused):
        if snapshot(env)[0]:
            message = f"run {env.run_id} was already started; it has a checkpoint"
            raise BuildRefused(message)
        runtime.open_run(env.store, env.run_id, run_kind=_RUN_KIND, name=request.ac_id)
        runtime.set_run_status(env.store, env.run_id, RunStatus.RUNNING, "started")
        try:
            facts = preflight.check(env, request.ac_id, root, settings)
            Ledger(env.run_dir, root).begin(facts.branch)
        except StageStop as stop:
            logger.warning("run %s refused: %s", env.run_id, stop)
            stop.node, stop.restartable = "start", False
            fail(env, stop)
            return outcome(env)
        except (OSError, ValueError, RuntimeError) as exc:
            logger.warning("run %s cannot start: %s", env.run_id, exc)
            fail(env, StageStop("start", kind="crashed", code="start_failed",
                                restartable=False, remedy=f"{type(exc).__name__}: {exc}"))
            return outcome(env)
        return drive(env, {
            "ac_id": request.ac_id, "workspace": str(root), "branch": facts.branch,
            "settings_file": str(settings) if settings else None,
            "record_path": facts.record_path, "requirement": facts.requirement,
            "declared": facts.declared, "sources": facts.sources, "merged": False})


def _record(env: RunEnv, refusal: type[ValueError]) -> Any:
    """Return the run's record, or refuse when there is no such build run."""
    try:
        record = env.store.get_run(env.run_id)
    except RunNotFound as exc:
        raise refusal(str(exc)) from exc
    if record.run_kind != _RUN_KIND:
        message = f"run {env.run_id} is no build run"
        raise refusal(message)
    return record


def _checks_event(env: RunEnv, decision: Mapping[str, Any]) -> dict[str, Any]:
    """Return a well-formed notification about this run's pull request, or refuse.

    The number is required once the event ends the watch (merged or closed); given earlier it
    must be the right one too.
    """
    counts = (decision.get("checks_done"), decision.get("checks_total"))
    if decision.get("event") != "checks" or not isinstance(decision.get("merged"), bool) \
            or not all(isinstance(value, int) for value in counts):
        message = "the run waits for {event: 'checks', checks_done, checks_total, merged}"
        raise DecisionRefused(message)
    opened = runtime.completed_step(env.store, env.run_id, "push")
    number = ((opened.output if opened else None) or {}).get("pr_number")
    ends = decision["merged"] or decision.get("closed") is True
    if (ends or "pr_number" in decision) and decision.get("pr_number") != number:
        message = (f"this run watches pull request {number}; the notification names "
                   f"{decision.get('pr_number')}")
        raise DecisionRefused(message)
    return {name: decision[name]
            for name in ("event", "checks_done", "checks_total", "merged", "closed", "pr_number")
            if name in decision}


def resume_build_run(
    run_id: str, decision: Mapping[str, Any], *, install_root: Path,
) -> BuildOutcome:
    """Continue a waiting run with a gate decision or a notification of the checks.

    Args:
        run_id: The waiting run.
        decision: {"gate_id", "action"} at a gate, or the checks event at the merge watch
            (pr_number required with merged or closed).
        install_root: The deployed .leafcutter install root.

    Returns:
        BuildOutcome: Waiting again, completed, cancelled or failed.

    Raises:
        DecisionRefused: If the run does not wait for this. Nothing is changed.
    """
    env = _env(install_root, run_id)
    _record(env, DecisionRefused)
    with _driving(env, DecisionRefused):
        record = _record(env, DecisionRefused)
        values, waiting = snapshot(env)
        stage = pending_stage(values, waiting)
        if record.status is RunStatus.WAITING_HUMAN and stage:
            answer = record_decision(env, gate_id(stage), values["interaction_id"], decision)
            why = f"the {stage} was answered {answer['action']} (sender not verified)"
        elif record.status in (RunStatus.WAITING_HOST, RunStatus.RUNNING) \
                and waiting == (MERGE_WAIT,):
            answer, why = _checks_event(env, decision), "the checks reported"
        else:
            message = f"run {run_id} waits for no decision ({record.status.value})"
            raise DecisionRefused(message)
        runtime.set_run_status(env.store, run_id, RunStatus.RUNNING, why)
        return drive(env, Command(resume=answer))


def continue_build_run(run_id: str, *, install_root: Path) -> BuildOutcome:
    """Continue a run that stopped by a failure or a killed process at its unfinished step.

    Args:
        run_id: A run with a checkpoint that is failed and restartable, or still "running"
            while no process drives it.
        install_root: The deployed .leafcutter install root.

    Returns:
        BuildOutcome: Waiting, completed, or failed with the failure recorded.

    Raises:
        BuildRefused: If there is no such run, another process drives it, it waits for a
            decision or it has ended. Nothing is changed.
    """
    env = _env(install_root, run_id)
    _record(env, BuildRefused)
    with _driving(env, BuildRefused):
        record = _record(env, BuildRefused)
        values, waiting = snapshot(env)
        stopped = record.status is RunStatus.FAILED and record.failure is not None \
            and record.failure.restartable
        if not values or not waiting or not (stopped or record.status is RunStatus.RUNNING):
            message = f"run {run_id} cannot be continued ({record.status.value})"
            raise BuildRefused(message)
        runtime.set_run_status(env.store, run_id, RunStatus.RUNNING, "continued")
        return drive(env, None)


def read_build_state(run_id: str, *, install_root: Path) -> Mapping[str, Any]:
    """Return the checkpointed state of a build run and its counts of model and code steps.

    Raises:
        RunNotFound: If there is no such build run.
    """
    env = _env(install_root, run_id)
    values, _ = snapshot(env)
    if not values:
        raise RunNotFound(run_id)
    steps = [step for step in env.store.read_step_runs(run_id) if step.outcome == "completed"]
    return {**values,
            "model_steps": sum(step.model_called for step in steps),
            "code_steps": sum(step.node_kind == "code" for step in steps)}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Public calls of the build route. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: A notification of any pull request ended the run. (#DK-900b-1)
# ====================================================================
