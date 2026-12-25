"""
MODULE: kernel.standalone_agent.ba.records
GOAL: Turn one resolved behavior per selected flow node — wherever it came from — into
    separate, reviewable L2/L3 AC proposals with identical identities, links and provenance.
BUSINESS CONTEXT: DK-700a-2-ii completes a live run under the same contract, input and
    artifact boundaries as the offline run: the scripted and live providers must publish the
    same shape of files for the same assignment, differing only in who authored the
    title/given/when/then clauses. DK-700a-3/DK-700a-4 own the per-file and link invariants
    this module still enforces regardless of the behavior's source.
ARCHITECTURE: Pure function of (flow_ctx, parent_meta, mock_data, behaviors) -> no I/O.
    kernel.standalone_agent.ba.scripted and kernel.standalone_agent.ba.claude each resolve
    their own Behavior per node and share this renderer; the runner validates and writes
    the returned proposals.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.flow_resolution import FlowContext, FlowNode
from kernel.standalone_agent.parent_lookup import ParentMeta

#: Lowercase Roman-numeral suffixes used for L3 children under one L2 step ('-i', '-ii', ...).
_ROMAN_SUFFIXES = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")


@dataclass(frozen=True)
class Behavior:
    """One resolved title and Given/When/Then clause set for one flow node.

    The source is deliberately opaque to this module: kernel.standalone_agent.ba.scripted
    builds one from the flow's own acceptance_scenarios; kernel.standalone_agent.ba.claude
    builds one from a live provider's response. Neither is privileged by this renderer.
    """

    title: str
    clauses: dict[str, str]
    """given/when/then, each a nonempty single-line string."""


@dataclass(frozen=True)
class Proposal:
    """One proposed AC file: its target filename and its full record."""

    filename: str
    data: dict[str, object]


def _today() -> str:
    """Return today's UTC date as YYYY-MM-DD."""
    return datetime.now(timezone.utc).date().isoformat()


def _criteria_text(clauses: dict[str, str], fallback: str) -> str:
    """Build a Given/When/Then criteria body from a resolved behavior's clauses."""
    lines = []
    if clauses.get("given"):
        lines.append(f"Given {clauses['given'].strip()},")
    if clauses.get("when"):
        lines.append(f"When {clauses['when'].strip()},")
    if clauses.get("then"):
        lines.append(f"Then {clauses['then'].strip()}.")
    return "\n".join(lines) if lines else fallback


def _assigned_agent(parent: ParentMeta) -> str:
    """Pick a plausible downstream implementer from the parent's own component namespace."""
    return "frontend-coder" if "ux" in parent.component.lower() else "python-coder"


def _product_truth_entry(
    flow_ctx: FlowContext, node: FlowNode, mock_data: str, asof: str,
) -> dict[str, object]:
    """Build the product_truth back-reference entry for one resolved node."""
    return {
        "flow": flow_ctx.flow_id,
        "node": node.node_id,
        "node_kind": node.kind,
        "flow_kind": flow_ctx.flow_kind,
        "screen": node.screen,
        "mock_data": mock_data,
        "entities": sorted(node.entities),
        "source": flow_ctx.source,
        "asof": asof,
    }


def _base_record(
    *, ac_id: str, level: str, behavior: Behavior, parent: ParentMeta, node: FlowNode,
    flow_ctx: FlowContext, mock_data: str, depends_on: list[str], created: str,
) -> dict[str, object]:
    """Build the full AC record shared by both the L2 step and the L3 branch proposals."""
    title = behavior.title
    record: dict[str, object] = {
        "id": ac_id,
        "origin_agent": "business-analyst",
        "title": title,
        "level": level,
        "component": parent.component,
        "components": parent.components,
        "status": "active",
        "priority": "medium",
        "work_status": "todo",
        "req_status": "draft",
        "readiness": "draft",
        "created": created,
        "implemented_by": [],
        "amended_by": [],
        "superseded_by": None,
        "risk_surface": "internal",
        "change_target": "code",
        "criteria": _criteria_text(behavior.clauses, title),
        "depends_on": depends_on,
        "covered_by": [],
        "doc_links": [{
            "path": f"docs/product-truth/flows/{flow_ctx.flow_id}.flow.json",
            "relationship": "implemented-by-step",
            "status": "exists",
        }],
        "assigned_agent": _assigned_agent(parent),
        "estimated_complexity": "S",
        "test_intent": [{
            "clause": behavior.clauses.get("then", title).strip().rstrip(".") + ".",
            "needs_test": True,
            "reason": "The selected flow node has an observable outcome.",
        }],
        "product_truth": [_product_truth_entry(flow_ctx, node, mock_data, created)],
    }
    if parent.example_product:
        record["example_product"] = parent.example_product
    return record


def render_proposals(
    nodes: list[str], flow_ctx: FlowContext, parent: ParentMeta, mock_data: str,
    behaviors: dict[str, Behavior],
) -> list[Proposal]:
    """Transpose one resolved Behavior per node into separate, reviewable L2/L3 AC proposals.

    Args:
        nodes: The assignment's requested node ids, in the order supplied.
        flow_ctx: The resolved flow context (steps and branches already matched to nodes).
        parent: The parent AC's identity (component/components/example_product).
        mock_data: The assignment's mock_data id, echoed into product_truth.
        behaviors: One resolved Behavior per requested node id.

    Returns:
        list[Proposal]: One proposal per requested node, steps before their branches.

    Raises:
        AdmissionError: If a requested branch's step was not itself requested, or a node is
            missing its resolved behavior.
    """
    created = _today()
    step_ac_ids: dict[str, str] = {}
    proposals: list[Proposal] = []
    counter = parent.last_child

    for node_id in nodes:
        node = flow_ctx.nodes[node_id]
        if node.kind != "step":
            continue
        if node_id not in behaviors:
            fail_admission(f"No resolved behavior for step '{node_id}'")
        counter += 1
        ac_id = f"{parent.id}-{counter}"
        step_ac_ids[node_id] = ac_id
        record = _base_record(
            ac_id=ac_id, level="L2", behavior=behaviors[node_id], parent=parent, node=node,
            flow_ctx=flow_ctx, mock_data=mock_data, depends_on=[parent.id], created=created,
        )
        proposals.append(Proposal(f"{ac_id}.yaml", record))

    branch_counters: dict[str, int] = {}
    for node_id in nodes:
        node = flow_ctx.nodes[node_id]
        if node.kind != "branch":
            continue
        if node_id not in behaviors:
            fail_admission(f"No resolved behavior for branch '{node_id}'")
        if node.from_node not in step_ac_ids:
            fail_admission(
                f"branch '{node_id}' depends on step '{node.from_node}', which was not "
                "requested in nodes"
            )
        step_ac_id = step_ac_ids[node.from_node]
        branch_counters[step_ac_id] = branch_counters.get(step_ac_id, 0) + 1
        if branch_counters[step_ac_id] > len(_ROMAN_SUFFIXES):
            fail_admission(f"Too many branches for {step_ac_id}")
        suffix = _ROMAN_SUFFIXES[branch_counters[step_ac_id] - 1]
        ac_id = f"{step_ac_id}-{suffix}"
        record = _base_record(
            ac_id=ac_id, level="L3", behavior=behaviors[node_id], parent=parent, node=node,
            flow_ctx=flow_ctx, mock_data=mock_data, depends_on=[step_ac_id], created=created,
        )
        proposals.append(Proposal(f"{ac_id}.yaml", record))
        for proposal in proposals:
            if proposal.data["id"] == step_ac_id:
                children = proposal.data["covered_by"]
                if not isinstance(children, list):
                    fail_admission(f"Invalid children for {step_ac_id}")
                children.append(ac_id)

    return proposals


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder] New module, factored out of ba_scripted so the live
#   Claude provider (ba_claude) can publish the identical shape of proposals from a
#   different behavior source, without duplicating ID assignment or link rendering.
#   (#DK-700a-2-ii)
# ====================================================================
