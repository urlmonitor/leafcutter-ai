"""
MODULE: scripts/build_orchestration/_fl_dispatch_plan.py
GOAL: Route each member of a resolved build set to the craft it declares, and
    execute that plan through a caller-supplied dispatcher.
BUSINESS CONTEXT: BO-3500a-1 / -1-i / -1-ii — a member's ``assigned_agent`` is
    the craft that produces it.  A member naming a craft outside the roster
    refuses the whole set before any dispatch (no substitution); a member
    declaring no craft goes to the roster's default producer and is marked
    ``source: "default"`` so it stays distinguishable from a declared one.
ARCHITECTURE: Framework-neutral Python step (ADR-086 §4.1).  The roster is
    data in config/fast_lane_roster.json (ADR-035 Decision 1).  Exposed via the
    ``dispatch_plan`` fast_lane.py subcommand; never writes the AC store.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Callable

from _fl_common import _load_ac
from _fl_lifecycle import _build_ac_id_to_path_index

logger = logging.getLogger(__name__)

DEFAULT_ROSTER_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "fast_lane_roster.json"

REASON_UNRESOLVABLE = "unresolvable_craft"
REASON_CAPABILITY_GAP = "capability_gap"


def load_roster(path: Path | None = None) -> dict:
    """Read the roster file (default: config/fast_lane_roster.json).

    Args:
        path: Roster JSON path; the shipped file when None.

    Returns:
        Dict with ``producers`` and ``default_producer``.
    """
    roster_path = Path(path) if path is not None else DEFAULT_ROSTER_PATH
    try:
        return json.loads(roster_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Cannot load fast-lane roster %s: %s", roster_path, exc)
        raise


def _roster_ids(roster: dict) -> list[str]:
    return [p["id"] for p in roster["producers"]]


def _resolve_member(record: dict, roster: dict) -> tuple[str, str]:
    """Return (craft, source) for a record; source is declared or default."""
    declared = record.get("assigned_agent")
    if declared:
        return declared, "declared"
    return roster["default_producer"], "default"


def _artifacts(record: dict) -> list[str]:
    return [e["path"] for e in (record.get("declared_files") or []) if e.get("path")]


def _records(ac_ids: list[str], ac_root: Path) -> dict[str, dict]:
    index = _build_ac_id_to_path_index(ac_root)
    return {a: (_load_ac(index[a]) or {}) if a in index else {} for a in ac_ids}


def _refusal(ac_id: str, craft: str, registry_path: Path | None = None) -> dict:
    """Build the refusal dict, labelled with the fix that applies (BO-3500a-1-iii).

    A craft registered in the agent registry but off the roster is a capability
    gap (add-capability); an unregistered name is a bad record (fix-record).
    The registry is read here, only when a refusal is actually built.
    """
    # Deferred: _fl_producibility imports from this module at top level.
    from _fl_producibility import _registered_agent_ids

    if craft in _registered_agent_ids(registry_path):
        reason_code, remedy = REASON_CAPABILITY_GAP, "add-capability"
    else:
        reason_code, remedy = REASON_UNRESOLVABLE, "fix-record"
    return {
        "refused": True,
        "refusal": {
            "ac_id": ac_id,
            "declared_producer": craft,
            "reason_code": reason_code,
            "remedy": remedy,
        },
    }


def compute_dispatch_plan(
    ac_ids: list[str], *, ac_root: Path, roster: dict, registry_path: Path | None = None
) -> dict:
    """Map each member to its craft, in *ac_ids* order; read-only.

    Args:
        ac_ids: Resolved build set in dependency order.
        ac_root: Root of the AC YAML store.
        roster: Roster dict (see :func:`load_roster`).
        registry_path: Agent registry JSON used only to label a refusal; the
            shipped config/agent_registry.json when None.

    Returns:
        ``{roster, default_producer, members:[{ac_id, craft, source}]}``, or the
        refusal shape when any member's craft is not on the roster.
    """
    on_roster = set(_roster_ids(roster))
    members = []
    for ac_id, record in _records(ac_ids, ac_root).items():
        craft, source = _resolve_member(record, roster)
        if craft not in on_roster:
            return _refusal(ac_id, craft, registry_path)
        members.append({"ac_id": ac_id, "craft": craft, "source": source})
    return {
        "roster": _roster_ids(roster),
        "default_producer": roster["default_producer"],
        "members": members,
    }


def _fingerprint(path: Path) -> tuple[int, str] | None:
    """(mtime_ns, content hash) of *path*, or None when absent."""
    if not path.is_file():
        return None
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


def execute_dispatch_plan(
    ac_ids: list[str],
    *,
    ac_root: Path,
    roster: dict,
    dispatcher: Callable[[str, str, Path], None],
    work_tree: Path,
    publish: Callable[..., object] | None = None,
    registry_path: Path | None = None,
) -> dict:
    """Run the plan through *dispatcher*, pairing each hand-off with its artifact.

    ``artifact_present`` is True only when the member's own dispatch created or
    changed each declared file under *work_tree*; a file that merely pre-exists
    does not count.  A refusal dispatches nothing and never calls *publish*.

    Args:
        ac_ids: Resolved build set in dependency order.
        ac_root: Root of the AC YAML store.
        roster: Roster dict.
        dispatcher: ``dispatcher(ac_id, craft, work_tree)``, called once per member.
        work_tree: Working tree the artifacts are written into.
        publish: Optional callable, invoked with the account only after a fully
            successful run.
        registry_path: Agent registry JSON used only to label a refusal.

    Returns:
        ``{refused: False, ok, account}`` or ``{refused: True, refusal}``.
    """
    plan = compute_dispatch_plan(ac_ids, ac_root=ac_root, roster=roster, registry_path=registry_path)
    if plan.get("refused"):
        return plan
    records = _records(ac_ids, ac_root)
    account = []
    for member in plan["members"]:
        artifacts = _artifacts(records[member["ac_id"]])
        before = {a: _fingerprint(Path(work_tree) / a) for a in artifacts}
        dispatcher(member["ac_id"], member["craft"], Path(work_tree))
        present = all(
            (after := _fingerprint(Path(work_tree) / a)) is not None and after != before[a]
            for a in artifacts
        )
        account.append({**member, "artifacts": artifacts, "artifact_present": present})
    ok = all(e["artifact_present"] for e in account)
    if ok and publish is not None:
        publish(account)
    return {"refused": False, "ok": ok, "account": account}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [python-coder]: New module for BO-3500a-1/-1-i/-1-ii. Roster is
#   read from config/fast_lane_roster.json; unproducible craft refuses the whole
#   set with no dispatch; undeclared members route to default_producer with
#   source "default". (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-12-22 [python-coder]: BO-3500a-1-iii. Refusal now names the right fix,
#   agreeing with _fl_producibility: registered-but-off-roster craft ->
#   capability_gap / add-capability; unregistered -> unresolvable_craft /
#   fix-record. registry_path threaded through compute/execute_dispatch_plan;
#   registry read lazily (function-local import, _fl_producibility imports this
#   module at top level) only when a refusal is built.
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# ====================================================================
