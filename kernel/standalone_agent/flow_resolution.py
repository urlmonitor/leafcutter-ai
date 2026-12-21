"""
MODULE: kernel.standalone_agent.flow_resolution
GOAL: Load the one flow a BA assignment names, from the granted read_roots only, and resolve
    the requested node ids against its real steps and branches.
BUSINESS CONTEXT: DK-700a-1 admits the assignment's required source references (the flow with
    detail and notify nodes, and the linked catalog); an unknown node must block admission
    before any specialist starts (DK-700f-2 exit 2).
ARCHITECTURE: Reads only docs/product-truth/flows/<flow>.flow.json through
    kernel.standalone_agent.paths' containment checks; never falls back to a checkout path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace
from kernel.standalone_agent.read_budget import ReadLedger

_FLOW_RELATIVE_TEMPLATE = "docs/product-truth/flows/{flow}.flow.json"


@dataclass(frozen=True)
class FlowNode:
    """One requested node resolved against the flow's own steps/branches."""

    node_id: str
    kind: str
    """'step' or 'branch', matching product_truth.node_kind in config/ac_store_schema.json."""
    label: str
    screen: str | None
    entities: list[str]
    from_node: str | None
    """The step id a branch condition hangs off; None for a step."""
    scenario: dict[str, str] | None
    """The flow's acceptance_scenarios entry (given/when/then). Scripted-only; a live
    provider is never given this canned answer key."""
    description: str = ""
    """The flow's own prose description of this node. Safe to hand to a live provider."""
    condition: str | None = None
    """The branch condition (None for a step). Safe to hand to a live provider."""


@dataclass(frozen=True)
class FlowContext:
    """Everything the scripted BA transposition needs from one resolved flow."""

    flow_id: str
    flow_kind: str
    source: str
    nodes: dict[str, FlowNode]


def _scenario_for(flow_doc: dict[str, Any], node_id: str) -> dict[str, str] | None:
    """Return the acceptance_scenarios entry whose 'for' matches node_id, if any."""
    for scenario in flow_doc.get("acceptance_scenarios", []):
        if scenario.get("for") == node_id:
            return scenario
    return None


def _node_from_step(flow_doc: dict[str, Any], step: dict[str, Any]) -> FlowNode:
    """Build a FlowNode for a flow step entry."""
    return FlowNode(
        node_id=step["id"],
        kind="step",
        label=step.get("label", step["id"]),
        screen=step.get("screen"),
        entities=list(step.get("reads", [])),
        from_node=None,
        scenario=_scenario_for(flow_doc, step["id"]),
        description=step.get("description", ""),
    )


def _node_from_branch(flow_doc: dict[str, Any], branch: dict[str, Any]) -> FlowNode:
    """Build a FlowNode for a flow branch entry."""
    return FlowNode(
        node_id=branch["id"],
        kind="branch",
        label=branch.get("label", branch["id"]),
        screen=branch.get("screen"),
        entities=list(branch.get("reads", [])),
        from_node=branch.get("from"),
        scenario=_scenario_for(flow_doc, branch["id"]),
        description=branch.get("description", ""),
        condition=branch.get("condition"),
    )


def load_flow(workspace: Path, flow: str, read_roots: list[str], ledger: ReadLedger) -> dict[str, Any]:
    """Read, parse and self-check the flow JSON file named by the assignment.

    Args:
        workspace: The consumer workspace root (already resolved).
        flow: The flow id (e.g. 'fern-and-fig/customer-buys-a-plant').
        read_roots: The role_policy.read_roots the caller granted for this run.
        ledger: The run's read budget; charged once for this file.

    Returns:
        dict: The parsed flow document.

    Raises:
        AdmissionError: If the flow file escapes the workspace/read_roots, is missing, is not
            valid JSON, or does not itself declare the requested flow id.
    """
    relative = _FLOW_RELATIVE_TEMPLATE.format(flow=flow)
    resolved = resolve_in_workspace(workspace, relative, label="flow")
    ensure_within_read_roots(workspace, resolved, read_roots, label="flow")
    if not resolved.is_file():
        fail_admission(f"flow '{flow}' has no file at {relative}")
    ledger.charge(f"flow '{flow}'")
    try:
        flow_doc = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail_admission(f"flow '{flow}' is unreadable or corrupt: {exc}")
    if not isinstance(flow_doc, dict) or flow_doc.get("id") != flow:
        fail_admission(f"flow '{flow}' does not match the file's own id")
    return flow_doc


def resolve_nodes(flow_doc: dict[str, Any], flow: str, nodes: list[str]) -> FlowContext:
    """Resolve the requested node ids against the flow's real steps and branches.

    Args:
        flow_doc: The parsed flow document returned by `load_flow`.
        flow: The flow id, carried into the returned context.
        nodes: The node ids the assignment requested.

    Returns:
        FlowContext: The resolved flow metadata plus one FlowNode per requested node.

    Raises:
        AdmissionError: If a requested node id is not one of the flow's steps or branches.
    """
    by_id: dict[str, FlowNode] = {}
    for step in flow_doc.get("steps", []):
        by_id[step["id"]] = _node_from_step(flow_doc, step)
    for branch in flow_doc.get("branches", []):
        by_id[branch["id"]] = _node_from_branch(flow_doc, branch)

    unknown = [node_id for node_id in nodes if node_id not in by_id]
    if unknown:
        fail_admission(f"Unknown node(s) {unknown} in flow '{flow}'. Supply only existing node IDs.")

    return FlowContext(
        flow_id=flow,
        flow_kind=flow_doc.get("kind", "user"),
        source=flow_doc.get("source", "mock"),
        nodes={node_id: by_id[node_id] for node_id in nodes},
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: FlowNode now also carries the flow's own
#   description/condition prose (never the scripted acceptance scenario)
#   so a live provider can be grounded in the real flow without ever
#   seeing the scripted answer key. (#DK-700a-2-ii)
# ====================================================================
