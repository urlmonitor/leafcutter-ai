"""
MODULE: kernel.standalone_agent.ba.scripted
GOAL: Deterministic, offline business-analyst transposition: turn the resolved flow nodes'
    own scripted acceptance scenarios into separate, reviewable L2/L3 AC proposals.
BUSINESS CONTEXT: DK-700a-2-i completes from supplied context alone (no live model call);
    DK-700a-2-ii keeps this canned answer key out of the live provider's evidence entirely —
    kernel.standalone_agent.ba.claude never reads node.scenario. DK-900d-1-ii answers an
    assignment without a flow with one requirement derived from the parent's title.
ARCHITECTURE: Pure function of (flow_ctx, parent_meta, mock_data, nodes) -> no I/O. Resolves
    one kernel.standalone_agent.ba.clauses.Behavior per node from the flow's own
    acceptance_scenarios, then shares kernel.standalone_agent.ba.records.render_proposals
    with the live provider so both publish the identical shape of files.
"""

from __future__ import annotations

from kernel.standalone_agent.ba.clauses import Behavior
from kernel.standalone_agent.ba.records import (
    Proposal, open_l2_ids, render_proposals, render_request,
)
from kernel.standalone_agent.flow_resolution import FlowContext, FlowNode
from kernel.standalone_agent.parent_lookup import ParentMeta, RequestDetail

__all__ = ["Proposal", "build_proposals", "build_request_proposals"]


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
    scenario = node.scenario or {}
    then = scenario.get("then", "")
    return Behavior(_title_text(node), scenario.get("given", ""), scenario.get("when", ""),
                    (then,) if then else ())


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


def build_request_proposals(detail: RequestDetail) -> list[Proposal]:
    """Answer a flow-less request without a model: one requirement derived from the parent title.

    The requirement goes below the parent's first stored L2 that is not done if it has one,
    else directly below the parent.

    Args:
        detail: The parent, its stored children and the stored records the request names.

    Returns:
        list[Proposal]: Exactly one draft proposal.
    """
    title = " ".join(detail.parent.title.split()) or detail.parent.id
    open_l2 = sorted(
        (ac_id for ac_id in open_l2_ids(detail) if ac_id.rpartition("-")[2].isdigit()),
        key=lambda ac_id: int(ac_id.rpartition("-")[2]),
    )
    entry = {
        "key": "request",
        "under": open_l2[0] if open_l2 else "",
        "relates_to": [],
        "behavior": Behavior(
            f"Request for {title}", f"the stored requirement '{title}' is the parent",
            "the request is carried out", ("the requested behavior can be observed",)),
    }
    return render_request([entry], detail)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: Factored ID assignment, link rendering and
#   record shape out to kernel.standalone_agent.ba.records.render_proposals
#   so the live Claude provider (ba_claude) can publish the identical shape
#   of proposals from a different behavior source; this module now only
#   resolves one Behavior per node from the flow's own scripted
#   acceptance_scenarios. (#DK-700a-2-ii)
# - 2026-12-28 [python-coder]: build_request_proposals, the scripted answer of an assignment
#   without a flow. (#DK-900d-1-ii)
# - 2026-12-31 [python-coder]: A scenario's "then" is its one outcome. (#DK-900b-2-x)
# ====================================================================
