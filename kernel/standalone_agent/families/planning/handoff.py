"""
MODULE: kernel.standalone_agent.families.planning.handoff
GOAL: Admit the upstream result handed to it-po or test-designer only when the store bears it
    out.
BUSINESS CONTEXT: DK-700a-5-x. What this proves: the named records are stored, at exactly the
    content handed over, in the state the upstream stage leaves them in (and, for the
    test-designer, that the supplied pre-pass report is what the pre-pass says now). It does
    not prove who called, or that any workflow ran: the caller of a standalone run is not
    authenticated, and anyone who can read the store can compute a matching handoff.
    Not supported in a standalone run, and refused by name: enriching an already approved
    record, splitting a record (it-po) and deciding a file finding (test-designer).
ARCHITECTURE: Called at admission, before any provider starts. Every refusal is an
    AdmissionError whose message names the handoff or the pre_pass report.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
import hashlib
from typing import Any

from kernel.standalone_agent import schemas
from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.families.planning import store, validators
from kernel.standalone_agent.families.planning.case import Gathering

_LEAF_LEVELS = ("L2", "L3")


def _as_the_ba_leaves_it(data: dict[str, Any]) -> bool:
    """A draft leaf record written by the business analyst."""
    return data.get("origin_agent") == "business-analyst" and data.get("readiness") == "draft"


def _as_the_it_po_leaves_it(data: dict[str, Any]) -> bool:
    """A reviewed leaf record with its builder and its test intent."""
    planned = bool(data.get("test_intent")) or data.get("test_required") is False
    return data.get("readiness") == "reviewed" and bool(data.get("assigned_agent")) and planned


#: The state each upstream stage leaves a record in.
_STATE: dict[str, Callable[[dict[str, Any]], bool]] = {
    "business-analyst": _as_the_ba_leaves_it,
    "it-po": _as_the_it_po_leaves_it,
}


def _stored(gathering: Gathering, entry: dict[str, str]) -> tuple[str, dict[str, Any]]:
    """The one stored record a handoff entry names, at the handed content and state."""
    ac_id = entry["id"]
    matches = store.record_files(gathering.sources.workspace, f"{ac_id}.yaml")
    if len(matches) != 1:
        fail_admission(f"The handoff names {ac_id}, stored {len(matches)} times (expected once)")
    text, data = store.record(gathering.sources, matches[0])
    if "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest() != entry["sha256"]:
        fail_admission(f"The handoff's content of {ac_id} is not what is stored")
    if data.get("level") not in _LEAF_LEVELS or data.get("status") != "active":
        fail_admission(f"The handoff record {ac_id} is not an active leaf requirement")
    if gathering.role == "it-po" and data.get("readiness") == "approved":
        fail_admission(
            f"{ac_id} is approved: enriching an already approved record is not supported in a "
            "standalone run")
    if not _STATE[gathering.handoff_from](data):
        fail_admission(f"The handoff record {ac_id} is not as {gathering.handoff_from} leaves it")
    return text, data


def stored(gathering: Gathering) -> list[tuple[str, dict[str, Any]]]:
    """Return the handed-over records, each as its exact text and its content, after checking
    each against the store.

    Args:
        gathering: The role, its inputs and the source reader.

    Returns:
        list[tuple[str, dict]]: The stored records, in the handed order.

    Raises:
        AdmissionError: If the handoff is malformed, from another stage, or the store does
            not bear it out.
    """
    claim = gathering.inputs["handoff"]
    schemas.validate_against(gathering.install_root, "planning-handoff", claim)
    if claim["from_role"] != gathering.handoff_from:
        fail_admission(f"The handoff must come from {gathering.handoff_from}")
    ids = [entry["id"] for entry in claim["records"]]
    if len(set(ids)) != len(ids):
        fail_admission("The handoff names a record twice")
    return [_stored(gathering, entry) for entry in claim["records"]]


def records(gathering: Gathering) -> list[dict[str, Any]]:
    """The contents of the handed-over records, checked as `stored` checks them."""
    return [data for _, data in stored(gathering)]


def set_refusal(given: Collection[str], handed: Collection[str]) -> str | None:
    """Say what is wrong with the set of records an answer holds, or None when it is complete.

    The author is told what is missing and what is extra apart, and to return everything again:
    told only what differs, one returned just the missing records and dropped the others.
    """
    missing = [name for name in handed if name not in given]
    extra = [name for name in given if name not in handed]
    if not missing and not extra:
        return None
    said = ["Exactly the handed records must be returned."]
    if missing:
        said.append(f"Missing: {', '.join(missing)}.")
    if extra:
        said.append(f"Extra: {', '.join(extra)}; splitting a record is not supported in a "
                    "standalone run.")
    said.append(f"Return the complete set again, all of: {', '.join(handed)}, also each record "
                "you leave unchanged.")
    return " ".join(said)


def pre_pass_report(gathering: Gathering, ids: list[str]) -> dict[str, Any]:
    """Return the supplied pre-pass report when it equals what the pre-pass prints now.

    The pre-pass lists only the records in its scope (a test-free record may drop out), so its
    batch is held to what it prints for the handed ids, not to the ids themselves.
    """
    relative = gathering.inputs["pre_pass_report"]
    report = store.supplied_json(gathering.sources, relative, "pre_pass_report")
    schemas.validate_against(gathering.install_root, "design-prepass-report", report)
    if not set(report["batch"]) <= set(ids):
        fail_admission("The pre_pass report covers another batch than the handoff")
    current = validators.pre_pass(gathering.install_root, gathering.sources.workspace, sorted(ids))
    if report != current:
        fail_admission("The pre_pass report does not match the stored records and files")
    return report


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Test-free records may drop out of the pre-pass batch; an
#   approved record is refused by name. (#DK-700a-5-x)
# - 2026-12-30 [python-coder]: set_refusal names missing and extra records apart and asks for the
#   whole set. (#DK-900d-2-iv)
# - 2026-12-30 [python-coder]: stored() keeps each record's exact text. (#DK-900d-2-v)
# ====================================================================
