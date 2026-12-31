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
    adapter is named without ever probing the Claude CLI, and vice versa. DK-900d-1-ii runs
    the business analyst without a flow as well.
ARCHITECTURE: The scripted provider calls kernel.standalone_agent.ba.scripted deterministically
    (no network, no subprocess). The 'claude' provider calls kernel.standalone_agent.ba.claude,
    which reaches the native Claude Code CLI through kernel.standalone_agent.ba.claude_host. Any
    other provider name raises ProviderUnavailableError naming itself. Each role family has one
    author function (business analyst above; build roles in
    kernel.standalone_agent.families.build_authors), selected by the invocation's capability.
    A caller's allowance is checked here, on the complete prompt a live call would send
    (frame, role instructions, evidence), for every provider and before any author runs. A
    planning stage may say what to leave out of an oversized prompt; it names what it left. A
    page author's linked files are left out in the same way, largest first (BO-3500e-3).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
import math
from time import perf_counter
from typing import Any

from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import ResultStatus
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.ba.claude import LiveContext, author, author_request, request_prompt
from kernel.standalone_agent.ba.claude import prompt as ba_prompt
from kernel.standalone_agent.families import build_authors, build_pages
from kernel.standalone_agent.families.planning import authors as planning_authors
from kernel.standalone_agent.ba.claude_host import compose_instructions, evidence_label
from kernel.standalone_agent.ba.scripted import build_proposals, build_request_proposals
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.planning.case import PlanningCase
from kernel.standalone_agent.errors import ContextAllowanceExceeded, fail_provider_unavailable
from kernel.standalone_agent.flow_resolution import FlowContext
from kernel.standalone_agent.parent_lookup import ParentMeta, RequestDetail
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


@dataclass(frozen=True)
class Allowance:
    """A caller's limit on the starting context of one provider call."""

    allowance_tokens: int
    overhead_tokens: int
    """What the provider's host adds to the prompt, which cannot be measured here."""


def count_context(provider: str, context: str, *, overhead_tokens: int) -> tuple[int, str]:
    """Count a starting context before the provider is called.

    No adapter has an exact count before the call. The answer is the scripted provider's
    recorded count, else an estimate from the UTF-8 bytes of `context` plus
    `overhead_tokens`: bytes / 2 for 'claude', which must not undercount, and bytes / 4 for
    'scripted'.

    Args:
        provider: The --provider selection.
        context: Every text the caller puts into the call.
        overhead_tokens: The configured per-provider overhead added to the estimate.

    Returns:
        tuple[int, str]: The token count and its provenance: 'recorded', 'estimated'
            (bytes / 4) or, for 'claude', 'estimated' with its rule.

    Raises:
        ProviderUnavailableError: If `provider` is not one this build actually runs.
    """
    _unavailable(provider)
    recorded = _RECORDED_COUNT.get()
    if provider == "scripted" and recorded is not None:
        return recorded, "recorded"
    size = len(context.encode("utf-8"))
    if provider == "claude":
        rule = f"estimated (bytes/2 + {overhead_tokens} overhead)"
        return math.ceil(size / 2) + overhead_tokens, rule
    return math.ceil(size / 4) + overhead_tokens, "estimated"


def check_allowance(provider: str, text: str, allowance: Allowance) -> tuple[int, str]:
    """Count `text` and refuse it when it is over the allowance.

    Args:
        provider: The --provider selection.
        text: The complete prompt.
        allowance: The caller's limit and the provider host's overhead.

    Returns:
        tuple[int, str]: The token count and its provenance.

    Raises:
        ContextAllowanceExceeded: If the count is over the allowance.
        ProviderUnavailableError: If `provider` is not one this build actually runs.
    """
    measured, provenance = count_context(provider, text, overhead_tokens=allowance.overhead_tokens)
    if measured > allowance.allowance_tokens:
        raise ContextAllowanceExceeded(measured, allowance.allowance_tokens, provenance)
    return measured, provenance


def _prompt_text(profile: RoleProfile, inputs: tuple[Any, ...]) -> str:
    """The system prompt and evidence a live call with these inputs would send."""
    if profile.family == "ba" and len(inputs) == 2:
        detail, context = inputs
        frame, evidence = request_prompt(context, detail)
    elif profile.family == "ba":
        _, flow_ctx, parent, _, context = inputs
        frame, evidence = ba_prompt(context, flow_ctx, parent)
    elif profile.family == "build":
        case, context, output_schema = inputs
        frame, evidence = build_authors.prompt(case, context, output_schema)
    else:
        case, context, output_schema = inputs
        frame, evidence = planning_authors.prompt(profile, case, context, output_schema)
    return compose_instructions(frame, context.role) + evidence


def _smaller(case: Any) -> Any:
    """The case with less in it, or None when nothing more may be left out."""
    if isinstance(case, BuildCase):
        return build_pages.without_largest(case)
    return case.shrink(case) if isinstance(case, PlanningCase) and case.shrink else None


def _fitted(
    provider: str, profile: RoleProfile, inputs: tuple[Any, ...], allowance: Allowance,
) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """Return inputs whose prompt fits the allowance, and what that prompt measures.

    Raises:
        ContextAllowanceExceeded: If the stage has nothing more it may leave out.
    """
    while True:
        try:
            tokens, provenance = check_allowance(
                provider, _prompt_text(profile, inputs), allowance)
        except ContextAllowanceExceeded:
            smaller = _smaller(inputs[0])
            if smaller is None:
                raise
            inputs = (smaller, *inputs[1:])
            continue
        return inputs, {"precall_tokens": tokens, "precall_provenance": provenance}


def _scripted_usage(started: float) -> Usage:
    """Name the usage of an offline answer, which costs nothing."""
    return Usage(
        provider="native", model_id="scripted-offline", input_tokens=0, output_tokens=0,
        duration_ms=round((perf_counter() - started) * 1000), cost_usd=0.0,
        cost_provenance="reported", calls=0,
    )


def _ba_flow(
    profile: RoleProfile, provider: str, nodes: list[str], flow_ctx: FlowContext,
    parent: ParentMeta, mock_data: str, context: LiveContext,
) -> Authored:
    """Run the business analyst's author for a flow and name the proposals it produced."""
    if provider == "claude":
        proposals, usage = author(context, flow_ctx, parent)
    else:
        started = perf_counter()
        proposals = build_proposals(nodes, flow_ctx, parent, mock_data)
        usage = _scripted_usage(started)
    source = {
        "source_flow": flow_ctx.flow_id, "source_nodes": ",".join(nodes),
        "source_parent": parent.id, "source_catalog": mock_data,
    }
    payload = {profile.files_key: [proposal.filename for proposal in proposals]}
    return payload, proposals, usage, source


def _ba_request(
    profile: RoleProfile, provider: str, detail: RequestDetail, context: LiveContext,
) -> Authored:
    """Run the business analyst's author for an assignment without a flow."""
    if provider == "claude":
        proposals, usage = author_request(context, detail)
    else:
        started = perf_counter()
        proposals = build_request_proposals(detail)
        usage = _scripted_usage(started)
    payload = {profile.files_key: [proposal.filename for proposal in proposals]}
    return payload, proposals, usage, {"source_parent": detail.parent.id}


def _ba(profile: RoleProfile, provider: str, *inputs: Any) -> Authored:
    """Run the business analyst's author, with or without a flow, by the inputs it was given."""
    if len(inputs) == 2:
        return _ba_request(profile, provider, *inputs)
    return _ba_flow(profile, provider, *inputs)


def _build(
    profile: RoleProfile, provider: str, case: BuildCase, context: LiveContext,
    output_schema: dict[str, Any],
) -> Authored:
    """Run a build specialist's author."""
    if provider == "claude":
        payload, files, usage = build_authors.live(profile, case, context, output_schema)
    else:
        payload, files, usage = build_authors.scripted(profile, case)
    source = {"source_ac": case.ac, "source_hash": case.source_hash}
    if case.left_out_files:
        source["left_out_files"] = json.dumps(case.left_out_files)  # a diagnostic is one value
    return payload, files, usage, source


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
    allowance: Allowance | None = None,
) -> tuple[CapabilityResult, list[Any]]:
    """Run the named provider and return its typed result plus the proposals it produced.

    Args:
        provider: The --provider selection ('scripted', 'claude' or 'codex').
        invocation: The validated CapabilityInvocation this result answers; its capability
            selects the role family.
        inputs: That family's admitted inputs. Business analyst with a flow: nodes, flow_ctx,
            parent, mock_data, context; without a flow: request detail, context. Build and
            planning roles: case, context, output_schema.
        allowance: The caller's limit on the complete prompt; None checks nothing.

    Returns:
        tuple[CapabilityResult, list[Any]]: The completed result and the actual proposed
            files it names, for the runner to validate and write.

    Raises:
        ProviderUnavailableError: If `provider` is not one this build actually runs, or the
            selected live host is unavailable or fails.
        ContextAllowanceExceeded: If the complete prompt is over `allowance`; no author ran.
    """
    _unavailable(provider)
    profile = by_capability(invocation.capability_id)
    measured: dict[str, Any] = {}
    if allowance is not None:
        inputs, measured = _fitted(provider, profile, inputs, allowance)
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
            **measured,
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
# - 2026-12-25 [python-coder]: An allowance is checked on the complete prompt before any author
#   runs; before, only the caller's own context was measured. (#DK-900b-2-i)
# - 2026-12-25 [python-coder]: A stage may shrink an oversized case before the call is
#   refused; the review leaves out full texts. (#DK-900b-2)
# - 2026-12-25 [python-coder]: claude counts bytes / 2: bytes / 4 put two real calls of 102,540
#   and 134,222 tokens at 65,138 and 69,322. (#DK-900b-2-i)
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
# - 2026-12-28 [python-coder]: The ba entry takes the inputs of an assignment without a flow too,
#   and its prompt is measured against the allowance. (#DK-900d-1-ii)
# - 2026-12-30 [python-coder]: A page author's linked files are left out until the prompt fits, and
#   the result names them. (#BO-3500e-3)
# ====================================================================
