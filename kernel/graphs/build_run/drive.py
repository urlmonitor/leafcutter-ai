"""
MODULE: kernel.graphs.build_run.drive
GOAL: Drive a build run until it waits, ends or fails, and write how it stands on the run.
BUSINESS CONTEXT: DK-900b-1. A run that stops says where and why in the real words; a run
    that waits really waits in its checkpoint.
ARCHITECTURE: A step that stops raises out of the graph, so the checkpoint stays before it
    and continue_build_run repeats only that node.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
import re
from typing import Any, Literal

from kernel.contracts.base import sha256_hex
from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control, runtime
from kernel.graphs.build_run.done_mark import rehearsal
from kernel.graphs.build_run.gate_steps import gate_id, pending_stage
from kernel.graphs.build_run.graph import build_graph
from kernel.graphs.build_run.request import BuildOutcome, PendingGate, StageStop
from kernel.graphs.build_run.state import (
    AC_ROOT,
    MERGE_CHOICES,
    MERGE_STAGE,
    RED_CHOICES,
    RunEnv,
)
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes, status
from kernel.observability import call_record
from kernel.persistence.base import EndReason, NodeFailure
from kernel.persistence.recorded_cancel import RunIsCancelled

logger = logging.getLogger(__name__)

_DONE = re.compile(rb"(?m)^work_status:[ \t]*[\"']?done\b")

_MODEL_NODES = ("write_failing_tests", "implement", "review", "prepare_wrong_versions")
_REASON_CHARS = 1500
MERGE_WAIT = "watch_merge"


def run_env(install_root: Path, run_id: str) -> RunEnv:
    """Bind one drive to the project's shared run location."""
    install = Path(install_root).resolve()
    store = run_control.open_store(install)
    return RunEnv(run_id, install, store, store.run_dir(run_id))


def fail(env: RunEnv, stop: StageStop) -> None:
    """Record the failed step and the run's failure."""
    if stop.node != "start" and not call_record.already_recorded(stop):
        kind: Literal["model", "code"] = (
            "model" if stop.node in _MODEL_NODES and stop.model_called else "code")
        runtime.record_step(env.store, env.run_id, stop.node, kind, outcome="failed",
                            model_called=stop.model_called, attempt=None)
    failure = NodeFailure(
        node=stop.node, kind=stop.kind, code=stop.code, attempt=1, handling="M3",
        restartable=stop.restartable, remedy=stop.remedy, step_answer=stop.step_answer,
        input_fingerprint=f"sha256:{sha256_hex(f'{env.run_id}:{stop.node}')}")
    runtime.set_run_status(env.store, env.run_id, RunStatus.FAILED,
                           f"step {stop.node} failed: {stop.code}", failure=failure)


def _release(env: RunEnv, values: dict[str, Any], keep: bool) -> str:
    """Release or name the claim of a run that will not finish now; return what to say.

    Args:
        env: The drive.
        values: The checkpointed state.
        keep: True for a run that can be continued; its claim stays.
    """
    if not (env.run_dir / "ledger.json").is_file() or "workspace" not in values:
        return ""
    workspace = Path(values["workspace"])
    ledger = Ledger(env.run_dir, workspace)
    try:
        changed = status(workspace)
        marked = rehearsal.planned_paths(env)  # flows and index.json follow a parent's status
        held = [path for path in ledger.owned()
                if (path.startswith(f"{AC_ROOT}/") or path in marked) and path in changed]
        if not held:
            return ""
        if keep and runtime.completed_step(env.store, env.run_id, "mark_done") is not None:
            return (f"The requirement is marked done in {', '.join(held)}, not committed, "
                    "until the run is continued.")
        if keep:
            return (f"The requirement stays claimed in {', '.join(held)} until the run is "
                    "continued.")
        left = ledger.take_back("release_claim", held)
        if left:
            return _partly_taken_back(workspace, values["record_path"], held, left)
    except (StageStop, OSError) as exc:
        logger.warning("run %s: the claim is not released: %s", env.run_id, exc)
        return f"The claim was NOT released: {exc}"
    return "The claim is released; the other built files stay uncommitted."


def _partly_taken_back(workspace: Path, record: str, held: list[str], left: list[str]) -> str:
    """Say what was taken back and what a person's change kept in the workspace."""
    released = record not in left
    said = ["The claim is released." if released else "The claim was NOT released."]
    taken = [path for path in held if path not in left]
    if taken:
        said.append(f"Taken back: {', '.join(taken)}.")
    said.append(f"Changed by someone else, so left as it is: {', '.join(left)}.")
    for path in left:
        if released and path.startswith(f"{AC_ROOT}/") and _DONE.search(
                read_bytes(workspace / path) or b""):
            said.append(f"{path} still reads done over an open child; set its work_status "
                        "back or keep it out of a commit.")
    return " ".join(said)


def _account_claim(env: RunEnv, values: dict[str, Any]) -> None:
    """After a drive that ended in a failure or a cancel, say or undo what it holds."""
    record = env.store.get_run(env.run_id)
    failure = record.failure
    if record.status is RunStatus.CANCELLED:
        _release(env, values, keep=False)
    if record.status is not RunStatus.FAILED or failure is None:
        return
    # What the done mark could not do is often why a commit check refused.
    note = " ".join(filter(None, (
        values.get("shortfalls"), _release(env, values, keep=failure.restartable))))
    if note:
        why = record.last_status_change.why if record.last_status_change else note
        runtime.set_run_status(
            env.store, env.run_id, RunStatus.FAILED, why,
            failure=failure.model_copy(update={"remedy": f"{failure.remedy} {note}"}))


def _left_behind(env: RunEnv) -> EndReason | None:
    """Say what the gate's cancel could not take back, or None when it took back everything."""
    done = runtime.completed_step(env.store, env.run_id, "cancel_run")
    output = (done.output if done else None) or {}
    left = output.get("left")
    if not left:
        return None
    record, gone = output.get("record"), output.get("gone") or []
    said = [f"{what}: {', '.join(paths)}." for what, paths in (
        ("Changed by someone else, so left in the workspace",
         [path for path in left if path not in gone]),
        ("Removed by someone else, so not restored", gone)) if paths]
    released = output.get("claim_released") and not output.get("claim_staged")
    if not output.get("claim_released"):
        said.append(f"The claim was NOT released: set work_status back to todo in {record}.")
    elif output.get("claim_staged"):
        said.append(f"The claim was NOT released in the git index: your staged copy of {record} "
                    "still holds it, so stage that file again or unstage it before committing.")
    elif record in gone:
        said.append(f"No claim is left; `git checkout HEAD -- {record}` brings the record back "
                    "unclaimed.")
    else:
        said.append("The claim is released.")
    return EndReason(code="cancel_left_files" if released else "claim_not_released",
                     text=" ".join(said))


def _settle(env: RunEnv, waiting: tuple[str, ...], values: dict[str, Any]) -> None:
    """Write the status of a drive that returned."""
    failure = held = None
    stage = pending_stage(values, waiting)
    if stage:
        status, why = RunStatus.WAITING_HUMAN, f"asked: {gate_id(stage)}"
        # The merge question is no failure.
        failure = None if stage == MERGE_STAGE else env.store.get_run(env.run_id).failure
    elif waiting:
        status, why = RunStatus.WAITING_HOST, "waiting for the pull request to merge"
    elif values.get("merge_outcome"):
        status, why = RunStatus.COMPLETED, values["merge_outcome"]
    elif values.get("merged"):
        status, why = RunStatus.COMPLETED, "the pull request is merged"
    else:
        status, why = RunStatus.CANCELLED, "cancelled at a gate"
        held = _left_behind(env)
        why = f"{why}. {held.text}" if held else why
    missing = values.get("shortfalls")
    if missing:
        why = f"{why}. {missing}"
        if status is RunStatus.COMPLETED:
            held = EndReason(code="done_mark_incomplete", text=why)
    runtime.set_run_status(env.store, env.run_id, status, why, failure=failure, end_reason=held)


def _waiting(found: Any) -> tuple[str, ...]:
    """The steps still to run. LangGraph leaves out one that waits on after an answer."""
    return tuple(task.name for task in found.tasks if task.interrupts) or tuple(found.next)


async def _invoke(env: RunEnv, value: Any) -> None:
    """Run the graph from its checkpoint and record how it stopped.

    A status report refused for a recorded cancel ends the drive: the run stays cancelled and
    its claim is handled as for any cancelled run.
    """
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_graph(env).compile(checkpointer=saver)
        try:
            await _run_to_stop(env, graph, config, value)
        except RunIsCancelled as exc:
            logger.warning("run %s: %s", env.run_id, exc)
            _account_claim(env, dict((await graph.aget_state(config)).values))


async def _run_to_stop(env: RunEnv, graph: Any, config: Any, value: Any) -> None:
    """Invoke the compiled graph and write how the run stopped."""
    try:
        await graph.ainvoke(value, config)
    except StageStop as stop:
        logger.warning("run %s stopped: %s", env.run_id, stop)
        node = next(iter((await graph.aget_state(config)).next), stop.node)
        stop.node = node  # a shared check names "workspace"; the person needs the step
        fail(env, stop)
    except ModelStepStopped as exc:  # the model step already wrote the failure
        logger.warning("run %s stopped: %s", env.run_id, exc)
        runtime.record_step(env.store, env.run_id, exc.failure.node, "model",
                            outcome="failed", attempt=None)
    except ModelStepRunCancelled as exc:
        logger.warning("run %s: %s", env.run_id, exc)
    except RunIsCancelled:
        raise  # a refused status report is no crash
    except Exception as exc:
        logger.exception("run %s crashed", env.run_id)
        node = next(iter((await graph.aget_state(config)).next), "start")
        crashed = StageStop(node, kind="crashed", code="step_crashed",
                            remedy=f"{type(exc).__name__}: {str(exc)[:_REASON_CHARS]}")
        crashed.__cause__ = exc
        fail(env, crashed)
        _account_claim(env, dict((await graph.aget_state(config)).values))
        raise
    else:
        found = await graph.aget_state(config)
        _settle(env, _waiting(found), found.values)
        return
    _account_claim(env, dict((await graph.aget_state(config)).values))


async def _snapshot(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Read the checkpointed state and the nodes still to run."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_graph(env).compile(checkpointer=saver)
        found = await graph.aget_state(config)
        return dict(found.values), _waiting(found)


def snapshot(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Return the run's state and next nodes; both empty for a run without a checkpoint."""
    if not (env.run_dir / "checkpoints.sqlite").is_file():
        return {}, ()
    return asyncio.run(_snapshot(env))


def outcome(env: RunEnv) -> BuildOutcome:
    """Return how the run stands now."""
    status = env.store.get_run(env.run_id).status
    gate = None
    if status is RunStatus.WAITING_HUMAN:
        values, waiting = snapshot(env)
        stage = str(pending_stage(values, waiting))
        choices = MERGE_CHOICES if stage == MERGE_STAGE else RED_CHOICES
        gate = PendingGate(gate_id(stage), stage, choices, values["interaction_id"])
    return BuildOutcome(env.run_id, status.value, gate,
                        runtime.run_usage(env.store, env.run_id))


def drive(env: RunEnv, value: Any) -> BuildOutcome:
    """Run the graph with a start state or a resume command and return how the run stands."""
    asyncio.run(_invoke(env, value))
    return outcome(env)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A failed call is recorded by the model step; fail() writes no
#   second record for it. (#DK-900c-1-i)
# - 2026-12-25 12:00 [python-coder]: Drive, failure record and run status. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: Gates after the red one; usage of a rejected call; a done
#   requirement is not called claimed. (#DK-900b-1)
# - 2026-12-25 [python-coder]: The run's binding moved here, shared with the answer entry. (#DK-900f-1)
# - 2026-12-27 [python-coder]: A drive whose report is refused for a cancel ends as cancelled and
#   releases its claim. (#DK-900f-2-iii)
# - 2026-12-28 [python-coder]: A run waits at and ends after the merge question. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: A final failure or cancel also takes back the derived files of
#   the done mark. (#ACD-600c-3)
# - 2026-12-28 [python-coder]: The message named unchanged files as changed, and what the done
#   mark could not do reached nobody. (#ACD-600c-3)
# - 2027-01-02 [python-coder]: A step that waits on after an answer that decided nothing was taken
#   for the end of the run. (#DK-1300a-1)
# ====================================================================
