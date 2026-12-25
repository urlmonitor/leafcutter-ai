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
    other provider name raises ProviderUnavailableError naming itself. Each role family has one
    author function (business analyst above; build roles in
    kernel.standalone_agent.families.build_authors), selected by the invocation's capability.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import math
from time import perf_counter
from typing import Any

from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import ResultStatus
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.ba.claude import LiveContext, author
from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.planning import authors as planning_authors
from kernel.standalone_agent.ba.claude_host import evidence_label
from kernel.standalone_agent.ba.scripted import build_proposals
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.planning.case import PlanningCase
from kernel.standalone_agent.errors import fail_provider_unavailable
from kernel.standalone_agent.flow_resolution import FlowContext
from kernel.standalone_agent.parent_lookup import ParentMeta
from kernel.standalone_agent.families.profiles import RoleProfile, by_capability

_PROVIDERS = ("scripted", "claude")
#: An author's answer: output payload, proposed files, usage and source diagnostics.
Authored = tuple[dict[str, Any], list[Any], Usage, dict[str, str]]


def _unavailable(provider: str) -> None:
    """Refuse a provider this build has no adapter for, before anything starts."""
    if provider not in _PROVIDERS:
        fail_provider_unavailable(
            f"Provider '{provider}' is unavailable: no authorized host session could be "
            "started. No adapter is installed for this provider in this build."
        )


_RECORDED_COUNT: ContextVar[int | None] = ContextVar("recorded_context_count", default=None)


@contextmanager
def recorded_context_count(tokens: int) -> Iterator[None]:
    """Give the scripted provider a recorded pre-call count for the duration of a block.

    Args:
        tokens: What count_context answers for 'scripted' inside the block.

    Yields:
        None: Other providers are not affected.
    """
    token = _RECORDED_COUNT.set(tokens)
    try:
        yield
    finally:
        _RECORDED_COUNT.reset(token)


def count_context(provider: str, context: str, *, overhead_tokens: int) -> tuple[int, str]:
    """Count a model step's starting context before the provider is called.

    No adapter has an exact count before the call. The answer is the scripted provider's
    recorded count, else ceil(UTF-8 bytes of `context` / 4) plus `overhead_tokens`. The
    estimate sees `context` only: the role instructions, the output schema, the other
    assignment fields and the files the role reads itself are covered by the configured
    overhead at best, and are not measured.

    Args:
        provider: The --provider selection.
        context: The assembled starting context.
        overhead_tokens: The configured per-provider overhead added to the estimate.

    Returns:
        tuple[int, str]: The token count and its provenance, 'recorded' or 'estimated'.

    Raises:
        ProviderUnavailableError: If `provider` is not one this build actually runs.
    """
    _unavailable(provider)
    recorded = _RECORDED_COUNT.get()
    if provider == "scripted" and recorded is not None:
        return recorded, "recorded"
    return math.ceil(len(context.encode("utf-8")) / 4) + overhead_tokens, "estimated"


def _ba(
    profile: RoleProfile, provider: str, nodes: list[str], flow_ctx: FlowContext,
    parent: ParentMeta, mock_data: str, context: LiveContext,
) -> Authored:
    """Run the business analyst's author and name the proposals it produced."""
    if provider == "claude":
        proposals, usage = author(context, flow_ctx, parent)
    else:
        started = perf_counter()
        proposals = build_proposals(nodes, flow_ctx, parent, mock_data)
        usage = Usage(
            provider="native", model_id="scripted-offline", input_tokens=0, output_tokens=0,
            duration_ms=round((perf_counter() - started) * 1000), cost_usd=0.0,
            cost_provenance="reported", calls=0,
        )
    source = {
        "source_flow": flow_ctx.flow_id, "source_nodes": ",".join(nodes),
        "source_parent": parent.id, "source_catalog": mock_data,
    }
    payload = {profile.files_key: [proposal.filename for proposal in proposals]}
    return payload, proposals, usage, source


def _build(
    profile: RoleProfile, provider: str, case: BuildCase, context: LiveContext,
    output_schema: dict[str, Any],
) -> Authored:
    """Run a build specialist's author."""
    if provider == "claude":
        payload, files, usage = build_authors.live(profile, case, context, output_schema)
    else:
        payload, files, usage = build_authors.scripted(profile, case)
    return payload, files, usage, {"source_ac": case.ac, "source_hash": case.source_hash}


def _planning(
    profile: RoleProfile, provider: str, case: PlanningCase, context: LiveContext,
    output_schema: dict[str, Any],
) -> Authored:
    """Run a planning specialist's author."""
    if provider == "claude":
        payload, files, usage = planning_authors.live(profile, case, context, output_schema)
    else:
        payload, files, usage = planning_authors.scripted(profile, case)
    return payload, files, usage, {"source_hash": case.source_hash}


#: One author per role family. A new family is one function and one entry.
_FAMILIES: dict[str, Callable[..., Authored]] = {
    "ba": _ba, "build": _build, "planning": _planning,
}


def run_provider(
    provider: str, invocation: CapabilityInvocation, *inputs: Any,
) -> tuple[CapabilityResult, list[Any]]:
    """Run the named provider and return its typed result plus the proposals it produced.

    Args:
        provider: The --provider selection ('scripted', 'claude' or 'codex').
        invocation: The validated CapabilityInvocation this result answers; its capability
            selects the role family.
        inputs: That family's admitted inputs. Business analyst: nodes, flow_ctx, parent,
            mock_data, context. Build and planning roles: case, context, output_schema.

    Returns:
        tuple[CapabilityResult, list[Any]]: The completed result and the actual proposed
            files it names, for the runner to validate and write.

    Raises:
        ProviderUnavailableError: If `provider` is not one this build actually runs, or the
            selected live host is unavailable or fails.
    """
    _unavailable(provider)
    profile = by_capability(invocation.capability_id)
    payload, proposals, usage, source = _FAMILIES[profile.family](profile, provider, *inputs)
    result = CapabilityResult(
        invocation_id=invocation.id,
        work_item_id=invocation.work_item_id,
        status=ResultStatus.COMPLETED,
        output_schema_id=profile.schema_id(profile.output_schema),
        output_payload=payload,
        usage=[usage],
        diagnostics={
            "provider": provider,
            **source,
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
# - 2026-12-24 23:00 [python-coder]: count_context, the pre-call count of a model step's
#   starting context. (#DK-900b-2)
# - 2026-12-21 [python-coder]: Added the 'claude' dispatch branch
#   (kernel.standalone_agent.ba.claude.author) alongside the existing
#   scripted branch; every other provider name — including 'codex' —
#   still raises ProviderUnavailableError naming itself, without ever
#   calling the Claude host boundary. (#DK-700a-2-ii)
# - 2026-12-23 11:51 [python-coder]: The claude note comes from
#   claude_host.evidence_label(), so a declared recorded transport is labelled
#   recorded-boundary evidence, not live. (#DK-700d-3-ii)
# - 2026-12-24 21:00 [python-coder]: The planning family's author. (#DK-700a-5-x)
# - 2026-12-24 12:04 [python-coder]: Authors are selected by role family from the invocation's
#   capability; test-writer and python-coder run here too. (#DK-700a-5-xi)
# ====================================================================
