"""
MODULE: kernel.graphs.planning.drive
GOAL: Drive a planning run until it waits, ends or fails, and write how it stands on the run.
BUSINESS CONTEXT: DK-900d-1. A run that stops must say where and why; a run that waits must
    really wait in its checkpoint. DK-900d-2-iv: a refused draft goes back to its author by
    itself, at most GIVE_BACKS times per stage, before the run stops for a person.
ARCHITECTURE: A step that stops raises out of the graph, so the checkpoint stays before it and
    continue_planning_run repeats only that node, or after a failed content check asks the
    stage's author once more (a second start of the run is refused). A draft is given back
    between two invocations of the graph, not by an edge of it: another shape of the graph
    would lock out every run that waits. The record says "waiting" only after the checkpoint
    holds the interrupt.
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
#: How often the run gives a stage's refused drafts back to their author by itself.
GIVE_BACKS = 2
#: The codes that are a verdict on the draft. Any other failed check could not give an answer:
#: a code that is new here costs no paid call until somebody names it.
_VERDICTS = ("rule_check_failed", "product_truth_invalid", "tree_limit_exceeded",
             "proposes_stored_id", "analyst_takes_one_parent")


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


def _refuses_the_draft(kind: str, node: str, code: str | None) -> bool:
    """True when a content check judged what an author drafted, which the author can repair."""
    return kind == "check_failed" and node.startswith("check_") and code in _VERDICTS


def _drafts(values: dict[str, Any]) -> tuple[str, int]:
    """The current stage and which attempt its drafts are."""
    stage = values["stages"][values["stage_index"]]
    again = values.get("redraft") or {}
    return stage, again["attempt"] if again.get("stage") == stage else 1


def _record_failed(env: RunEnv, stop: StageStop, values: dict[str, Any]) -> None:
    """Record the failed step; a refused draft with its findings and the author's attempt."""
    if call_record.already_recorded(stop):
        return
    found = None
    if _refuses_the_draft(stop.kind, stop.node, stop.code):
        found = {"code": stop.code, "findings": stop.remedy, "author_attempt": _drafts(values)[1]}
    runtime.record_step(env.store, env.run_id, stop.node, _kind_of(stop.node), outcome="failed",
                        model_called=stop.model_called, attempt=None, output=found)


def _fail(env: RunEnv, stop: StageStop, values: dict[str, Any]) -> None:
    """Record the failed step and the run's failure."""
    _record_failed(env, stop, values)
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


def _next_draft(values: dict[str, Any], findings: str) -> dict[str, Any]:
    """The state that has the current stage's author draft again; a person's text stays in it."""
    stage, attempt = _drafts(values)
    return {"redraft": {"stage": stage, "attempt": attempt + 1, "findings": findings}}


async def _give_back(env: RunEnv, graph: Any, config: Any, stop: StageStop) -> bool:
    """Move the checkpoint before the author whose drafts were refused, unless it was asked
    again often enough or the drafts are not at fault; say whether it was moved."""
    if not _refuses_the_draft(stop.kind, stop.node, stop.code):
        return False
    values = (await graph.aget_state(config)).values
    stage, _ = _drafts(values)
    counts = values.get("given_back") or {}
    given = counts.get(stage, 0)
    if given >= GIVE_BACKS:
        return False
    _record_failed(env, stop, values)
    # The count and the new attempt are one checkpoint, so a restart cannot see only one.
    await graph.aupdate_state(
        config, {**_next_draft(values, stop.remedy), "given_back": {**counts, stage: given + 1}},
        as_node="choose_stages")
    logger.warning("run %s: %s refused the drafts, given back to the author (%s of %s): %s",
                   env.run_id, stop.node, given + 1, GIVE_BACKS, stop.remedy)
    return True


async def _advance(env: RunEnv, graph: Any, config: Any, value: Any) -> None:
    """Invoke the graph until it waits, ends or stops for good."""
    while True:
        try:
            await graph.ainvoke(value, config)
        except StageStop as stop:
            if not await _give_back(env, graph, config, stop):
                raise
        else:
            return
        value = None  # go on from the checkpoint


async def _run_to_stop(env: RunEnv, graph: Any, config: Any, value: Any) -> None:
    """Drive the compiled graph and write how the run stopped."""
    try:
        await _advance(env, graph, config, value)
    except StageStop as stop:
        logger.warning("run %s stopped: %s", env.run_id, stop)
        _fail(env, stop, (await graph.aget_state(config)).values)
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
        found = await graph.aget_state(config)
        node = next(iter(found.next), "start_run")
        crashed = StageStop(node, kind="crashed", code="step_crashed",
                            remedy=f"{type(exc).__name__}: {str(exc)[:600]}")
        crashed.__cause__ = exc
        _fail(env, crashed, found.values)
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


async def _redraft(env: RunEnv, findings: str) -> None:
    """Move the checkpoint back before the author of the current stage."""
    async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
        graph = build_planning_graph(env).compile(checkpointer=saver)
        state = (await graph.aget_state(config)).values
        # The edge of choose_stages leads to the current stage's first node.
        await graph.aupdate_state(config, _next_draft(state, findings), as_node="choose_stages")


def redraft_if_refused(env: RunEnv, failure: NodeFailure | None) -> None:
    """After a failed content check, have the author asked again instead of repeating it."""
    if failure and _refuses_the_draft(failure.kind, failure.node, failure.code):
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
# - 2026-12-30 [python-coder]: A refused draft goes back to its author twice before the run
#   stops; every refusal is recorded with its findings. (#DK-900d-2-iv)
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
