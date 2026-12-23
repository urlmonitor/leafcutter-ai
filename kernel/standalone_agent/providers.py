"""
MODULE: kernel.standalone_agent.providers
GOAL: Route one admitted assignment to the explicitly selected provider and return one typed
    result — never silently falling back to the scripted backend on a live failure.
BUSINESS CONTEXT: DK-700a-2 runs the specialist through the one versioned contract and
    returns one typed result whose usage cost provenance is never 'unavailable' while a cost
    is known. DK-700a-2-i completes from supplied context alone (no live model call, no
    credentials) and never reports the offline pass as live-provider proof. DK-700a-2-ii
    completes a live Claude Code run under that same contract, recorded as a separate,
    explicitly labelled case; each provider is checked independently, so a missing Codex
    adapter is named without ever probing the Claude CLI, and vice versa.
ARCHITECTURE: The scripted provider calls kernel.standalone_agent.ba.scripted deterministically
    (no network, no subprocess). The 'claude' provider calls kernel.standalone_agent.ba.claude,
    which reaches the native Claude Code CLI through kernel.standalone_agent.ba.claude_host. Any
    other provider name raises ProviderUnavailableError naming itself.
"""

from __future__ import annotations

from time import perf_counter

from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import ResultStatus
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.ba.claude import LiveContext, author
from kernel.standalone_agent.ba.claude_host import evidence_label
from kernel.standalone_agent.ba.records import Proposal
from kernel.standalone_agent.ba.scripted import build_proposals
from kernel.standalone_agent.errors import fail_provider_unavailable
from kernel.standalone_agent.flow_resolution import FlowContext
from kernel.standalone_agent.parent_lookup import ParentMeta

BA_OUTPUT = "standalone-ba-output@1"


def _dispatch(
    provider: str, nodes: list[str], flow_ctx: FlowContext, parent: ParentMeta,
    mock_data: str, context: LiveContext,
) -> tuple[list[Proposal], Usage]:
    """Run exactly the named provider; no other name reaches a host or subprocess call."""
    if provider == "claude":
        return author(context, flow_ctx, parent)
    if provider == "scripted":
        started = perf_counter()
        proposals = build_proposals(nodes, flow_ctx, parent, mock_data)
        usage = Usage(
            provider="native", model_id="scripted-offline", input_tokens=0, output_tokens=0,
            duration_ms=round((perf_counter() - started) * 1000), cost_usd=0.0,
            cost_provenance="reported", calls=0,
        )
        return proposals, usage
    fail_provider_unavailable(
        f"Provider '{provider}' is unavailable: no authorized host session could be "
        "started. No adapter is installed for this provider in this build."
    )


def run_provider(
    provider: str, invocation: CapabilityInvocation, nodes: list[str],
    flow_ctx: FlowContext, parent: ParentMeta, mock_data: str, context: LiveContext,
) -> tuple[CapabilityResult, list[Proposal]]:
    """Run the named provider and return its typed result plus the proposals it produced.

    Args:
        provider: The --provider selection ('scripted', 'claude' or 'codex').
        invocation: The validated CapabilityInvocation this result answers.
        nodes: The assignment's requested node ids, in the order supplied.
        flow_ctx: The resolved flow context.
        parent: The parent AC's identity.
        mock_data: The assignment's mock_data id.
        context: The admitted goal, raw installed role text and remaining budgets — read
            only by the 'claude' provider.

    Returns:
        tuple[CapabilityResult, list[Proposal]]: The completed result and the actual proposed
            files it names, for the runner to validate and write.

    Raises:
        ProviderUnavailableError: If `provider` is not one this build actually runs, or the
            selected live host is unavailable or fails.
    """
    proposals, usage = _dispatch(provider, nodes, flow_ctx, parent, mock_data, context)
    result = CapabilityResult(
        invocation_id=invocation.id,
        work_item_id=invocation.work_item_id,
        status=ResultStatus.COMPLETED,
        output_schema_id=BA_OUTPUT,
        output_payload={"files": [proposal.filename for proposal in proposals]},
        usage=[usage],
        diagnostics={
            "provider": provider,
            "source_flow": flow_ctx.flow_id,
            "source_nodes": ",".join(nodes),
            "source_parent": parent.id,
            "source_catalog": mock_data,
            "attempt": invocation.attempt,
            "input_fingerprint": invocation.input_fingerprint,
            "capability_version": invocation.capability_version,
            "note": evidence_label() if provider == "claude" else "offline stand-in",
        },
    )
    return result, proposals


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: Added the 'claude' dispatch branch
#   (kernel.standalone_agent.ba.claude.author) alongside the existing
#   scripted branch; every other provider name — including 'codex' —
#   still raises ProviderUnavailableError naming itself, without ever
#   calling the Claude host boundary. (#DK-700a-2-ii)
# - 2026-12-23 11:51 [python-coder]: The claude note comes from
#   claude_host.evidence_label(), so a declared recorded transport is labelled
#   recorded-boundary evidence, not live. (#DK-700d-3-ii)
# ====================================================================
