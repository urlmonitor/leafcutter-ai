"""
MODULE: kernel.graphs.routes
GOAL: The one registry of the routes a run can be started on.
BUSINESS CONTEXT: DK-900e-1 / ADR-085 section 1.4. A route is named exactly; free text is never
    resolved to one.
ARCHITECTURE: Data only, importable without LangGraph. A route's graph module is imported by
    its load() alone, so a name can be registered before its graph ships: load() then raises
    ImportError. load() returns (request factory, start entry):
    factory(*subject_ids, **request_file_fields) builds the request and refuses it with
    ValueError or TypeError; start(request, *, install_root, workspace, run_id) runs in the
    worker and adopts the run record that already exists.
    load_answer() returns (check, resume), how an answered run goes on
    (kernel.graphs.answering.continuation); a route without it takes no answer.
    restartable_answer says that a failed continuation can be continued again, from the
    recorded answer; without it such a failure ends the run.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Entry = tuple[Callable[..., Any], Callable[..., Any]]


@dataclass(frozen=True)
class Route:
    """A registered route: its name and how its graph module is loaded."""

    name: str
    load: Callable[[], Entry]
    load_answer: Callable[[], Entry] | None = None
    restartable_answer: bool = False
    verb: str = "Run"
    """The first word of the run's name in the run list."""
    run_kind: str = ""
    """The run kind of the route, for a run that was not started through `run`."""


def _plan_feature() -> Entry:
    """Load the planning route (DK-900d)."""
    from kernel.graphs.plan_feature import PlanningRequest, start_planning_run  # noqa: PLC0415

    return PlanningRequest, start_planning_run


def _build_feature() -> Entry:
    """Load the AC-driven build route (DK-900b)."""
    from kernel.graphs.build_run import BuildRequest, start_build_run  # noqa: PLC0415

    return BuildRequest, start_build_run


def _plan_feature_answer() -> Entry:
    """Load how a planning run takes an answer (DK-900d-2)."""
    from kernel.graphs.planning.answer import check, resume  # noqa: PLC0415

    return check, resume


def _build_feature_answer() -> Entry:
    """Load how a build run takes an answer (DK-900f-1)."""
    from kernel.graphs.build_run.answer import check, resume  # noqa: PLC0415

    return check, resume


ROUTES: dict[str, Route] = {
    route.name: route
    for route in (
        Route("plan-feature", _plan_feature, _plan_feature_answer, restartable_answer=True,
              verb="Plan", run_kind="planning"),
        Route("build-feature", _build_feature, _build_feature_answer, restartable_answer=True,
              verb="Build", run_kind="build"),
    )
}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: A build run takes an answer too. (#DK-900f-1)
# - 2026-12-25 [python-coder]: A planning run takes an answer; a failed continuation of it
#   can be continued again. (#DK-900d-2)
# - 2026-12-25 [python-coder]: A route declares how an answer continues its run; neither
#   installed route ships that module yet, so answering is refused. (#DK-900f-1)
# - 2026-12-25 [python-coder]: Both routes are registered before their graph modules exist;
#   starting one is refused as route_unavailable until then. (#DK-900e-1)
# - 2026-12-25 [python-coder]: A route declares the verb of its runs' names. (#BO-4600f-1)
# ====================================================================
