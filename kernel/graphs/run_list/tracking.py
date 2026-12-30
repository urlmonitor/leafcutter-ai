"""
MODULE: kernel.graphs.run_list.tracking
GOAL: Write a run's subject, step list, criteria ids and workspace to its record while it runs.
BUSINESS CONTEXT: BO-4600f-1 / BO-4600f-2. Both are saved before the next step starts, so the
    list and the priority show the run as it is, not as it was started.
ARCHITECTURE: The route graphs wrap every node in `tracked`. These writes are separate from
    status writes and may be lost; how a step stands against the run's status is settled when
    it is read (view.py). A run whose step list was not recorded at its first node is not
    tracked, because a list begun in the middle would count finished steps as not started.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from kernel.contracts.base import utc_now
from kernel.graphs.record_fields import run_name
from kernel.graphs.run_list import steps as paths
from kernel.persistence.base import RunRecord, RunRecordContended, RunStorePort
from kernel.persistence.run_store import RunStoreCorrupt
from kernel.standalone_agent.families import profiles

logger = logging.getLogger(__name__)

_ATTEMPTS = 5


def _apply(
    store: RunStorePort, run_id: str, changes: Callable[[RunRecord], dict[str, Any]]
) -> None:
    """Apply what `changes` makes of the current record, unless nothing differs.

    Raises:
        OSError, RunStoreCorrupt: If the record cannot be read or written.
        RunRecordContended: If it changed at every attempt.
    """
    for _ in range(_ATTEMPTS):
        record = store.get_run(run_id)
        found = {name: value for name, value in changes(record).items()
                 if getattr(record, name) != value}
        if not found:
            return
        updated = record.model_copy(update={**found, "updated_at": utc_now()})
        if store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


def _write(
    store: RunStorePort, run_id: str, changes: Callable[[RunRecord], dict[str, Any]]
) -> None:
    """Record progress, which never fails a run: what cannot be written is logged and left out."""
    try:
        _apply(store, run_id, changes)
    except (OSError, RunRecordContended, RunStoreCorrupt) as exc:  # TimeoutError is an OSError
        logger.warning("run %s: its progress is not recorded: %s", run_id, exc)


def seed_criteria(store: RunStorePort, run_id: str, ac_ids: list[str]) -> None:
    """Record the criteria a run starts with, unless it already records some."""
    _write(store, run_id, lambda record: {"ac_ids": ac_ids} if record.ac_ids is None else {})


def _subject(state: Mapping[str, Any]) -> str | None:
    """Return what the run is about: the requirement's title and id, or the request."""
    if "ac_id" in state:
        title = state.get("requirement", {}).get("title")
        return f"{title} ({state['ac_id']})" if title else state["ac_id"]
    return run_name(state.get("request", ""))


def _before(function: str, name: str, state: Mapping[str, Any],
            record: RunRecord) -> dict[str, Any]:
    """Return what to record before a node runs."""
    changes: dict[str, Any] = {}
    if "workspace" in state:
        changes["work_folder"] = state["workspace"]
        changes["branch"] = record.branch or state.get("branch")
    steps = record.steps
    if steps is None:
        steps = paths.default_path(
            function, page=profiles.is_page(state.get("requirement") or {}))
        if steps is None:
            return changes
        changes["subject"] = record.subject or _subject(state)
        if record.ac_ids is None:  # none yet; None stays for a run that could not record
            changes["ac_ids"] = []
    changes["steps"] = paths.started(steps, name)
    if "ac_ids" in state:  # again at every node, so that a lost write is made good
        changes["ac_ids"] = list(state["ac_ids"])
    if "ac_id" in state:  # the build's resolved set is its one requirement
        changes["ac_ids"] = [state["ac_id"]]
    return changes


def _after(function: str, name: str, update: Mapping[str, Any],
           record: RunRecord) -> dict[str, Any]:
    """Return what to record after a node returned `update`."""
    changes: dict[str, Any] = {}
    if "ac_ids" in update:
        changes["ac_ids"] = list(update["ac_ids"])
    steps = record.steps
    if steps is None:
        return changes
    if update.get("cancelled") or update.get("decision") == "cancel":
        pass  # the gate was not passed: it reads like the cancel of a waiting run
    elif update.get("red_passed") is False or update.get("gate_passed") is False:
        steps = paths.ended(steps, name, "failed")
    elif paths.finishes(function):
        steps = paths.ended(steps, name, "done")
    if "stages" in update:  # the path is known now
        steps = paths.branched(steps, update["stages"])
    changes["steps"] = steps
    return changes


def tracked(
    store: RunStorePort, run_id: str, function: str, state: Mapping[str, Any],
    run: Callable[[], dict[str, Any]], stage: str | None = None,
) -> dict[str, Any]:
    """Run one graph node and record the step it belongs to before and after.

    Args:
        store: The run store.
        run_id: The run.
        function: The name of the node's function.
        state: The typed state of the route.
        run: Runs the node.
        stage: The planning stage of the node, if it has one.

    Returns:
        dict: The node's state update.
    """
    name = paths.step_id(function, stage)
    if name is None:
        return run()
    _write(store, run_id, lambda record: _before(function, name, state, record))
    update = run()
    _write(store, run_id, lambda record: _after(function, name, update or {}, record))
    return update


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Unrecorded criteria ids stay apart from none; a gate answered
#   "cancel" is not done. (#BO-4600f-1) (#BO-4600f-2)
# - 2026-12-26 [python-coder]: A lost progress write never fails a run; the workspace folder
#   is recorded. (#BO-4600f-1) (#BO-4600f-2)
# - 2026-12-25 [python-coder]: The runner records steps and criteria ids. (#BO-4600f-1)
#   (#BO-4600f-2)
# - 2026-12-30 [python-coder]: A page run has a shorter step list. (#BO-3500e-3)
# ====================================================================
