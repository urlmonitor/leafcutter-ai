"""
MODULE: kernel.standalone_agent.ba.records
GOAL: Turn one resolved behavior per selected flow node, or one answer to a flow-less request,
    into separate, reviewable L2/L3 AC proposals with identical identities, links and provenance.
BUSINESS CONTEXT: DK-700a-2-ii completes a live run under the same contract, input and
    artifact boundaries as the offline run: the scripted and live providers must publish the
    same shape of files for the same assignment, differing only in who authored the
    title/given/when/then clauses. DK-700a-3/DK-700a-4 own the per-file and link invariants
    this module still enforces regardless of the behavior's source. DK-900d-1-ii adds the
    flow-less request, whose records name no flow, dataset or product truth.
ARCHITECTURE: Pure function of (flow_ctx, parent_meta, mock_data, behaviors) or of
    (entries, request detail) -> no I/O. kernel.standalone_agent.ba.scripted and
    kernel.standalone_agent.ba.claude each resolve their own behaviors and share this renderer;
    the runner validates and writes the returned proposals.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from kernel.standalone_agent.errors import fail_admission, fail_output_rejected
from kernel.standalone_agent.flow_resolution import FlowContext, FlowNode
from kernel.standalone_agent.parent_lookup import ParentMeta, RequestDetail

#: Lowercase Roman-numeral suffixes used for L3 children under one L2 step ('-i', '-ii', ...).
_ROMAN_SUFFIXES = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")
_UNITS = ("", "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix")
_ROMAN_VALUES = {"i": 1, "v": 5, "x": 10}
#: A flow-less request makes L3 ids from i to xx; past that the output is refused.
_MAX_SUFFIX = 20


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


def _common_record(
    *, ac_id: str, level: str, behavior: Behavior, parent: ParentMeta, depends_on: list[str],
    created: str, doc_links: list[dict[str, str]], reason: str,
) -> dict[str, object]:
    """Build the fields every proposed record shares, in the order a record has always had."""
    title = behavior.title
    return {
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
        "doc_links": doc_links,
        "assigned_agent": _assigned_agent(parent),
        "estimated_complexity": "S",
        "test_intent": [{
            "clause": behavior.clauses.get("then", title).strip().rstrip(".") + ".",
            "needs_test": True,
            "reason": reason,
        }],
    }


def _base_record(
    *, ac_id: str, level: str, behavior: Behavior, parent: ParentMeta, node: FlowNode,
    flow_ctx: FlowContext, mock_data: str, depends_on: list[str], created: str,
) -> dict[str, object]:
    """Build the full AC record shared by both the L2 step and the L3 branch proposals."""
    record = _common_record(
        ac_id=ac_id, level=level, behavior=behavior, parent=parent, depends_on=depends_on,
        created=created, reason="The selected flow node has an observable outcome.",
        doc_links=[{
            "path": f"docs/product-truth/flows/{flow_ctx.flow_id}.flow.json",
            "relationship": "implemented-by-step",
            "status": "exists",
        }],
    )
    record["product_truth"] = [_product_truth_entry(flow_ctx, node, mock_data, created)]
    if parent.example_product:
        record["example_product"] = parent.example_product
    return record


def _request_record(
    *, ac_id: str, level: str, behavior: Behavior, parent: ParentMeta, above: str,
    relates: list[str], created: str,
) -> dict[str, object]:
    """Build the record of a flow-less requirement: no flow, dataset or product-truth link."""
    record = _common_record(
        ac_id=ac_id, level=level, behavior=behavior, parent=parent, depends_on=[above],
        created=created, doc_links=[], reason="The requested requirement has an observable outcome.",
    )
    if relates:
        record["notes"] = "Repairs or overlaps: " + ", ".join(relates) + "."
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


def _roman(number: int) -> str:
    """Return the lowercase Roman numeral of a number from 1 to 20."""
    return "x" * (number // 10) + _UNITS[number % 10]


def _roman_value(text: str) -> int:
    """Return the value of a lowercase Roman numeral made of i, v and x."""
    total = 0
    for index, char in enumerate(text):
        value = _ROMAN_VALUES[char]
        following = _ROMAN_VALUES[text[index + 1]] if index + 1 < len(text) else 0
        total += -value if value < following else value
    return total


def _highest_below(children: dict[str, dict[str, Any]], l2_id: str) -> int:
    """Return the highest Roman suffix among the stored children of an L2, 0 without any."""
    highest = 0
    for ac_id in children:
        head, _, tail = ac_id.rpartition("-")
        if head == l2_id and tail and set(tail) <= set(_ROMAN_VALUES):
            highest = max(highest, _roman_value(tail))
    return highest


def open_l2_ids(detail: RequestDetail) -> set[str]:
    """Return the stored L2 children of the parent that are not done and may take a new child."""
    return {
        ac_id for ac_id, record in detail.children.items()
        if record.get("level") == "L2" and record.get("work_status") != "done"
        and ac_id.rpartition("-")[0] == detail.parent.id
    }


def _directly_below(under: str, parent: ParentMeta, new_l2: dict[str, str]) -> bool:
    """Say whether a place means the parent itself: empty, or its id unless an entry has that key."""
    return under == "" or (under == parent.id and under not in new_l2)


def render_request(entries: list[dict[str, Any]], detail: RequestDetail) -> list[Proposal]:
    """Turn the entries of a flow-less answer into new draft L2/L3 proposals.

    Ids are made here: a new L2 continues after the parent's last stored child, a new L3
    after the highest Roman suffix stored or already made below its L2. An entry placed under
    the parent's own id is meant directly below the parent, like one with an empty place.

    Args:
        entries: The checked answer entries (key, under, title, given, when, then, relates_to).
        detail: The parent, its stored children and the stored records the request names.

    Returns:
        list[Proposal]: One proposal per entry, in the order of the answer.

    Raises:
        OutputRejectedError: If the answer is empty, repeats a key, places an entry anywhere
            but under the parent or an open L2 of it, or names a record it was not supplied.
    """
    parent = detail.parent
    keys = [entry["key"] for entry in entries]
    if not entries or len(set(keys)) != len(keys):
        fail_output_rejected("Expected a nonempty answer with unique keys")
    supplied = {parent.id, *detail.children, *detail.named}
    open_l2 = open_l2_ids(detail)
    created = _today()
    counter = parent.last_child
    new_l2: dict[str, str] = {}
    highest: dict[str, int] = {}
    records: dict[str, dict[str, object]] = {}
    proposals: list[Proposal] = []
    for entry in entries:
        relates = list(dict.fromkeys(entry["relates_to"]))
        if any(item not in supplied for item in relates):
            fail_output_rejected(f"'{entry['key']}' names a requirement that was not supplied")
        under = entry["under"]
        if _directly_below(under, parent, new_l2):
            counter += 1
            above, level, ac_id = parent.id, "L2", f"{parent.id}-{counter}"
            new_l2[entry["key"]] = ac_id
        else:
            place = under if under in open_l2 else new_l2.get(under)
            if place is None:
                fail_output_rejected(f"'{entry['key']}' is placed below an unusable '{under}'")
            above = place
            number = highest.get(above, _highest_below(detail.children, above)) + 1
            if number > _MAX_SUFFIX:
                fail_output_rejected(f"Too many new requirements below {above}")
            highest[above] = number
            level, ac_id = "L3", f"{above}-{_roman(number)}"
        behavior = Behavior(entry["title"], {k: entry[k] for k in ("given", "when", "then")})
        record = _request_record(
            ac_id=ac_id, level=level, behavior=behavior, parent=parent, above=above,
            relates=relates, created=created,
        )
        records[ac_id] = record
        proposals.append(Proposal(f"{ac_id}.yaml", record))
        if level == "L3" and above in records:
            covered = records[above]["covered_by"]
            if isinstance(covered, list):
                covered.append(ac_id)
    return proposals


def check_request_links(records: dict[str, dict], detail: RequestDetail) -> None:
    """Check the staged records of a flow-less answer: places, links both ways, no flow link.

    Args:
        records: The staged records by id, as read back from their files.
        detail: The parent and its stored children.

    Raises:
        OutputRejectedError: If a record takes a stored id, sits anywhere but below the parent
            or an open L2, carries a flow or product-truth link, or its links disagree.
    """
    parent = detail.parent.id
    open_l2 = open_l2_ids(detail)
    if not records:
        fail_output_rejected("The proposed records are empty")
    for ac_id, record in records.items():
        level = record.get("level")
        above = ac_id.rpartition("-")[0]
        if level == "L2":
            placed = above == parent
        else:
            placed = above in open_l2 or records.get(above, {}).get("level") == "L2"
        children = {other for other, child in records.items() if child.get("depends_on") == [ac_id]}
        if (ac_id == parent or ac_id in detail.children or level not in ("L2", "L3") or not placed
                or record.get("depends_on") != [above] or "product_truth" in record
                or record.get("doc_links") != [] or set(record.get("covered_by", [])) != children):
            fail_output_rejected(f"Invalid parent or child links for {ac_id}")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder] New module, factored out of ba_scripted so the live
#   Claude provider (ba_claude) can publish the identical shape of proposals from a
#   different behavior source, without duplicating ID assignment or link rendering.
#   (#DK-700a-2-ii)
# - 2026-12-28 [python-coder]: Split the shared record fields out of _base_record and added
#   render_request / check_request_links for an assignment without a flow. (#DK-900d-1-ii)
# - 2026-12-31 [python-coder]: The parent's own id as the place means directly below it.
#   (#DK-900b-2-viii)
# ====================================================================
