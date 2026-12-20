"""
MODULE: kernel.standalone_agent.providers
GOAL: Run the one supported offline scripted provider end to end, or refuse a live provider
    this slice does not implement — never silently falling back to the scripted backend.
BUSINESS CONTEXT: DK-700a-2 runs the specialist through the one versioned contract and
    returns one typed result whose usage cost provenance is never 'unavailable' while a cost
    is known; DK-700a-2-i completes from supplied context alone, with no live model call and
    no credentials, and never reports the offline pass as live-provider proof.
ARCHITECTURE: The scripted provider calls kernel.standalone_agent.ba_scripted deterministically
    (no network, no subprocess); a live provider name raises ProviderUnavailableError, since
    this build ships no LangGraph service, context preparation, retrieval or live adapter.
"""

from __future__ import annotations

from time import perf_counter

from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import ResultStatus
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.ba_scripted import Proposal, build_proposals
from kernel.standalone_agent.errors import fail_provider_unavailable
from kernel.standalone_agent.flow_resolution import FlowContext
from kernel.standalone_agent.parent_lookup import ParentMeta

#: Providers this build actually runs; every other name is refused (never a silent fallback).
SUPPORTED_PROVIDERS = ("scripted",)

BA_OUTPUT = "standalone-ba-output@1"


def run_provider(
    provider: str, invocation: CapabilityInvocation, nodes: list[str],
    flow_ctx: FlowContext, parent: ParentMeta, mock_data: str,
) -> tuple[CapabilityResult, list[Proposal]]:
    """Run the named provider and return its typed result plus the proposals it produced.

    Args:
        provider: The --provider selection ('scripted', 'claude' or 'codex').
        invocation: The validated CapabilityInvocation this result answers.
        nodes: The assignment's requested node ids, in the order supplied.
        flow_ctx: The resolved flow context.
        parent: The parent AC's identity.
        mock_data: The assignment's mock_data id.

    Returns:
        tuple[CapabilityResult, list[Proposal]]: The completed result and the actual proposed
            files it names, for the runner to validate and write.

    Raises:
        ProviderUnavailableError: If `provider` is not the offline scripted backend.
    """
    if provider not in SUPPORTED_PROVIDERS:
        fail_provider_unavailable(
            f"Provider '{provider}' is unavailable: no authorized host session could be "
            "started. No live model adapter is implemented in this offline slice."
        )
    return _run_scripted(invocation, nodes, flow_ctx, parent, mock_data)


def _run_scripted(
    invocation: CapabilityInvocation, nodes: list[str], flow_ctx: FlowContext,
    parent: ParentMeta, mock_data: str,
) -> tuple[CapabilityResult, list[Proposal]]:
    """Complete the invocation from the supplied context alone, via the scripted backend."""
    started = perf_counter()
    proposals = build_proposals(nodes, flow_ctx, parent, mock_data)
    usage = Usage(
        provider="native",
        model_id="scripted-offline",
        input_tokens=0,
        output_tokens=0,
        duration_ms=round((perf_counter() - started) * 1000),
        cost_usd=0.0,
        cost_provenance="reported",
        calls=0,
    )
    result = CapabilityResult(
        invocation_id=invocation.id,
        work_item_id=invocation.work_item_id,
        status=ResultStatus.COMPLETED,
        output_schema_id=BA_OUTPUT,
        output_payload={"files": [proposal.filename for proposal in proposals]},
        usage=[usage],
        diagnostics={
            "provider": "scripted",
            "source_flow": flow_ctx.flow_id,
            "source_nodes": ",".join(nodes),
            "source_parent": parent.id,
            "source_catalog": mock_data,
            "attempt": invocation.attempt,
            "input_fingerprint": invocation.input_fingerprint,
            "capability_version": invocation.capability_version,
            "note": "offline stand-in; never reported as live-provider proof",
        },
    )
    return result, proposals
