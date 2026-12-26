"""
MODULE: kernel.graphs.run_list.view
GOAL: Read a run's name, progress, waiting line, current step and open failure from its record.
BUSINESS CONTEXT: BO-4600f-1. An agent session, Atlas and a terminal receive the same figures,
    and only what the runner recorded: nothing is derived from the current route code.
ARCHITECTURE: Pure over RunRecord. A decision run keeps the name and waiting line that
    DK-900e-2-iv gives it.
"""

from __future__ import annotations

from typing import Any

from kernel.graphs.record_fields import tables
from kernel.graphs.routes import ROUTES, Route
from kernel.graphs.run_list.steps import settled
from kernel.persistence.base import RunRecord
from kernel.persistence.run_view_fields import RunStep

_PARTIES = {"waiting_human": "person", "waiting_host": "agent_session"}
_FINISHED_STEPS = ("done", "skipped")
_CHECKS_WAIT = "Waiting for the checks of the pull request on GitHub"
_FAILURE_KEYS = ("node", "kind", "code", "attempt", "remedy", "restartable", "provider",
                 "artifact_paths")


def _route(record: RunRecord) -> Route | None:
    """Return the registered route of a run, by its name or else its run kind."""
    return ROUTES.get(record.route or "") or next(
        (route for route in ROUTES.values() if route.run_kind == record.run_kind), None)


def name_of(record: RunRecord) -> str:
    """Return "<verb>: <subject>" for a run of a route, its run id without a recorded subject.

    A run of no registered route keeps the name stored for it.
    """
    route = _route(record)
    if route is None:
        return record.subject or record.name or record.run_id
    return f"{route.verb}: {record.subject}" if record.subject else record.run_id


def _steps(record: RunRecord) -> list[RunStep] | None:
    """Return the recorded steps as they stand against the run's status.

    Settled on reading, so that no writer of a status can leave a step contradicting it.
    """
    return None if record.steps is None else settled(record.steps, record.status)


def _progress(steps: list[RunStep] | None) -> dict[str, Any] | None:
    """Return the finished and total steps, or None without a recorded step list."""
    if not steps:
        return None
    done = sum(step.status in _FINISHED_STEPS for step in steps)
    return {"done": done, "total": len(steps), "unit": "steps"}


def _current(steps: list[RunStep] | None, status: str) -> RunStep | None:
    """Return the step the run is at, waits at or stopped at; None for an ended run."""
    wanted = {"running": ("running", "pending"), "failed": ("failed",),
              "waiting_human": ("waiting_human", "running"),
              "waiting_host": ("waiting_host", "running")}.get(status, ())
    for state in wanted:
        found = [step for step in steps or [] if step.status == state]
        if found:  # an earlier check may have failed too: the last one stopped the run
            return found[-1] if state == "failed" else found[0]
    return None


def _waiting_line(record: RunRecord, steps: list[RunStep] | None, status: str) -> str | None:
    """Return whom the run waits for and at which step, or None when it waits for nothing."""
    party = _PARTIES.get(status)
    if party is None:
        return None
    step = _current(steps, status)
    if record.run_kind == "build" and status == "waiting_host" \
            and (step is None or step.id == "watch_merge"):
        return _CHECKS_WAIT
    who = tables()["parties"][party]
    return f"{who}: {step.label}" if step else who


def failure_flag(record: RunRecord) -> dict[str, bool] | None:
    """Return what a list entry carries of the open failure."""
    return None if record.failure is None else {"restartable": record.failure.restartable}


def route_fields(record: RunRecord, status: str) -> dict[str, Any]:
    """Return the fields a list entry adds for a run of a route."""
    steps = _steps(record)
    failed = None if steps is None else sum(step.status == "failed" for step in steps)
    return {"name": name_of(record), "progress": _progress(steps),
            "waiting_for": _waiting_line(record, steps, status), "failed_leaf_count": failed}


def detail(record: RunRecord, status: str) -> dict[str, Any]:
    """Return the step list and current step that only the status of a route run gives.

    `step_list` is None for a run without a recorded step list; `steps` of the status answer
    stays the step records it was (DK-900e-2).
    """
    steps = _steps(record)
    current = _current(steps, status)
    listed = None if steps is None else [
        {**step.model_dump(mode="json"), "is_subgraph": False, "level_id": None}
        for step in steps]
    return {"current_step_id": current.id if current else None, "step_list": listed}


def failure_block(record: RunRecord) -> dict[str, Any] | None:
    """Return the whole recorded open failure as status shows it."""
    failure = record.failure
    if failure is None:
        return None
    return {key: getattr(failure, key) for key in _FAILURE_KEYS}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Steps are settled against the status when read; the run id
#   without a subject; the merge wait names GitHub. (#BO-4600f-1)
# - 2026-12-25 [python-coder]: Name, progress, waiting line and failure. (#BO-4600f-1)
# ====================================================================
