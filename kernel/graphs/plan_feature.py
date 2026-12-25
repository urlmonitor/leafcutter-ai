"""
MODULE: kernel.graphs.plan_feature
GOAL: The planning route's public entry: start a planning run, continue it with a decision at
    its gate or after a failure, and read its state.
BUSINESS CONTEXT: DK-900d-1 / ADR-086 tier 1. A planning request goes through triage,
    classification and the authoring roles, with a check, an approval gate and a stage save
    after each author; only the model steps cost anything.
ARCHITECTURE: The graph lies in kernel.graphs.planning. State and checkpoint live in the run's
    own folder under the shared run location, so a run outlives its workspace and process. One
    process drives a run at a time (drive.lock). Importing this module loads LangGraph, so only
    graph callers import it.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import date
import logging
from pathlib import Path
import secrets
from typing import Any, cast

from langgraph.types import Command

from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control, runtime
from kernel.graphs.planning.drive import drive, redraft_if_refused, snapshot
from kernel.graphs.planning.gate_steps import record_decision
from kernel.graphs.planning.request import (
    DecisionRefused,
    PendingGate,
    PlanningOutcome,
    PlanningRefused,
    PlanningRequest,
    StageStop,
)
from kernel.graphs.planning.routing import planning_stages
from kernel.graphs.planning.save_steps import unchanged
from kernel.graphs.planning.state import PlanningState, RunEnv
from kernel.graphs.planning.workspace import authoring_branch
from kernel.graphs.record_fields import run_name
from kernel.persistence.base import RunNotFound
from kernel.persistence.fsutil import file_lock

__all__ = [
    "DecisionRefused", "PendingGate", "PlanningOutcome", "PlanningRefused", "PlanningRequest",
    "continue_planning_run", "planning_stages", "read_planning_state", "resume_planning_run", "start_planning_run",
]

logger = logging.getLogger(__name__)

_RUN_KIND = "planning"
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


def start_planning_run(
    request: PlanningRequest, *, install_root: Path, workspace: Path, run_id: str | None = None,
    settings_file: Path | None = None,
) -> PlanningOutcome:
    """Start a planning run and drive it to its first gate or its end.

    Args:
        request: What to plan.
        install_root: The deployed .leafcutter install root.
        workspace: The authoring workspace: a git work tree on its own branch.
        run_id: The run's id. A record that already exists (the `run` command writes it first)
            is adopted; without an id a new one is made.
        settings_file: Model step settings overriding model_steps.json.

    Returns:
        PlanningOutcome: Waiting at a gate, completed, or failed with the failure recorded.

    Raises:
        PlanningRefused: If the workspace is on main or no work tree, or the run already has a
            checkpoint. Nothing is changed.
    """
    root = Path(workspace).resolve()
    branch = authoring_branch(root)
    env = _env(install_root, run_id or f"pf-{date.today():%Y%m%d}-{secrets.token_hex(4)}")
    with _driving(env, PlanningRefused):
        if snapshot(env)[0]:
            message = f"run {env.run_id} was already started; it has a checkpoint"
            raise PlanningRefused(message)
        runtime.open_run(env.store, env.run_id, run_kind=_RUN_KIND, name=run_name(request.text),
                         branch=branch)
        return drive(env, {
            "request": request.text, "component": request.component, "flow": request.flow,
            "nodes": list(request.nodes), "workspace": str(root), "priority": None,
            "settings_file": str(Path(settings_file).resolve()) if settings_file else None,
            "classification": {}, "saved_artifacts": [], "paused_at_gate": None,
            "cancelled": False})


def resume_planning_run(
    run_id: str, decision: Mapping[str, Any], *, install_root: Path,
) -> PlanningOutcome:
    """Continue a run with a decision for the gate it waits at (library use; unverified).

    Sending the same decision again continues a run whose process died before the gate took it.

    Args:
        run_id: The waiting run.
        decision: {"gate_id", "action"} and, at the final gate, "priority".
        install_root: The deployed .leafcutter install root.

    Returns:
        PlanningOutcome: Waiting at the next gate, completed, cancelled or failed.

    Raises:
        DecisionRefused: If the run does not wait at that gate or the gate does not offer the
            action. Nothing is changed.
    """
    env = _env(install_root, run_id)
    try:
        record = env.store.get_run(run_id)
    except RunNotFound as exc:
        raise DecisionRefused(str(exc)) from exc
    with _driving(env, DecisionRefused):
        record = env.store.get_run(run_id)
        values, waiting = snapshot(env)
        gate = waiting[0] if waiting and waiting[0].startswith("gate_") else None
        unfinished = record.status in (RunStatus.WAITING_HUMAN, RunStatus.RUNNING)
        if record.run_kind != _RUN_KIND or gate is None or not unfinished:
            message = f"run {run_id} does not wait at a planning gate ({record.status.value})"
            raise DecisionRefused(message)
        _check_workspace(env, values, gate, decision)
        answer = record_decision(env, gate, values["interaction_id"], decision)
        runtime.set_run_status(env.store, run_id, RunStatus.RUNNING,
                               f"{gate} answered {answer['action']} (sender not verified)")
        return drive(env, Command(resume=answer))


def _check_workspace(
    env: RunEnv, values: Mapping[str, Any], gate: str, decision: Mapping[str, Any],
) -> None:
    """Refuse an approval the workspace cannot take, while the decision is still open."""
    if decision.get("action") != "approve":
        return
    try:
        unchanged(env, cast("PlanningState", values), gate)
    except StageStop as stop:
        logger.warning("run %s: %s", env.run_id, stop)
        raise DecisionRefused(stop.remedy) from stop


def continue_planning_run(run_id: str, *, install_root: Path) -> PlanningOutcome:
    """Continue a run that stopped by a failure or a crash, repeating only the unfinished step.

    After a draft failed its content check, the step repeated is its author: one new attempt per
    call, with the findings in its goal and a usage record of its own.

    Args:
        run_id: A run with a checkpoint and no pending gate, failed and restartable, or still
            "running" while no process drives it.
        install_root: The deployed .leafcutter install root.

    Returns:
        PlanningOutcome: Waiting at a gate, completed, or failed with the failure recorded.

    Raises:
        PlanningRefused: If there is no such run, another process drives it, it waits at a gate
            or it has ended. Nothing is changed.
    """
    env = _env(install_root, run_id)
    try:
        env.store.get_run(run_id)
    except RunNotFound as exc:
        raise PlanningRefused(str(exc)) from exc
    with _driving(env, PlanningRefused):
        record = env.store.get_run(run_id)
        values, waiting = snapshot(env)
        if record.run_kind != _RUN_KIND or not values or not waiting:
            message = f"run {run_id} has no unfinished planning step ({record.status.value})"
            raise PlanningRefused(message)
        if waiting[0].startswith("gate_"):
            message = f"run {run_id} waits at {waiting[0]}; answer it instead"
            raise PlanningRefused(message)
        stopped = record.status is RunStatus.FAILED and record.failure is not None \
            and record.failure.restartable
        if not (stopped or record.status is RunStatus.RUNNING):
            message = f"run {run_id} cannot be continued ({record.status.value})"
            raise PlanningRefused(message)
        redraft_if_refused(env, record.failure)
        runtime.set_run_status(env.store, run_id, RunStatus.RUNNING, "continued")
        return drive(env, None)


def read_planning_state(run_id: str, *, install_root: Path) -> Mapping[str, Any]:
    """Return the checkpointed state of a planning run.

    It holds, among others, request, component, route, pt_outcome, paused_at_gate, ac_ids,
    branch and priority.

    Raises:
        RunNotFound: If there is no such planning run.
    """
    values, _ = snapshot(_env(install_root, run_id))
    if not values:
        raise RunNotFound(run_id)
    return {"route": None, "pt_outcome": None, "ac_ids": [], "branch": None, **values}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Public entry of the planning route. (#DK-900d-1)
# ====================================================================
