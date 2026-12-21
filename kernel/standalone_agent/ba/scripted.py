"""
MODULE: kernel.standalone_agent.ba.scripted
GOAL: Deterministic, offline business-analyst transposition: turn the resolved flow nodes'
    own scripted acceptance scenarios into separate, reviewable L2/L3 AC proposals.
BUSINESS CONTEXT: DK-700a-2-i completes from supplied context alone (no live model call);
    DK-700a-2-ii keeps this canned answer key out of the live provider's evidence entirely —
    kernel.standalone_agent.ba.claude never reads node.scenario.
ARCHITECTURE: Pure function of (flow_ctx, parent_meta, mock_data, nodes) -> no I/O. Resolves
    one kernel.standalone_agent.ba.records.Behavior per node from the flow's own
    acceptance_scenarios, then shares kernel.standalone_agent.ba.records.render_proposals
    with the live provider so both publish the identical shape of files.
"""

from __future__ import annotations

from kernel.standalone_agent.ba.records import Behavior, Proposal, render_proposals
from kernel.standalone_agent.flow_resolution import FlowContext, FlowNode
from kernel.standalone_agent.parent_lookup import ParentMeta

__all__ = ["Proposal", "build_proposals"]


def _title_text(node: FlowNode) -> str:
    """Derive a short title from the node's own acceptance_scenarios 'then' clause."""
    then = (node.scenario or {}).get("then", "").strip()
    if then:
        return then[0].upper() + then[1:]
    return node.label


def _behavior_for(node: FlowNode) -> Behavior:
    """Resolve one Behavior from a node's own scripted acceptance scenario.

    kernel.standalone_agent.runner._check_scenarios already requires `node.scenario` to be
    present with nonempty given/when/then before the scripted provider is ever reached.
    """
    return Behavior(title=_title_text(node), clauses=dict(node.scenario or {}))


def build_proposals(
    nodes: list[str], flow_ctx: FlowContext, parent: ParentMeta, mock_data: str,
) -> list[Proposal]:
    """Transpose the resolved flow nodes' own scripted scenarios into AC proposals.

    Args:
        nodes: The assignment's requested node ids, in the order supplied.
        flow_ctx: The resolved flow context (steps and branches already matched to nodes).
        parent: The parent AC's identity (component/components/example_product).
        mock_data: The assignment's mock_data id, echoed into product_truth.

    Returns:
        list[Proposal]: One proposal per requested node, steps before their branches.

    Raises:
        AdmissionError: If a requested branch's step was not itself requested.
    """
    behaviors = {node_id: _behavior_for(flow_ctx.nodes[node_id]) for node_id in nodes}
    return render_proposals(nodes, flow_ctx, parent, mock_data, behaviors)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: Factored ID assignment, link rendering and
#   record shape out to kernel.standalone_agent.ba.records.render_proposals
#   so the live Claude provider (ba_claude) can publish the identical shape
#   of proposals from a different behavior source; this module now only
#   resolves one Behavior per node from the flow's own scripted
#   acceptance_scenarios. (#DK-700a-2-ii)
# ====================================================================
