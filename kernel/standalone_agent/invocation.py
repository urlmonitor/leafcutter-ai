"""
MODULE: kernel.standalone_agent.invocation
GOAL: Build exactly one validated kernel.contracts.work.CapabilityInvocation from a curated
    assignment, with no scheduler, routing, split, interaction or planning step implied.
BUSINESS CONTEXT: DK-700a-1 accepts the assignment as exactly one validated request carrying
    its input payload schema, versions and input fingerprint; attempt is always 1 and there is
    no continuation or child outcome, since this slice never resumes or splits a run.
ARCHITECTURE: Wraps kernel.contracts.base.new_id and kernel.contracts.work.CapabilityInvocation;
    callers supply only an already-validated payload; new_invocation() serves every role family and
    build_invocation() is the business analyst's projection onto it.
"""

from __future__ import annotations

from typing import TypedDict

from kernel.contracts.base import canonical_json, new_id, sha256_hex
from kernel.contracts.verbatim import VerbatimJson
from kernel.contracts.work import CapabilityInvocation

CAPABILITY_ID = "ba.decompose-l1"
BA_INPUT = "standalone-ba-input@1"


class BaInput(TypedDict):
    """The four fields validated by standalone-ba-input.schema.json."""

    parent: str
    flow: str
    nodes: list[str]
    mock_data: str


def new_invocation(
    capability_id: str, input_schema: str, payload: dict[str, VerbatimJson],
) -> CapabilityInvocation:
    """Build one first-attempt invocation of any capability over an already-validated payload."""
    version = "1.0.0"
    return CapabilityInvocation(
        id=new_id("inv"),
        work_item_id=new_id("work"),
        capability_id=capability_id,
        capability_version=version,
        input_payload_schema=input_schema,
        input_payload=payload,
        input_fingerprint="sha256:" + sha256_hex(canonical_json(payload)),
        versions={"input_schema": input_schema, "capability": version},
        attempt=1,
    )


def build_invocation(ba_input: BaInput) -> CapabilityInvocation:
    """Build the one validated CapabilityInvocation for this run.

    Args:
        ba_input: The specialist's own payload (parent, flow, nodes, mock_data) — already
            validated against the installed ba-input schema, with no runner_control fields
            mixed in.

    Returns:
        CapabilityInvocation: attempt 1, no continuation, no child outcomes.
    """
    payload: dict[str, VerbatimJson] = {
        "parent": ba_input["parent"], "flow": ba_input["flow"],
        "nodes": [*ba_input["nodes"]], "mock_data": ba_input["mock_data"],
    }
    return new_invocation(CAPABILITY_ID, BA_INPUT, payload)
