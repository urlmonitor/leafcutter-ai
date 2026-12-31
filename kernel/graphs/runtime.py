"""
MODULE: kernel.graphs.runtime
GOAL: The one route-graph runtime: open a run with its checkpoint, record its workspaces and
    step runs, run its model and code steps and total its usage.
BUSINESS CONTEXT: BO-4600f-3. A workspace the maker has cleared can only be named later if the
    run recorded it when it was started in it.
ARCHITECTURE: Writes run.json through RunStorePort. Branch and folder are taken from the maker's
    answer and are never rebuilt from the slug. run_model_step is implemented in
    kernel.graphs.model_step and re-exported here; importing this module loads no LangGraph
    (open_run_checkpoint imports the checkpointer when it is called).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import subprocess
import sys
from typing import Any

from kernel.contracts.base import new_id, utc_now
from kernel.contracts.capability import Usage
from kernel.contracts.enums import RunStatus
from kernel.graphs.model_step import ModelStep, StepSettings, repeated_step, run_model_step
from kernel.graphs import run_workspaces
from kernel.graphs.record_fields import started_change
from kernel.graphs.resuming import workspace as run_folder
from kernel.graphs.run_list import tracking
from kernel.observability import call_record
from kernel.observability import run_usage as usage_records
from kernel.persistence.base import (
    EndReason,
    NodeFailure,
    RecordedWorkspace,
    RunAlreadyExists,
    RunRecord,
    RunRecordContended,
    RunStorePort,
    StatusChange,
    StepRun,
)

__all__ = [
    "CodeStepAnswer", "MakerAnswerNotOk", "RunRecordContended", "completed_step", "open_run",
    "open_run_checkpoint", "record_started_workspace", "record_step", "record_workspace",
    "run_code_step", "run_model_step", "run_model_step_once", "run_usage", "set_run_status",
]

logger = logging.getLogger(__name__)

_ATTEMPTS = 5
_CODE_STEP_SECONDS = 1800
_USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens",
                 "calls")


class MakerAnswerNotOk(ValueError):
    """The maker's answer is not ok, so it names no workspace."""

    def __init__(self, status: Any) -> None:
        super().__init__(f"the maker answer is not ok: {status!r}")


def record_workspace(
    run_store: RunStorePort, run_id: str, maker_answer: dict[str, Any]
) -> None:
    """Append the workspace of an ok maker answer to the run record (once per kind and slug).

    Args:
        run_store: The run store holding the run.
        run_id: The run that got the workspace.
        maker_answer: The maker's answer object of `ensure` or `locate`.

    Raises:
        ValueError: If the answer is not ok; it then names no workspace.
        RuntimeError: If the record kept changing while it was being written.
    """
    if maker_answer.get("status") != "ok":
        raise MakerAnswerNotOk(maker_answer.get("status"))
    workspace = RecordedWorkspace(
        kind=maker_answer["kind"], slug=maker_answer["slug"], branch=maker_answer["branch"],
        path=maker_answer["workspace_path"])
    for _ in range(_ATTEMPTS):
        record = run_store.get_run(run_id)
        recorded = list(record.workspaces or [])
        if any((w.kind, w.slug) == (workspace.kind, workspace.slug) for w in recorded):
            return
        updated = record.model_copy(
            update={"workspaces": [*recorded, workspace], "updated_at": utc_now()})
        if run_store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


def _change_run(
    run_store: RunStorePort, run_id: str, change: Callable[[RunRecord], Mapping[str, Any]],
) -> None:
    """Write what `change` makes of the run record, asking it again after each lost write."""
    for _ in range(_ATTEMPTS):
        record = run_store.get_run(run_id)
        updated = record.model_copy(update={**change(record), "updated_at": utc_now()})
        if run_store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


def record_started_workspace(
    run_store: RunStorePort, run_id: str, install_root: Path, folder: Path,
) -> None:
    """Record the workspace a run was started in; a start never fails over it.

    A subfolder stands for the workspace it lies in. A run without a branch of its own first gets the one the folder is on. The maker's answer
    names the branch the workspace was made for, which can be an older one.

    Args:
        run_store: The run store holding the run.
        run_id: The run that was just opened.
        install_root: The deployed .leafcutter install root.
        folder: The folder the run was started in.
    """
    branch = None
    try:
        folder = run_folder.top_of(folder)
        branch = run_folder.branch_of(folder) or None
    except run_folder.WorkspaceUnavailable as exc:
        logger.warning("run %s: git cannot say where it works: %s", run_id, exc)
    answer = run_workspaces.locate(install_root, folder)
    if answer is None:
        return
    try:
        _change_run(run_store, run_id, lambda record: {"branch": record.branch or branch})
        record_workspace(run_store, run_id, answer)
    except (OSError, ValueError, LookupError, RunRecordContended) as exc:
        logger.warning("run %s: workspace %s is not recorded: %s: %s",
                       run_id, folder, type(exc).__name__, exc)


def open_run(
    run_store: RunStorePort, run_id: str, *, run_kind: str, name: str | None,
    branch: str | None = None, ac_ids: list[str] | None = None,
) -> RunRecord:
    """Create the run record, or adopt the one that already exists.

    An existing record keeps every field it carries; only a missing run kind, name or last
    status change is filled in.

    Args:
        run_store: The run store.
        run_id: The run's id.
        run_kind: The route's run kind.
        name: What the run is called in the run list.
        branch: The branch the run works on, where the route knows it at the start.
        ac_ids: The criteria the run is started for; None while they are not known.

    Returns:
        RunRecord: The stored record.
    """
    now = utc_now()
    try:
        run_store.create_run(RunRecord(
            run_id=run_id, root_task_id=new_id("task"), run_kind=run_kind, name=name,
            created_at=now, updated_at=now, last_status_change=started_change(now), branch=branch,
            ac_ids=ac_ids))
    except RunAlreadyExists:
        logger.info("adopting the record of run %s", run_id)
        _change_run(run_store, run_id, lambda record: {
            "run_kind": record.run_kind or run_kind, "name": record.name or name,
            "branch": record.branch or branch,
            "last_status_change": record.last_status_change or started_change(now)})
        if ac_ids:
            tracking.seed_criteria(run_store, run_id, ac_ids)
    return run_store.get_run(run_id)


def set_run_status(
    run_store: RunStorePort, run_id: str, status: RunStatus, why: str,
    *, failure: NodeFailure | None = None, end_reason: EndReason | None = None,
) -> None:
    """Write a status the runner gave the run, with the last status change in the same update."""
    changes: dict[str, Any] = {
        "status": status, "failure": failure,
        "last_status_change": StatusChange(by="runner", channel=None, at=utc_now(), why=why)}
    if end_reason is not None:
        changes["end_reason"] = end_reason
    _change_run(run_store, run_id, lambda _record: changes)


def completed_step(
    run_store: RunStorePort, run_id: str, node_id: str, attempt: int = 1,
) -> StepRun | None:
    """Return the completed step run of one wanted attempt of a node, if the run has one."""
    return _recorded(run_store, run_id, node_id, attempt, "completed")


def _recorded(
    run_store: RunStorePort, run_id: str, node_id: str, attempt: int, outcome: str,
) -> StepRun | None:
    """Return the step run a route already recorded for this node, attempt and outcome."""
    return next((step for step in run_store.read_step_runs(run_id)
                 if step.node_id == node_id and step.requested_attempt == attempt
                 and step.outcome == outcome), None)


def record_step(
    run_store: RunStorePort, run_id: str, node_id: str, node_kind: str,
    *, outcome: str = "completed", model_called: bool = False, attempt: int | None = 1,
    output: Any = None,
) -> StepRun:
    """Record a step that sent no context.

    A node that runs again after a crash leaves one record per wanted attempt; a node the
    route repeats on purpose passes the next attempt.

    Args:
        run_store: The run store.
        run_id: The run.
        node_id: The node.
        node_kind: "code" or "gate"; "model" for a model step that failed.
        outcome: How the step ended.
        model_called: Whether a model was called.
        attempt: Which wanted run of the node this is; None records every call.
        output: A code step's parsed script answer.

    Returns:
        StepRun: The stored record, the existing one for a repeated attempt.
    """
    if attempt is not None:
        done = _recorded(run_store, run_id, node_id, attempt, outcome)
        if done is not None:
            return done
    return run_store.append_step_run(run_id, StepRun.model_validate({
        "id": new_id("inv"), "node_id": node_id, "node_kind": node_kind,
        "model_called": model_called, "context_tokens": 0, "state_keys_read": [],
        "outcome": outcome, "requested_attempt": attempt, "output": output}))


def run_model_step_once(
    step: ModelStep, state: Mapping[str, Any], *, settings: StepSettings,
    run_store: RunStorePort, run_id: str, workspace: Path, install_root: Path,
    output_dir: Path, attempt: int = 1,
) -> StepRun:
    """Run one model step and record it; an attempt already completed is not repeated.

    An answer refused as damaged, incomplete or for what its files hold (repeated_step decides) is
    asked for once more: same step, settings and wanted attempt, a new call record and the one
    further key refused_answer. A second refusal, any other refusal, a cancelled run or a context
    over the allowance ends it.

    Returns:
        StepRun: Its `output` holds the specialist's payload and the folder of its proposals.

    Raises:
        Everything run_model_step raises, and what the run store raises. Every call that was
        launched leaves exactly one record, whatever fails afterwards.
    """
    done = completed_step(run_store, run_id, step.step_id, attempt)
    if done is not None:
        return done
    asked, asked_state = step, state
    while True:
        call = call_record.CallRecord(run_store, run_id, step.step_id)
        try:
            ran = run_model_step(
                asked, asked_state, settings=settings, run_store=run_store, run_id=run_id,
                workspace=workspace, install_root=install_root, output_dir=output_dir,
                call=call)
            total = ran.context_tokens
            return call.settle(StepRun(
                id=ran.invocation.id, node_id=step.step_id, node_kind="model", model_called=True,
                context_tokens=ran.precall_tokens if total is None else total,
                state_keys_read=list(ran.state_keys_read), outcome="completed",
                usage=ran.result.usage,
                served=usage_records.served_by(
                    run_id, ran.invocation.id, agent=ran.role, provider=ran.provider,
                    usage=ran.result.usage, reason=ran.unknown_reason,
                    requested=settings.requested) if ran.result.usage else None,
                output={"payload": ran.result.output_payload, "output_dir": str(output_dir),
                        **ran.further_output},
                requested_attempt=attempt))
        except Exception as exc:
            logger.warning("run %s: model step %s failed: %s", run_id, step.step_id, exc)
            call_record.record_failed_call(call, exc)
            again = repeated_step(step, state, exc) if asked is step else None
            if again is None:
                raise
            logger.warning("run %s: step %s is asked once more", run_id, step.step_id)
            asked, asked_state = again


def _total(usages: list[Usage], name: str) -> int:
    """Sum the reported values of one usage field."""
    return sum(getattr(usage, name) or 0 for usage in usages)


def run_usage(run_store: RunStorePort, run_id: str) -> dict[str, int]:
    """Return the run's model usage: the sum of its step runs' usage records, field by field.

    A sum holds only what was reported. When a step's usage is unknown, the answer also carries
    "unknown_usage_steps", their number, so the sums are not read as complete.
    """
    steps = run_store.read_step_runs(run_id)
    usages = [usage for step in steps for usage in step.usage]
    totals = {name: _total(usages, name) for name in _USAGE_FIELDS}
    unknown = usage_records.unknown_steps(steps)
    if unknown:
        totals["unknown_usage_steps"] = len(unknown)
    return totals


@dataclass(frozen=True)
class CodeStepAnswer:
    """What a code step's script gave back; `answer` is None when stdout is not one JSON value."""

    exit_code: int
    answer: Any
    stdout: str
    stderr: str


def run_code_step(
    script: Path, arguments: list[str], *, cwd: Path, env: Mapping[str, str] | None = None,
    timeout: float = _CODE_STEP_SECONDS,
) -> CodeStepAnswer:
    """Run a shared step script as a process (argument list, no shell) and parse its answer.

    Args:
        script: The script to run with this interpreter.
        arguments: Its arguments.
        cwd: The working directory.
        env: The whole environment, or None to hand down this process's own.
        timeout: Seconds before the step is ended.

    Returns:
        CodeStepAnswer: Exit code, parsed stdout and the raw text of both streams.

    Raises:
        OSError: If the process cannot be started.
        subprocess.TimeoutExpired: If it does not end in time.
    """
    command = [sys.executable, "-B", "-X", "utf8", str(script), *arguments]
    try:
        done = subprocess.run(
            command, cwd=cwd, env=None if env is None else dict(env), capture_output=True,
            encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=timeout,
            check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("code step %s did not run: %s", script.name, exc)
        raise
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        answer = None
        logger.debug("code step %s gave no JSON answer", script.name)
    return CodeStepAnswer(done.returncode, answer, done.stdout, done.stderr)


@asynccontextmanager
async def open_run_checkpoint(run_dir: Path, run_id: str) -> AsyncIterator[tuple[Any, Any]]:
    """Open the run's checkpoint database in its own folder.

    Args:
        run_dir: <operational_log_root>/runs/<run-id>/.
        run_id: The run; it is the thread id.

    Yields:
        tuple: The saver and the graph config of this run.
    """
    from kernel.persistence.checkpointer import open_checkpointer  # noqa: PLC0415  (lazy)

    async with open_checkpointer(run_dir) as saver:
        yield saver, {"configurable": {"thread_id": run_id}, "recursion_limit": 200}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: A finished step keeps its call's unused answers. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: A model step refused as damaged JSON is run once more here, after
#   the failed call has its own record. (#DK-900b-2-v)
# - 2026-12-28 [python-coder]: The step records the model it asked for. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: A launched model call keeps one record, also when the step or
#   the store fails afterwards. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: A model step records who served it; the run total says how many
#   steps have unknown usage. (#DK-900c-1) (#DK-900c-1-i)
# - 2026-12-25 [python-coder]: Adopting a run computes what it fills in from the record of each
#   attempt, so a cancel written meanwhile is not replaced. (#DK-900f-2-ii)
# - 2026-12-25 [python-coder]: Open a run with its checkpoint, record step runs once, run a
#   model step once, run a code step and total the usage. (#DK-900d-1)
# - 2026-12-24 23:00 [python-coder]: Re-exports run_model_step. (#DK-900b-2)
# - 2026-12-24 [python-coder]: Workspaces are recorded from the maker's answer. (#BO-4600f-3)
# - 2026-12-25 [python-coder]: Criteria ids and step statuses are recorded. (#BO-4600f-2)
# - 2026-12-27 [python-coder]: A run records the workspace it is started in. (#BO-4600f-3)
# ====================================================================
