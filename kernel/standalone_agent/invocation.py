"""
MODULE: kernel.standalone_agent.invocation
GOAL: Build exactly one validated kernel.contracts.work.CapabilityInvocation from a curated
    assignment, with no scheduler, routing, split, interaction or planning step implied.
BUSINESS CONTEXT: DK-700a-1 accepts the assignment as exactly one validated request carrying
    its input payload schema, versions and input fingerprint; attempt is always 1 and there is
    no continuation or child outcome, since this slice never resumes or splits a run.
ARCHITECTURE: Wraps kernel.contracts.base.new_id and kernel.contracts.work.CapabilityInvocation;
    the caller supplies only the already-validated ba_input payload (parent/flow/nodes/mock_data).
"""

from __future__ import annotations

from kernel.contracts.base import canonical_json, new_id, sha256_hex
from kernel.contracts.work import CapabilityInvocation

CAPABILITY_ID = "ba.decompose-l1"
BA_INPUT = "standalone-ba-input@1"


def build_invocation(ba_input: dict[str, object]) -> CapabilityInvocation:
    """Build the one validated CapabilityInvocation for this run.

    Args:
        ba_input: The specialist's own payload (parent, flow, nodes, mock_data) — already
            validated against the installed ba-input schema, with no runner_control fields
            mixed in.

    Returns:
        CapabilityInvocation: attempt 1, no continuation, no child outcomes.
    """
    version = "1.0.0"
    fingerprint = "sha256:" + sha256_hex(canonical_json(ba_input))
    return CapabilityInvocation(
        id=new_id("inv"),
        work_item_id=new_id("work"),
        capability_id=CAPABILITY_ID,
        capability_version=version,
        input_payload_schema=BA_INPUT,
        input_payload=ba_input,
        input_fingerprint=fingerprint,
        versions={"input_schema": BA_INPUT, "capability": version},
        attempt=1,
    )
