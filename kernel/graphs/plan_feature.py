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

from collections.abc import Mapping
from datetime import date
import logging
from pathlib import Path
import secrets
from typing import Any

from langgraph.types import Command

from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.graphs.answering.continuation import driving
from kernel.graphs.planning.answer import apply, waiting_gate
from kernel.graphs.planning.drive import (
    drive,
    redraft_if_refused,
    run_env,
    snapshot,
)
from kernel.graphs.planning.gate_steps import record_decision
from kernel.graphs.planning.request import (
    DecisionRefused,
    PendingGate,
    PlanningOutcome,
    PlanningRefused,
    PlanningRequest,
)
from kernel.graphs.planning.routing import planning_stages
from kernel.graphs.planning.save_steps import require_unchanged
from kernel.graphs.planning.workspace import authoring_branch
from kernel.graphs.record_fields import run_name
from kernel.graphs.resuming.fingerprint import record_route
from kernel.persistence.base import RunNotFound, RunRecord
from kernel.persistence.recorded_cancel import refused_when_cancelled

__all__ = [
    "DecisionRefused", "PendingGate", "PlanningOutcome", "PlanningRefused", "PlanningRequest",
    "continue_planning_run", "planning_stages", "read_planning_state", "resume_planning_run", "start_planning_run",
]

logger = logging.getLogger(__name__)

_RUN_KIND = "planning"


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
    env = run_env(install_root, run_id or f"pf-{date.today():%Y%m%d}-{secrets.token_hex(4)}")
    with driving(env, PlanningRefused):
        if snapshot(env)[0]:
            message = f"run {env.run_id} was already started; it has a checkpoint"
            raise PlanningRefused(message)
        runtime.open_run(env.store, env.run_id, run_kind=_RUN_KIND, name=run_name(request.text),
                         branch=branch)
        runtime.record_started_workspace(env.store, env.run_id, install_root, root)
        record_route(env.store, env.run_id, "plan-feature")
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
    env = run_env(install_root, run_id)
    try:
        record = env.store.get_run(run_id)
    except RunNotFound as exc:
        raise DecisionRefused(str(exc)) from exc
    with driving(env, DecisionRefused):
        record = env.store.get_run(run_id)
        values, waiting = snapshot(env)
        gate = waiting_gate(waiting)
        unfinished = record.status in (RunStatus.WAITING_HUMAN, RunStatus.RUNNING)
        if record.run_kind != _RUN_KIND or gate is None or not unfinished:
            message = f"run {run_id} does not wait at a planning gate ({record.status.value})"
            raise DecisionRefused(message)
        if decision.get("action") == "approve":
            require_unchanged(env, values, gate)
        answer = record_decision(env, gate, values["interaction_id"], decision)
        with refused_when_cancelled(DecisionRefused):
            runtime.set_run_status(env.store, run_id, RunStatus.RUNNING,
                                   f"{gate} answered {answer['action']} (sender not verified)")
        return drive(env, Command(resume=answer))


def continue_planning_run(run_id: str, *, install_root: Path) -> PlanningOutcome:
    """Continue a run that stopped by a failure or a crash, repeating only the unfinished step.

    A run at a gate whose answer is already recorded takes that answer. A run that stopped
    before its status was written is settled: at a gate it waits there again.

    After a draft failed its content check, the step repeated is its author: one new attempt per
    call, with the findings in its goal and a usage record of its own. The run has then already
    asked the author again as often as it does by itself (drive.GIVE_BACKS).

    Args:
        run_id: A run with a checkpoint, failed and restartable, or still "running" while no
            process drives it; or one that waits although its answer is recorded.
        install_root: The deployed .leafcutter install root.

    Returns:
        PlanningOutcome: Waiting at a gate, completed, cancelled or failed with the failure
            recorded.

    Raises:
        PlanningRefused: If there is no such run, another process drives it, it waits for an
            answer that is not recorded or it has ended. Nothing is changed.
    """
    env = run_env(install_root, run_id)
    try:
        env.store.get_run(run_id)
    except RunNotFound as exc:
        raise PlanningRefused(str(exc)) from exc
    with driving(env, PlanningRefused):
        record = env.store.get_run(run_id)
        values, waiting = snapshot(env)
        gate = waiting_gate(waiting)
        entry = env.store.get_submission(run_id, values["interaction_id"]) \
            if gate and values else None
        _require_continuable(record, values, waiting, answered=entry is not None)
        redraft_if_refused(env, record.failure)
        with refused_when_cancelled(PlanningRefused):
            runtime.set_run_status(env.store, run_id, RunStatus.RUNNING, "continued")
        if gate and entry is not None:
            return apply(env, gate, entry.submission.model_dump(mode="json"))
        return drive(env, None)


def _require_continuable(
    record: RunRecord, values: Mapping[str, Any], waiting: tuple[str, ...], *, answered: bool,
) -> None:
    """Refuse to continue a run that has nothing to go on with.

    Raises:
        PlanningRefused: Saying why.
    """
    unsettled = record.status is RunStatus.RUNNING or (
        record.status is RunStatus.FAILED and record.failure is not None
        and record.failure.restartable)
    if record.run_kind != _RUN_KIND or not values or not (waiting or unsettled):
        message = f"run {record.run_id} has no unfinished planning step ({record.status.value})"
        raise PlanningRefused(message)
    gate = waiting_gate(waiting)
    asked = record.status is RunStatus.WAITING_HUMAN
    if gate and asked and not answered:
        message = f"run {record.run_id} waits at {gate}; answer it instead"
        raise PlanningRefused(message)
    if record.cancel is not None or not (unsettled or (asked and answered)):
        message = f"run {record.run_id} cannot be continued ({record.status.value})"
        raise PlanningRefused(message)


def read_planning_state(run_id: str, *, install_root: Path) -> Mapping[str, Any]:
    """Return the checkpointed state of a planning run.

    It holds, among others, request, component, route, pt_outcome, paused_at_gate, ac_ids,
    branch and priority.

    Raises:
        RunNotFound: If there is no such planning run.
    """
    values, _ = snapshot(run_env(install_root, run_id))
    if not values:
        raise RunNotFound(run_id)
    return {"route": None, "pt_outcome": None, "ac_ids": [], "branch": None, **values}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Public entry of the planning route. (#DK-900d-1)
# - 2026-12-25 [python-coder]: A recorded gate answer is applied when the run is continued.
#   (#DK-900d-2)
# - 2026-12-25 [python-coder]: A run stopped before its status was written is settled by
#   continuing it, also at a gate and after the last step. (#DK-900d-2)
# - 2026-12-25 [python-coder]: Uses the shared run lock. (#DK-900f-1)
# - 2026-12-26 [python-coder]: A start records the route fingerprint. (#DK-900f-2)
# - 2026-12-27 [python-coder]: A run cancelled meanwhile is refused. (#DK-900f-2-iii)
# - 2026-12-27 [python-coder]: A start records its workspace. (#BO-4600f-3)
# - 2026-12-30 [python-coder]: Says when continuing asks the author again. (#DK-900d-2-iv)
# ====================================================================
