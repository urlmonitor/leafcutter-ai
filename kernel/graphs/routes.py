"""
MODULE: kernel.graphs.routes
GOAL: The one registry of the routes a run can be started on.
BUSINESS CONTEXT: DK-900e-1 / ADR-085 section 1.4. A route is named exactly; free text is never
    resolved to one.
ARCHITECTURE: The registry, importable without LangGraph. A route's graph module is imported by
    its load() alone, so a name can be registered before its graph ships: load() then raises
    ImportError. load() returns (request factory, start entry):
    factory(*subject_ids, **request_file_fields) builds the request and refuses it with
    ValueError or TypeError; start(request, *, install_root, workspace, run_id) runs in the
    worker and adopts the run record that already exists.
    load_answer() returns (check, resume), how an answered run goes on
    (kernel.graphs.answering.continuation); a route without it takes no answer.
    restartable_answer says that a failed continuation can be continued again, from the
    recorded answer; without it such a failure ends the run.
    load_continue() returns (read_state, continue_run), how a stopped run goes on
    (kernel.graphs.resuming). load_graph() returns the uncompiled graph, whose shape alone is
    the route fingerprint (ADR-084 section 9.5): node names, node kinds and edges.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import json
from typing import Any, cast

from kernel.contracts.base import sha256_hex

Entry = tuple[Callable[..., Any], Callable[..., Any]]

_AGENT_NODES = ("triage", "classify", "write_failing_tests", "implement", "review",
                "prepare_wrong_versions")
_PERSON_NODES = ("open_red_gate", "open_code_gate", "red_decision", "code_decision")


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
    load_continue: Callable[[], Entry] | None = None
    load_graph: Callable[[], Any] | None = None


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


def _plan_feature_continue() -> Entry:
    """Load how a stopped planning run goes on."""
    from kernel.graphs.plan_feature import (  # noqa: PLC0415
        continue_planning_run,
        read_planning_state,
    )

    return read_planning_state, continue_planning_run


def _build_feature_continue() -> Entry:
    """Load how a stopped build run goes on."""
    from kernel.graphs.build_run.api import (  # noqa: PLC0415
        continue_build_run,
        read_build_state,
    )

    return read_build_state, continue_build_run


def _plan_feature_graph() -> Any:
    """Build the planning graph for its shape; no node is run, so it needs no run."""
    from kernel.graphs.planning.graph import build_planning_graph  # noqa: PLC0415

    return build_planning_graph(cast(Any, None))


def _build_feature_graph() -> Any:
    """Build the build graph for its shape; no node is run, so it needs no run."""
    from kernel.graphs.build_run.graph import build_graph  # noqa: PLC0415

    return build_graph(cast(Any, None))


def _node_kind(name: str) -> str:
    """Return whether a node is an agent node, a gate node or a step node."""
    if name in _AGENT_NODES or name.startswith("author_"):
        return "agent"
    return "gate" if name in _PERSON_NODES or name.startswith(("gate_", "open_gate_")) \
        else "step"


def route_fingerprint(route: Route) -> str | None:
    """Return the digest of a route graph's shape, the same in every process and platform.

    Returns:
        str | None: "sha256:<hex>", or None for a route that declares no graph.

    Raises:
        ImportError: If the route's graph is not part of the install.
    """
    if route.load_graph is None:
        return None
    graph = route.load_graph()
    conditional = [(source, target) for source, branches in graph.branches.items()
                   for branch in branches.values() for target in (branch.ends or {}).values()]
    shape = {
        "route": route.name,
        "nodes": [[name, _node_kind(name)] for name in sorted(graph.nodes)],
        "edges": sorted([source, target] for source, target in graph.edges),
        "conditional_edges": sorted([source, target] for source, target in conditional),
    }
    return f"sha256:{sha256_hex(json.dumps(shape, separators=(',', ':')))}"


ROUTES: dict[str, Route] = {
    route.name: route
    for route in (
        Route("plan-feature", _plan_feature, _plan_feature_answer, restartable_answer=True,
              verb="Plan", run_kind="planning", load_continue=_plan_feature_continue,
              load_graph=_plan_feature_graph),
        Route("build-feature", _build_feature, _build_feature_answer, restartable_answer=True,
              verb="Build", run_kind="build", load_continue=_build_feature_continue,
              load_graph=_build_feature_graph),
    )
}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A route declares how a stopped run goes on and the graph its
#   fingerprint is taken from. (#DK-900f-2)
# - 2026-12-25 [python-coder]: A build run takes an answer too. (#DK-900f-1)
# - 2026-12-25 [python-coder]: A planning run takes an answer; a failed continuation of it
#   can be continued again. (#DK-900d-2)
# - 2026-12-25 [python-coder]: A route declares how an answer continues its run; neither
#   installed route ships that module yet, so answering is refused. (#DK-900f-1)
# - 2026-12-25 [python-coder]: Both routes are registered before their graph modules exist;
#   starting one is refused as route_unavailable until then. (#DK-900e-1)
# - 2026-12-25 [python-coder]: A route declares the verb of its runs' names. (#BO-4600f-1)
# ====================================================================
