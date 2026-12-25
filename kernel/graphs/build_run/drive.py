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
from typing import Any, Literal

from kernel.contracts.base import new_id, sha256_hex
from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.graphs.build_run.gate_steps import gate_id, pending_stage
from kernel.graphs.build_run.graph import build_graph
from kernel.graphs.build_run.request import BuildOutcome, PendingGate, StageStop
from kernel.graphs.build_run.state import AC_ROOT, RED_CHOICES, RunEnv
from kernel.graphs.build_run.tree import Ledger, status
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.persistence.base import NodeFailure, StepRun

logger = logging.getLogger(__name__)

_MODEL_NODES = ("write_failing_tests", "implement", "review", "prepare_wrong_versions")
_REASON_CHARS = 1500
MERGE_WAIT = "watch_merge"


def fail(env: RunEnv, stop: StageStop) -> None:
    """Record the failed step and the run's failure."""
    if stop.node != "start":
        kind: Literal["model", "code"] = (
            "model" if stop.node in _MODEL_NODES and stop.model_called else "code")
        if stop.usage:  # a rejected call was paid for and counts in the total
            env.store.append_step_run(env.run_id, StepRun(
                id=new_id("inv"), node_id=stop.node, node_kind=kind, outcome="failed",
                model_called=True, context_tokens=0, state_keys_read=[], usage=stop.usage))
        else:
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
        held = [path for path in ledger.owned()
                if path.startswith(f"{AC_ROOT}/") and path in changed]
        if not held:
            return ""
        if keep and runtime.completed_step(env.store, env.run_id, "mark_done") is not None:
            return (f"The requirement is marked done in {', '.join(held)}, not committed, "
                    "until the run is continued.")
        if keep:
            return (f"The requirement stays claimed in {', '.join(held)} until the run is "
                    "continued.")
        if ledger.take_back("release_claim", held):
            return f"The claim was NOT released: {', '.join(held)} was changed by someone else."
    except (StageStop, OSError) as exc:
        logger.warning("run %s: the claim is not released: %s", env.run_id, exc)
        return f"The claim was NOT released: {exc}"
    return "The claim is released; the other built files stay uncommitted."


def _account_claim(env: RunEnv, values: dict[str, Any]) -> None:
    """After a drive that ended in a failure or a cancel, say or undo what it holds."""
    record = env.store.get_run(env.run_id)
    failure = record.failure
    if record.status is RunStatus.CANCELLED:
        _release(env, values, keep=False)
    if record.status is not RunStatus.FAILED or failure is None:
        return
    note = _release(env, values, keep=failure.restartable)
    if note:
        why = record.last_status_change.why if record.last_status_change else note
        runtime.set_run_status(
            env.store, env.run_id, RunStatus.FAILED, why,
            failure=failure.model_copy(update={"remedy": f"{failure.remedy} {note}"}))


def _settle(env: RunEnv, waiting: tuple[str, ...], values: dict[str, Any]) -> None:
    """Write the status of a drive that returned."""
    failure = None
    stage = pending_stage(values, waiting)
    if stage:
        status, why = RunStatus.WAITING_HUMAN, f"asked: {gate_id(stage)}"
        failure = env.store.get_run(env.run_id).failure
    elif waiting:
        status, why = RunStatus.WAITING_HOST, "waiting for the pull request to merge"
    elif values.get("merged"):
        status, why = RunStatus.COMPLETED, "the pull request is merged"
    else:
        status, why = RunStatus.CANCELLED, "cancelled at a gate"
    runtime.set_run_status(env.store, env.run_id, status, why, failure=failure)


async def _invoke(env: RunEnv, value: Any) -> None:
    """Run the graph from its checkpoint and record how it stopped."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_graph(env).compile(checkpointer=saver)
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
        except Exception as exc:
            logger.exception("run %s crashed", env.run_id)
            node = next(iter((await graph.aget_state(config)).next), "start")
            fail(env, StageStop(node, kind="crashed", code="step_crashed",
                                remedy=f"{type(exc).__name__}: {str(exc)[:_REASON_CHARS]}"))
            _account_claim(env, dict((await graph.aget_state(config)).values))
            raise
        else:
            found = await graph.aget_state(config)
            _settle(env, found.next, found.values)
            return
        _account_claim(env, dict((await graph.aget_state(config)).values))


async def _snapshot(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Read the checkpointed state and the nodes still to run."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_graph(env).compile(checkpointer=saver)
        found = await graph.aget_state(config)
        return dict(found.values), tuple(found.next)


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
        gate = PendingGate(gate_id(stage), stage, RED_CHOICES, values["interaction_id"])
    return BuildOutcome(env.run_id, status.value, gate,
                        runtime.run_usage(env.store, env.run_id))


def drive(env: RunEnv, value: Any) -> BuildOutcome:
    """Run the graph with a start state or a resume command and return how the run stands."""
    asyncio.run(_invoke(env, value))
    return outcome(env)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Drive, failure record and run status. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: Gates after the red one; usage of a rejected call; a done
#   requirement is not called claimed. (#DK-900b-1)
# ====================================================================
