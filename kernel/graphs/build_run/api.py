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

from collections.abc import Mapping
import logging
from pathlib import Path
import secrets
from typing import Any

from langgraph.types import Command

from kernel.contracts.base import utc_now
from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.graphs.answering.continuation import driving
from kernel.graphs.build_run import preflight
from kernel.graphs.build_run.answer import apply, ask_again, is_asking
from kernel.graphs.build_run.delivery_steps import pushed_pull_request
from kernel.graphs.build_run.drive import (
    MERGE_WAIT,
    drive,
    fail,
    outcome,
    run_env,
    snapshot,
)
from kernel.graphs.build_run.gate_steps import gate_id, pending_stage, record_decision
from kernel.graphs.build_run.merge_question.merge import person_answer
from kernel.graphs.build_run.merge_question.question import with_question
from kernel.graphs.build_run.request import (
    BuildOutcome,
    BuildRefused,
    BuildRequest,
    DecisionRefused,
    StageStop,
)
from kernel.graphs.build_run.state import MERGE_STAGE, RunEnv
from kernel.graphs.resuming.fingerprint import record_route
from kernel.graphs.workspace_steps.tree import Ledger
from kernel.persistence.base import (
    RunNotFound,
    RunRecord,
    RunRecordContended,
    StatusChange,
)
from kernel.persistence.recorded_cancel import RunIsCancelled, refused_when_cancelled

logger = logging.getLogger(__name__)

_RUN_KIND = "build"
_ATTEMPTS = 5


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
        BuildRefused: If the run already has a checkpoint, is driven or is cancelled. Nothing
            is changed.
    """
    root = Path(workspace).resolve()
    env = run_env(install_root, run_id or f"gr-build-{secrets.randbelow(10**8):08d}")
    settings = Path(settings_file).resolve() if settings_file else None
    with driving(env, BuildRefused):
        if snapshot(env)[0]:
            message = f"run {env.run_id} was already started; it has a checkpoint"
            raise BuildRefused(message)
        runtime.open_run(env.store, env.run_id, run_kind=_RUN_KIND, name=request.ac_id,
                         ac_ids=[request.ac_id])
        runtime.record_started_workspace(env.store, env.run_id, install_root, root)
        record_route(env.store, env.run_id, "build-feature")
        with refused_when_cancelled(BuildRefused):
            runtime.set_run_status(env.store, env.run_id, RunStatus.RUNNING, "started")
        try:
            facts = preflight.check(env, request.ac_id, root, settings)
            Ledger(env.run_dir, root).begin(facts.branch)
        except StageStop as stop:
            logger.warning("run %s refused: %s", env.run_id, stop)
            stop.node, stop.restartable = "start", False
            return _not_started(env, stop)
        except (OSError, ValueError, RuntimeError) as exc:
            logger.warning("run %s cannot start: %s", env.run_id, exc)
            return _not_started(env, StageStop(
                "start", kind="crashed", code="start_failed", restartable=False,
                remedy=f"{type(exc).__name__}: {exc}"))
        return drive(env, {
            "ac_id": request.ac_id, "workspace": str(root), "branch": facts.branch,
            "settings_file": str(settings) if settings else None,
            "record_path": facts.record_path, "requirement": facts.requirement,
            "declared": facts.declared, "sources": facts.sources, "merged": False})


def _not_started(env: RunEnv, stop: StageStop) -> BuildOutcome:
    """Record why a start did not happen; a run cancelled meanwhile stays cancelled."""
    try:
        fail(env, stop)
    except RunIsCancelled:  # the traceback also shows why the start failed
        logger.exception("run %s: its start failed after it was cancelled", env.run_id)
    return outcome(env)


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


def _checks_event(
    env: RunEnv, values: Mapping[str, Any], decision: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a well-formed notification about this run's pull request, or refuse.

    The number is required once the event ends the watch (merged or closed); given earlier it
    must be the right one too.
    """
    counts = (decision.get("checks_done"), decision.get("checks_total"))
    if decision.get("event") != "checks" or not isinstance(decision.get("merged"), bool) \
            or not all(isinstance(value, int) for value in counts):
        message = "the run waits for {event: 'checks', checks_done, checks_total, merged}"
        raise DecisionRefused(message)
    number = pushed_pull_request(env, values).get("pr_number")
    ends = decision["merged"] or decision.get("closed") is True
    if (ends or "pr_number" in decision) and decision.get("pr_number") != number:
        message = (f"this run watches pull request {number}; the notification names "
                   f"{decision.get('pr_number')}")
        raise DecisionRefused(message)
    return {name: decision[name]
            for name in ("event", "checks_done", "checks_total", "merged", "closed", "pr_number")
            if name in decision}


def _take_up(env: RunEnv, was: RunStatus, why: str) -> None:
    """Write "running" only if the run, in the same step, still has the status it was read with
    (DK-900e-1-iii). The store itself refuses a write over a recorded cancel.
    """
    for _ in range(_ATTEMPTS):
        record = env.store.get_run(env.run_id)
        if record.status is not was:
            message = (f"run {env.run_id} no longer waits for this decision "
                       f"({record.status.value}); nothing was changed")
            raise DecisionRefused(message)
        now = utc_now()
        updated = record.model_copy(update={
            "status": RunStatus.RUNNING, "failure": None, "updated_at": now,
            "last_status_change": StatusChange(by="runner", channel=None, at=now, why=why)})
        with refused_when_cancelled(DecisionRefused):
            if env.store.compare_and_update(updated, record.state_revision):
                return
    raise RunRecordContended(env.run_id)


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
        DecisionRefused: If the run does not wait for this, or the checks have finished and
            the merge question cannot be asked yet. Nothing is changed.
    """
    env = run_env(install_root, run_id)
    _record(env, DecisionRefused)
    with driving(env, DecisionRefused):
        record = _record(env, DecisionRefused)
        values, waiting = snapshot(env)
        stage = pending_stage(values, waiting)
        if stage == MERGE_STAGE:  # a library call proves nothing about who decided
            message = f"run {run_id} asks a person whether to merge; nothing was recorded"
            raise DecisionRefused(message)
        if record.status is RunStatus.WAITING_HUMAN and stage:
            answer = record_decision(env, gate_id(stage), values["interaction_id"], decision)
            why = f"the {stage} was answered {answer['action']} (sender not verified)"
        elif record.status in (RunStatus.WAITING_HOST, RunStatus.RUNNING) \
                and waiting == (MERGE_WAIT,):
            answer, why = _checks_event(env, values, decision), "the checks reported"
            answer = with_question(env, pushed_pull_request(env, values).get("pr_url"), answer)
        else:
            message = f"run {run_id} waits for no decision ({record.status.value})"
            raise DecisionRefused(message)
        _take_up(env, record.status, why)
        return drive(env, Command(resume=answer))


def continue_build_run(run_id: str, *, install_root: Path) -> BuildOutcome:
    """Continue a run that stopped by a failure or a killed process at its unfinished step.

    A gate whose answer is already recorded takes that answer. A question the process died
    while asking is asked to its end. A run whose graph ended before its status was written
    is settled.

    Args:
        run_id: A run with a checkpoint that is failed and restartable, or still "running"
            while no process drives it; or one that waits although its answer is recorded or
            its question was not asked to its end.
        install_root: The deployed .leafcutter install root.

    Returns:
        BuildOutcome: Waiting, completed, cancelled or failed with the failure recorded.

    Raises:
        BuildRefused: If there is no such run, another process drives it, it waits for an
            answer that is not recorded, it was cancelled or it has ended. Nothing is changed.
    """
    env = run_env(install_root, run_id)
    _record(env, BuildRefused)
    with driving(env, BuildRefused):
        record = _record(env, BuildRefused)
        values, waiting = snapshot(env)
        response = _recorded_answer(env, values, waiting)
        asking = is_asking(waiting)
        _require_continuable(record, values, asking or response is not None)
        with refused_when_cancelled(BuildRefused):
            runtime.set_run_status(env.store, run_id, RunStatus.RUNNING, "continued")
            if asking:
                values, waiting = ask_again(env)
                if env.store.is_cancelled(run_id):  # cancelled while it waited again
                    raise RunIsCancelled(run_id)
                response = _recorded_answer(env, values, waiting)
                if response is None:
                    return outcome(env)
            return drive(env, None) if response is None else apply(env, response)


def _recorded_answer(
    env: RunEnv, values: Mapping[str, Any], waiting: tuple[str, ...],
) -> Mapping[str, Any] | None:
    """The response the ledger holds for the gate the run waits at, or None."""
    stage = pending_stage(values, waiting)
    if not stage:
        return None
    if stage == MERGE_STAGE:
        return person_answer(env, values["interaction_id"])
    entry = env.store.get_submission(env.run_id, values["interaction_id"])
    return None if entry is None else entry.submission.model_dump(mode="json")["response"]


def _require_continuable(record: RunRecord, values: Mapping[str, Any], owed: bool) -> None:
    """Refuse to continue a run that has nothing to go on with.

    Args:
        record: The run.
        values: Its checkpointed state.
        owed: Whether a run that says it waits has something left to do.

    Raises:
        BuildRefused: Saying the run's status.
    """
    unsettled = record.status is RunStatus.RUNNING or (
        record.status is RunStatus.FAILED and record.failure is not None
        and record.failure.restartable)
    waits = record.status is RunStatus.WAITING_HUMAN and owed
    if record.cancel is not None or not values or not (unsettled or waits):
        message = f"run {record.run_id} cannot be continued ({record.status.value})"
        raise BuildRefused(message)


def read_build_state(run_id: str, *, install_root: Path) -> Mapping[str, Any]:
    """Return the checkpointed state of a build run and its counts of model and code steps.

    Raises:
        RunNotFound: If there is no such build run.
    """
    env = run_env(install_root, run_id)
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
# - 2026-12-25 [python-coder]: Continuing applies a recorded answer, finishes a half-asked
#   question and settles an ended graph; a cancelled run is refused. (#DK-900f-5)
# - 2026-12-26 [python-coder]: The number of the run's pull request comes from the state.
#   (#DK-900b-1-i)
# - 2026-12-27 [python-coder]: A run cancelled meanwhile is refused. (#DK-900f-2-iii)
# - 2026-12-27 [python-coder]: A start records its workspace. (#BO-4600f-3)
# - 2026-12-27 [python-coder]: A wake-up wrote "running" over a run whose status had changed
#   since it was read. (#DK-900e-1-iii)
# - 2026-12-28 [python-coder]: The merge question takes a person's answer only. (#BO-4600i-1-vii)
# ====================================================================
