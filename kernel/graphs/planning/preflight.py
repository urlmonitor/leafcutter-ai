"""
MODULE: kernel.graphs.planning.preflight
GOAL: Refuse, before an author is paid, a plan the business analyst could not take: a flow that
    is not there, has no dataset, or selects more steps than the parent L1 has room for.
BUSINESS CONTEXT: DK-900d-1. The same facts stopped a run only after model calls.
ARCHITECTURE: Asked when a run starts (where the request names a flow), when the stages are
    chosen (where the parent is known) and before the analyst. The limit comes from the
    repository's tree-limit hook.
"""

from __future__ import annotations

from collections.abc import Iterable
import json
from pathlib import Path
from typing import Any

import yaml

from kernel.graphs.planning import routing, workspace
from kernel.graphs.planning.checks import scripts
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv


def stop(node: str, code: str, remedy: str) -> StageStop:
    """A stop before the model call: the route has nothing the role can take."""
    return StageStop(node, kind="admission", code=code, remedy=remedy)


def authors_truth(stages: Iterable[str]) -> bool:
    """Return whether any of the chosen stages authors a product-truth artifact."""
    return any(routing.STAGES[name].truth_need for name in stages)


def parent_room(env: RunEnv, state: PlanningState, parent: str, node: str) -> str:
    """One line on how many more L2 the parent feature takes."""
    room = scripts.tree_limits(env, Path(state["workspace"]), ["--room", parent], node)
    limit, children = room["limit"], room["children"]
    free = max(limit - children, 0)
    return (f"{parent} holds {children} of at most {limit} L2 children: at most {free} "
            "new entries with an empty under.")


def record(state: PlanningState, record_id: str) -> dict[str, Any]:
    """Return a stored record's content, empty if it is not stored."""
    path = workspace.find_record(Path(state["workspace"]), record_id)
    text = None if path is None else workspace.read_text(path)
    data = yaml.safe_load(text) if text else None
    return data if isinstance(data, dict) else {}


def known_parent(state: PlanningState) -> str | None:
    """The stored L1 the analyst will decompose, if it is already known."""
    if state.get("route") == "behavioral":
        return state.get("triage_parent")
    if state.get("route") != "technical":
        return None
    features = [ac_id for ac_id in state.get("existing_acs", [])
                if record(state, ac_id).get("level") == "L1"]
    return features[0] if len(features) == 1 else None


def flow_document(state: PlanningState, flow: str, node: str) -> dict[str, Any]:
    """Return a stored flow that names a dataset, or stop."""
    path = Path(state["workspace"]) / workspace.TRUTH_ROOT / "flows" / f"{flow}.flow.json"
    text = workspace.read_text(path)
    if text is None:
        raise stop(node, "flow_not_found", f"there is no stored flow {flow!r}")
    document = json.loads(text)
    if not document.get("mock_data_ref"):
        raise stop(node, "flow_without_dataset", (
            f"the flow {flow} names no mock dataset (mock_data_ref), which the business "
            "analyst needs"))
    return document


def check_flow(env: RunEnv, state: PlanningState, node: str, flow: str,
               selected: list[str], parent: str | None) -> list[str]:
    """Return the nodes the analyst would get from a flow, or stop if it cannot take them.

    Args:
        env: The drive.
        state: The run's state.
        node: The step asking.
        flow: The flow id.
        selected: The nodes the request names; empty for all.
        parent: The L1 whose stored children count, None for a new one.

    Returns:
        list[str]: The selected node ids, or every node of the flow.

    Raises:
        StageStop: If the flow, its dataset, a node or the room under the L1 is missing.
    """
    document = flow_document(state, flow, node)
    steps = [item["id"] for item in document.get("steps", [])]
    everything = [*steps, *(item["id"] for item in document.get("branches", []))]
    unknown = [name for name in selected if name not in everything]
    if unknown:
        raise stop(node, "unknown_flow_nodes", (
            f"the flow {flow} has no node {', '.join(unknown)}; selectable: "
            f"{', '.join(everything)}"))
    taken = selected or everything
    room = scripts.tree_limits(env, Path(state["workspace"]),
                               ["--room", *([parent] if parent else [])], node)
    wanted = sum(name in taken for name in steps)
    free = room["limit"] - room["children"]
    if wanted > free:
        held = f" and {parent} already holds {room['children']}" if parent else ""
        raise stop(node, "tree_limit_exceeded", (
            f"the flow {flow} has {wanted} selected steps{held}, over the limit of "
            f"{room['limit']} L2 per L1. Select at most {max(free, 0)} steps with 'nodes'; "
            f"selectable: {', '.join(everything)}"))
    return taken


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Product-truth stage rule and the parent's room line. (#DK-900d-1-iii)
# - 2026-12-25 [python-coder]: Refusals before the authors are paid. (#DK-900d-1)
# ====================================================================
