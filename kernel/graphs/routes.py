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


def _plan_feature() -> Entry:
    """Load the planning route (DK-900d)."""
    from kernel.graphs.plan_feature import PlanningRequest, start_planning_run  # noqa: PLC0415

    return PlanningRequest, start_planning_run


def _build_feature() -> Entry:
    """Load the AC-driven build route (DK-900b)."""
    from kernel.graphs.build_run import BuildRequest, start_build_run  # noqa: PLC0415

    return BuildRequest, start_build_run


ROUTES: dict[str, Route] = {
    route.name: route
    for route in (Route("plan-feature", _plan_feature), Route("build-feature", _build_feature))
}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Both routes are registered before their graph modules exist;
#   starting one is refused as route_unavailable until then. (#DK-900e-1)
# ====================================================================
