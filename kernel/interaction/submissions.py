"""
MODULE: kernel.interaction.submissions
GOAL: The scheduler's adapter of the submission check: describe the pending packet of the graph
    state to `kernel.interaction.core` and apply the owning host operation's checks.
BUSINESS CONTEXT: A submission is the only way outside content enters a waiting run, so it must
    name the interaction the kernel issued and the revision it was issued at, come from the right
    kind of actor, and pass schema and reference checks. A generative host result can therefore
    never answer a human question, approve, or grant permissions.
ARCHITECTURE: `check_submission` is a pure function over the graph state values and the raw
    resume value; the scheduler node and the submission service both call it, so they can never
    disagree. The rules and their order live in `core.check_answer`; the host-contract check stays
    here because it imports the capabilities, which the core must not.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kernel.capabilities.host.registry import host_operation
from kernel.contracts import ActorKind, HostWorkRequest, HumanQuestion, WorkItemStatus
from kernel.interaction.core import (
    RejectionCode,
    RunFacts,
    Verdict,
    WaitingPoint,
    check_answer,
    reject,
    submission_hash,
)

__all__ = ["RejectionCode", "Verdict", "check_submission", "pending_packet", "reject",
           "submission_hash"]

_DEAD_STATUSES = frozenset({WorkItemStatus.CANCELLED, WorkItemStatus.FAILED,
                            WorkItemStatus.BLOCKED})


def pending_packet(state: Mapping[str, Any]) -> HostWorkRequest | HumanQuestion | None:
    """Return the packet at the head of the interaction queue, or None if nothing is pending."""
    queue = state.get("interaction_queue") or []
    return state.get("interactions", {}).get(queue[0]) if queue else None


def _waiting_point(state: Mapping[str, Any]) -> WaitingPoint | None:
    """Describe the pending packet as the core's waiting point (the kernel has no gates)."""
    packet = pending_packet(state)
    if packet is None:
        return None
    revision = state.get("state_revision", 0)
    if isinstance(packet, HumanQuestion):
        return WaitingPoint(
            packet.id, None, choices=tuple(packet.choices), state_revision=revision,
            free_text_allowed=packet.free_text_allowed,
            structured_allowed=packet.structured_allowed,
            subject_ids=tuple(packet.subject_ids))
    return WaitingPoint(packet.id, None, state_revision=revision,
                        required_actor_kind=ActorKind.HOST.value,
                        response_schema_id=packet.output_schema_id)


def _run_facts(state: Mapping[str, Any]) -> RunFacts:
    """Return the ids the graph state knows and which interactions are dead."""
    interactions = state.get("interactions", {})
    items = state.get("work_items", {})
    dead = {key for key, packet in interactions.items()
            if (item := items.get(packet.work_item_id)) is not None
            and item.status in _DEAD_STATUSES}
    return RunFacts(state.get("run_id"), issued=frozenset(interactions), dead=frozenset(dead),
                    evidence_ids=frozenset(state.get("evidence", {})),
                    finding_ids=frozenset(state.get("findings", {})))


def _host_contract_problem(packet: HostWorkRequest | HumanQuestion | None, payload: Any,
                           state: Mapping[str, Any]) -> list[str]:
    """Apply the owning operation's pure checks to the actual pending invocation."""
    if not isinstance(packet, HostWorkRequest):
        return []
    invocation = state.get("invocations", {}).get(packet.invocation_id)
    if invocation is None:
        return []
    operation = host_operation(invocation.capability_id)
    if operation is None:
        return []
    return operation.submission_violations(invocation.input_payload, payload)


def check_submission(raw: object, state: Mapping[str, Any]) -> Verdict:
    """Check a raw submission against the pending interaction of the run state.

    Person channels are not enforced for the kernel's runs (DK-900f-5 delivery constraint).

    Args:
        raw: The resume value as received (parsed JSON, never trusted).
        state: The graph state values (`interaction_queue`, `interactions`, `state_revision`,
            `evidence`, `work_items`, `run_id`).

    Returns:
        Verdict: Accepted with the parsed submission, or rejected with one stable code.
    """
    packet = pending_packet(state)
    return check_answer(
        raw, _waiting_point(state), _run_facts(state),
        payload_check=lambda payload: _host_contract_problem(packet, payload, state))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-10-01 [python-coder]: A submission's SemanticContext leaves kernel_built False, so the
#   host-only named_options refusal still applies here and nowhere else. (#KernelNamedOptionsBlocked)
# - 2026-10-02 [python-coder]: mypy: the human-only fields are read after narrowing the packet to HumanQuestion. (#KernelBootstrapV0/GROUND)
# - 2026-09-30 23:45 [python-coder]: Schema mismatch is `wrong_kind` and actor-kind mismatch is
#   `actor_mismatch`; the schema is checked first, so a host sending findings to a human question
#   is wrong_kind and a host sending human_answer.v1 is actor_mismatch. The prompt's code list
#   replaces design part 5's stale_submission/kind_mismatch/conflicting_duplicate/run_cancelled.
#   (#KernelBootstrapV0/P6)
# - 2026-09-30 23:45 [python-coder]: The contract validator would turn a human actor on a host
#   schema into one generic schema error, so routing checks read the raw fields first to give the
#   precise code. (#KernelBootstrapV0/P6)
# ====================================================================
# - 2026-12-24 12:15 [python-coder]: The check moved to `core`; this is the adapter. (#DK-900f-5/core)
# - 2026-10-03 00:00 [python-coder]: Add typed host-needs support without activating production retrieval. (#TICKETLESS reason=user-requested-isolated-host-experiment)
