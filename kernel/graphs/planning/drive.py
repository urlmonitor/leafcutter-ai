"""
MODULE: kernel.graphs.planning.drive
GOAL: Drive a planning run until it waits, ends or fails, and write how it stands on the run.
BUSINESS CONTEXT: DK-900d-1. A run that stops must say where and why; a run that waits must
    really wait in its checkpoint.
ARCHITECTURE: A step that stops raises out of the graph, so the checkpoint stays before it and
    continue_planning_run repeats only that node, or after a failed content check asks the
    stage's author once more (a second start of the run is refused). The
    record says "waiting" only after the checkpoint holds the interrupt.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from kernel.contracts.base import sha256_hex
from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control, runtime
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.graphs.planning import routing
from kernel.graphs.planning.gate_steps import offered_choices
from kernel.graphs.planning.graph import build_planning_graph
from kernel.graphs.planning.request import PendingGate, PlanningOutcome, StageStop
from kernel.graphs.planning.state import RunEnv
from kernel.observability import call_record
from kernel.persistence.base import EndReason, NodeFailure
from kernel.persistence.recorded_cancel import RunIsCancelled

logger = logging.getLogger(__name__)

_MODEL_NODES = ("triage", "classify")


def run_env(install_root: Path, run_id: str) -> RunEnv:
    """Bind one drive to the project's shared run location."""
    install = Path(install_root).resolve()
    store = run_control.open_store(install)
    return RunEnv(run_id, install, store, store.run_dir(run_id))


def _kind_of(node: str) -> str:
    """The node kind of a node of this graph."""
    if node in _MODEL_NODES or node.startswith("author_"):
        return "model"
    return "gate" if node.startswith(("gate_", "open_gate_")) else "code"


def _fail(env: RunEnv, stop: StageStop) -> None:
    """Record the failed step and the run's failure."""
    if not call_record.already_recorded(stop):
        runtime.record_step(env.store, env.run_id, stop.node, _kind_of(stop.node),
                            outcome="failed", model_called=stop.model_called, attempt=None)
    failure = NodeFailure(
        node=stop.node, kind=stop.kind, code=stop.code, attempt=1, handling="M3",
        restartable=True, remedy=stop.remedy, step_answer=stop.step_answer,
        input_fingerprint=f"sha256:{sha256_hex(f'{env.run_id}:{stop.node}')}")
    runtime.set_run_status(env.store, env.run_id, RunStatus.FAILED,
                           f"step {stop.node} failed", failure=failure)


def _settle(env: RunEnv, waiting: tuple[str, ...], values: dict[str, Any]) -> None:
    """Write the status of a drive that returned."""
    if waiting:
        status, why = RunStatus.WAITING_HUMAN, f"asked: {waiting[0]}"
    elif values.get("cancelled"):
        status, why = RunStatus.CANCELLED, "cancelled at a gate"
    else:
        status, why = RunStatus.COMPLETED, "run finished"
    held = None if waiting else _held_reason(values.get("held") or [])
    runtime.set_run_status(env.store, env.run_id, status, why, end_reason=held)


def _held_reason(held: list[dict[str, Any]]) -> EndReason | None:
    """Say which records the final approval left unapproved, or None when it approved all."""
    if not held:
        return None
    named = ", ".join(f"{item.get('id')} ({item.get('reason')})" for item in held)
    return EndReason(code="approval_held", text=f"Saved, but not approved, held: {named}")


async def _invoke(env: RunEnv, value: Any) -> None:
    """Run the graph from its checkpoint and record how it stopped.

    A status report refused for a recorded cancel ends the drive: the run stays cancelled.
    """
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_planning_graph(env).compile(checkpointer=saver)
        try:
            await _run_to_stop(env, graph, config, value)
        except RunIsCancelled as exc:
            logger.warning("run %s: %s", env.run_id, exc)


async def _run_to_stop(env: RunEnv, graph: Any, config: Any, value: Any) -> None:
    """Invoke the compiled graph and write how the run stopped."""
    try:
        await graph.ainvoke(value, config)
    except StageStop as stop:
        logger.warning("run %s stopped: %s", env.run_id, stop)
        _fail(env, stop)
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
        node = next(iter((await graph.aget_state(config)).next), "start_run")
        crashed = StageStop(node, kind="crashed", code="step_crashed",
                            remedy=f"{type(exc).__name__}: {str(exc)[:600]}")
        crashed.__cause__ = exc
        _fail(env, crashed)
        raise
    else:
        snapshot = await graph.aget_state(config)
        _settle(env, snapshot.next, snapshot.values)


async def _snapshot(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Read the checkpointed state and the nodes still to run."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_planning_graph(env).compile(checkpointer=saver)
        found = await graph.aget_state(config)
        return dict(found.values), tuple(found.next)


def snapshot(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Return the run's state and next nodes; both empty for a run without a checkpoint."""
    if not (env.run_dir / "checkpoints.sqlite").is_file():
        return {}, ()
    return asyncio.run(_snapshot(env))


#: Failures of a check itself, which say nothing about the draft.
_BROKEN_CHECKS = ("tree_limit_check_failed", "rule_check_unanswered")


async def _redraft(env: RunEnv, findings: str) -> None:
    """Move the checkpoint back before the author of the current stage."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_planning_graph(env).compile(checkpointer=saver)
        state = (await graph.aget_state(config)).values
        stage = state["stages"][state["stage_index"]]
        before = state.get("redraft") or {}
        attempt = before["attempt"] + 1 if before.get("stage") == stage else 2
        await graph.aupdate_state(
            config, {"redraft": {"stage": stage, "attempt": attempt, "findings": findings}},
            as_node="choose_stages")  # its edge leads to the current stage's first node


def redraft_if_refused(env: RunEnv, failure: NodeFailure | None) -> None:
    """After a failed content check, have the author asked again instead of repeating it."""
    if failure is None or failure.kind != "check_failed" \
            or not failure.node.startswith("check_") or failure.code in _BROKEN_CHECKS:
        return
    asyncio.run(_redraft(env, failure.remedy))


def drive(env: RunEnv, value: Any) -> PlanningOutcome:
    """Run the graph with a start state or a resume command and return how the run stands."""
    asyncio.run(_invoke(env, value))
    values, waiting = snapshot(env)
    status = env.store.get_run(env.run_id).status
    gate = None
    if status is RunStatus.WAITING_HUMAN:
        stage = waiting[0].removeprefix("gate_")
        covered = stage == routing.COVERED
        gate = PendingGate(
            gate_id=waiting[0], stage=stage, choices=offered_choices(env, values["interaction_id"]),
            paths=() if covered else tuple(sorted(values["files"])),
            draft_dir="" if covered else values["draft_dir"],
            interaction_id=values["interaction_id"])
    return PlanningOutcome(env.run_id, status.value, gate,
                           runtime.run_usage(env.store, env.run_id),
                           tuple(values.get("held") or ()))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: The pending gate names the stored question's choices.
#   (#DK-900d-3)
# - 2026-12-26 [python-coder]: A failed call is recorded by the model step; _fail writes no
#   second record for it. (#DK-900c-1-i)
# - 2026-12-25 [python-coder]: Drive, failure record and run status. (#DK-900d-1)
# - 2026-12-25 [python-coder]: The run's binding and lock moved here, shared with the answer
#   entry. (#DK-900d-2)
# - 2026-12-25 [python-coder]: The run lock moved to the answering package. (#DK-900f-1)
# - 2026-12-27 [python-coder]: A drive whose report is refused for a cancel ends as cancelled.
#   (#DK-900f-2-iii)
# ====================================================================
