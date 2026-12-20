"""
MODULE: kernel.standalone_agent.ba_scripted
GOAL: Deterministic, offline business-analyst transposition: turn the resolved flow nodes,
    the parent AC and the linked catalog into separate, reviewable L2/L3 AC proposals.
BUSINESS CONTEXT: DK-700a-2-i completes from supplied context alone (no live model call);
    DK-700a-3 emits each proposed criterion as its own file, never applied silently;
    DK-700a-4 requires every file to carry valid parent/flow links and an envelope that
    agrees with the files it names.
ARCHITECTURE: Pure function of (flow_ctx, parent_meta, mock_data, nodes) -> no I/O. The
    runner is responsible for validating and writing the returned proposals.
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
class Proposal:
    """One proposed AC file: its target filename and its full record."""

    filename: str
    data: dict[str, object]


def _today() -> str:
    """Return today's UTC date as YYYY-MM-DD."""
    return datetime.now(timezone.utc).date().isoformat()


def _criteria_text(scenario: dict[str, str] | None, fallback: str) -> str:
    """Build a Given/When/Then criteria body from a flow acceptance_scenarios entry."""
    if not scenario:
        return fallback
    lines = []
    if scenario.get("given"):
        lines.append(f"Given {scenario['given'].strip()},")
    if scenario.get("when"):
        lines.append(f"When {scenario['when'].strip()},")
    if scenario.get("then"):
        lines.append(f"Then {scenario['then'].strip()}.")
    return "\n".join(lines) if lines else fallback


def _title_text(node: FlowNode) -> str:
    """Derive a short title from the node's own acceptance_scenarios 'then' clause."""
    then = (node.scenario or {}).get("then", "").strip()
    if then:
        return then[0].upper() + then[1:]
    return node.label


def _assigned_agent(parent: ParentMeta) -> str:
    """Pick a plausible downstream implementer from the parent's own component namespace."""
    return "frontend-coder" if "ux" in parent.component.lower() else "python-coder"


def _product_truth_entry(
    flow_ctx: FlowContext, node: FlowNode, mock_data: str, asof: str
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
    *, ac_id: str, level: str, title: str, parent: ParentMeta, node: FlowNode,
    flow_ctx: FlowContext, mock_data: str, depends_on: list[str], created: str,
) -> dict[str, object]:
    """Build the full AC record shared by both the L2 step and the L3 branch proposals."""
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
        "criteria": _criteria_text(node.scenario, title),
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
            "clause": (node.scenario or {}).get("then", title).strip().rstrip(".") + ".",
            "needs_test": True,
            "reason": "The selected flow node has an observable outcome.",
        }],
        "product_truth": [_product_truth_entry(flow_ctx, node, mock_data, created)],
    }
    if parent.example_product:
        record["example_product"] = parent.example_product
    return record


def build_proposals(
    nodes: list[str], flow_ctx: FlowContext, parent: ParentMeta, mock_data: str,
) -> list[Proposal]:
    """Transpose the resolved flow nodes into separate, reviewable L2/L3 AC proposals.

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
    created = _today()
    step_ac_ids: dict[str, str] = {}
    proposals: list[Proposal] = []
    counter = 0

    for node_id in nodes:
        node = flow_ctx.nodes[node_id]
        if node.kind != "step":
            continue
        counter += 1
        ac_id = f"{parent.id}-{counter}"
        step_ac_ids[node_id] = ac_id
        record = _base_record(
            ac_id=ac_id, level="L2", title=_title_text(node), parent=parent, node=node,
            flow_ctx=flow_ctx, mock_data=mock_data, depends_on=[parent.id], created=created,
        )
        proposals.append(Proposal(f"{ac_id}.yaml", record))

    branch_counters: dict[str, int] = {}
    for node_id in nodes:
        node = flow_ctx.nodes[node_id]
        if node.kind != "branch":
            continue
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
            ac_id=ac_id, level="L3", title=_title_text(node), parent=parent, node=node,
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
