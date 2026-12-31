"""
MODULE: kernel.standalone_agent.families.ba_family
GOAL: The business-analyst family's own admission, provider inputs and publication.
BUSINESS CONTEXT: DK-700a-1 through DK-700a-4. The behaviour is the one the runner held before
    further role families existed. DK-900d-1-ii adds the assignment without a flow, which is
    answered from the request, its parent and the parent's stored children.
ARCHITECTURE: Called only by kernel.standalone_agent.runner. Publication goes through
    kernel.standalone_agent.output.write_batch, looked up at call time. A flow-less run keeps its
    RequestDetail where a flow run keeps its flow context.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any, cast

from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent import output, schemas
from kernel.standalone_agent.ba.records import check_request_links
from kernel.standalone_agent.families.admitted import AdmittedRun, Assignment, BaDetail, Candidate
from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.flow_resolution import FlowContext, load_flow, resolve_nodes
from kernel.standalone_agent.invocation import BaInput, build_invocation
from kernel.standalone_agent.mock_data import resolve_mock_data
from kernel.standalone_agent.parent_lookup import RequestDetail, load_parent_meta, load_request
from kernel.standalone_agent.families.profiles import RoleProfile
from kernel.standalone_agent.read_budget import ReadLedger

#: Installed schemas this family needs beyond its output and the receipt.
EXTRA_SCHEMAS = ("ac-store",)


def _build_ba_input(assignment: Assignment, install_root: Path) -> BaInput:
    """Project the outer assignment onto the specialist's own payload and validate it."""
    data = cast(BaInput, assignment)
    if "flow" not in data:
        ba_input = BaInput(parent=data["parent"])
    else:
        ba_input = BaInput(parent=data["parent"], flow=data["flow"],
                           nodes=data["nodes"], mock_data=data["mock_data"])
    schemas.validate_against(install_root, "ba-input", ba_input)
    return ba_input


def _check_scenarios(flow_ctx: FlowContext) -> None:
    """Require the scripted provider's source scenario for each step and branch."""
    for node in flow_ctx.nodes.values():
        if not node.scenario or not all(isinstance(node.scenario.get(key), str)
                                        for key in ("given", "when", "then")):
            fail_admission(f"Missing acceptance scenario for {node.node_id}")
        if node.kind == "branch" and node.from_node not in flow_ctx.nodes:
            fail_admission(f"Missing source step for {node.node_id}")


def _admit_flow(
    request: Assignment, install_root: Path, workspace: Path,
) -> tuple[BaDetail, CapabilityInvocation, dict[str, Any]]:
    """Admit an assignment that names a flow, its nodes and its mock data."""
    read_roots = list(request["role_policy"]["read_roots"])
    ba_input = _build_ba_input(request, install_root)
    ledger = ReadLedger(limit=int(request["limits"]["reads"]))

    flow_doc = load_flow(workspace, ba_input["flow"], read_roots, ledger)
    if flow_doc.get("mock_data_ref") != ba_input["mock_data"]:
        fail_admission("The catalog reference does not match the selected flow")
    try:
        flow_ctx = resolve_nodes(flow_doc, ba_input["flow"], list(ba_input["nodes"]))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        fail_admission(f"Invalid flow nodes: {exc}")
    _check_scenarios(flow_ctx)
    mock_data_doc = resolve_mock_data(workspace, ba_input["mock_data"], read_roots, ledger)
    parent_meta = load_parent_meta(workspace, ba_input["parent"], read_roots, ledger)
    return BaDetail(ba_input, flow_ctx, parent_meta), build_invocation(ba_input), mock_data_doc


def _admit_request(
    request: Assignment, install_root: Path, workspace: Path,
) -> tuple[BaDetail, CapabilityInvocation, dict[str, Any]]:
    """Admit an assignment without a flow: the parent, its stored children and named records."""
    read_roots = list(request["role_policy"]["read_roots"])
    ba_input = _build_ba_input(request, install_root)
    ledger = ReadLedger(limit=int(request["limits"]["reads"]))
    goal = str(cast(dict, request).get("goal", ""))
    detail = load_request(workspace, ba_input["parent"], goal, read_roots, ledger)
    return BaDetail(ba_input, detail, detail.parent), build_invocation(ba_input), {}


def admit(
    request: Assignment, profile: RoleProfile, *, workspace: Path, install_root: Path,
    output_target: Path,
) -> tuple[BaDetail, CapabilityInvocation, dict[str, Any]]:
    """Resolve what the assignment names: a flow with its catalog, or only a parent.

    Args:
        request: The schema-validated outer assignment.
        profile: The business-analyst profile.
        workspace: The resolved consumer workspace.
        install_root: The resolved install root.
        output_target: The resolved output directory (unused by this family).

    Returns:
        tuple: The family detail, the one invocation and the referenced catalog document
            (empty without a flow).

    Raises:
        AdmissionError: If a source is missing, outside the read area or over budget, or only
            some of flow, nodes and mock data are named.
    """
    named = [key for key in schemas.FLOW_FIELDS if key in request]
    if not named:
        return _admit_request(request, install_root, workspace)
    if len(named) != len(schemas.FLOW_FIELDS):
        fail_admission("Name all of flow, nodes and mock_data, or none of them")
    return _admit_flow(request, install_root, workspace)


def provider_inputs(admitted: AdmittedRun) -> tuple[Any, ...]:
    """Return the business-analyst arguments of run_provider."""
    if isinstance(admitted.flow_ctx, RequestDetail):
        return (admitted.flow_ctx, admitted.live_context)
    return (list(admitted.ba_input["nodes"]), admitted.flow_ctx, admitted.parent_meta,
            admitted.ba_input["mock_data"], admitted.live_context)


def check(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """No check before publication: write_batch validates the staged files and their links."""


def publish(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Publish the validated criteria batch atomically."""
    if isinstance(admitted.flow_ctx, RequestDetail):
        output.write_batch(
            admitted.output_target, candidate.proposals, result_files,
            admitted.schemas["ac-store"],
            link_check=partial(check_request_links, detail=admitted.flow_ctx),
        )
        return
    output.write_batch(
        admitted.output_target, candidate.proposals, result_files, admitted.schemas["ac-store"],
        parent=admitted.parent_meta.id, flow=admitted.flow_ctx, catalog=admitted.ba_input["mock_data"],
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:04 [python-coder]: Moved from kernel.standalone_agent.runner unchanged, as the
#   first of the role families. (#DK-700a-5-xi)
# - 2026-12-28 [python-coder]: admit, provider_inputs and publish take the flow-less way when
#   the assignment names none of flow, nodes and mock data; a partial naming is refused.
#   (#DK-900d-1-ii)
# ====================================================================
