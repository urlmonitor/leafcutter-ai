"""
MODULE: scripts/build_orchestration/_fl_producibility.py
GOAL: The producibility guard for the fast-lane build pipeline.
BUSINESS CONTEXT: BO-2400f-12 / -i / -ii — compute_producibility_verdict is a
    pure, read-only function that decides, for each id in a resolved
    connected build set, whether this run's roster can produce it —
    positive-declaration-only (BO-2400f-12-ii): unproducible only on an
    explicit ``test_required: false`` or an ``assigned_agent`` naming an
    agent outside the run's roster (BO-3500a-3); an unannotated record defaults to
    producible and readiness/priority/req_status/status are never read.  It
    performs no writes, so it never mutates the store (BO-2400f-12-i).
    Extracted verbatim from fast_lane.py (NO behaviour change) as part of
    the 2026-09-14 file-size split — see fast_lane.py's own DECISION
    HISTORY for the full record.
ARCHITECTURE: Exposed via the check_producibility CLI subcommand (wired in
    _fl_cli.py, dispatched from fast_lane.py's main()), which
    fast-lane-ship.js dispatches between the Resolve and claim-connected
    steps so an unproducible resolved set refuses before any claim or
    build-agent dispatch.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from _fl_common import _load_ac
from _fl_dispatch_plan import _roster_ids, load_roster
from _fl_lifecycle import _build_ac_id_to_path_index

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Producibility guard (BO-2400f-12 / -i / -ii)
# ---------------------------------------------------------------------------

# BO-3500a-3: the crafts this run can dispatch are DATA — the roster the run
# reads (config/fast_lane_roster.json by default, or a run-scoped roster the
# caller passes in).  There is deliberately no literal craft-name set here:
# a craft is available iff the run's roster contains it, so adding a craft to
# a run flips the verdict with no code edit.


DEFAULT_REGISTRY_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "agent_registry.json"


def _registered_agent_ids(registry_path: Path | None) -> frozenset[str]:
    """Read the agents[].id set from the agent registry (BO-3500a-2)."""
    path = Path(registry_path) if registry_path else DEFAULT_REGISTRY_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Cannot read agent registry %s: %s", path, exc)
        raise
    return frozenset(a["id"] for a in data.get("agents", []) if isinstance(a, dict) and "id" in a)


def _malformed_declarations(record: dict) -> list[str]:
    """Names of declared fields holding a value of the wrong type (BO-3500d-2-i).

    Absent (or null) is not malformed: it is the standing producible default.
    """
    bad: list[str] = []
    agent = record.get("assigned_agent")
    if agent is not None and not isinstance(agent, str):
        bad.append("assigned_agent")
    required = record.get("test_required")
    if required is not None and not isinstance(required, bool):
        bad.append("test_required")
    return bad


def _record_for(
    ac_id: str, records: dict[str, dict] | None, id_to_path: dict[str, Path]
) -> dict | None:
    """The record for *ac_id*: from *records* when given, else loaded from disk.

    ``None`` means the id is unknown to the store.
    """
    if records is not None:
        return records.get(ac_id)
    yaml_path = id_to_path.get(ac_id)
    if yaml_path is None:
        return None
    return _load_ac(yaml_path) or {}


def _unclassifiable_entry(ac_id: str, malformed: list[str], run_crafts: frozenset[str]) -> dict:
    """Verdict entry for a record whose declaration cannot be read (fail-closed)."""
    return {
        "ac_id": ac_id,
        "declared_producer": None,
        "declared_proof": None,
        "reason": f"declaration cannot be classified: malformed {', '.join(malformed)}",
        "reason_code": "unclassifiable",
        "remedy": "fix-record",
        "malformed_fields": malformed,
        "roster": sorted(run_crafts),
    }


def compute_producibility_verdict(
    ac_ids: list[str],
    *,
    ac_root: Path,
    registry_path: Path | None = None,
    roster: dict | None = None,
    records: dict[str, dict] | None = None,
) -> dict:
    """Decide, for each id in *ac_ids*, whether this run's roster can produce it.

    Positive-declaration-only (BO-2400f-12-ii): an AC is unproducible only when
    it explicitly declares a deliverable or proof obligation the roster cannot
    satisfy —

        * ``test_required: false`` — the roster proves work with a passing
          covering test only, so a member that has declared it cannot be
          proved that way is unproducible; or
        * ``assigned_agent`` naming an agent outside
          the run's roster (BO-3500a-3) — the run has no place for that craft.

    Absence of either field defaults to producible — most of the store
    predates both fields, and defaulting to unproducible would refuse nearly
    everything on the first run after this guard shipped.
    ``readiness``, ``priority``, ``req_status``, and ``status`` are never
    read: this check is not a second approval gate (BO-2400f-12-ii).

    This function performs no writes — it only reads AC YAML off disk via
    :func:`_load_ac` — so a refusing run built on top of it never mutates the
    store (BO-2400f-12-i). Repeated calls against an unchanged store are
    deterministic.

    Args:
        ac_ids: The resolved connected build set to check, in any order.
        ac_root: Root directory of the AC YAML store.
        roster: Run-scoped roster in :func:`load_roster` shape; ``None`` reads
            config/fast_lane_roster.json. A craft is available iff it is in here.
        registry_path: Agent registry JSON; defaults to config/agent_registry.json.
            An ``assigned_agent`` absent from its ``agents[].id`` is a defective
            declaration (``unresolvable_craft`` / ``fix-record``, BO-3500a-2);
            a registered but off-roster one is ``capability_gap`` /
            ``add-capability``. A record whose ``assigned_agent`` or
            ``test_required`` has the wrong type is ``unclassifiable`` /
            ``fix-record`` (fail-closed, BO-3500d-2-i).
        records: Optional ``{ac_id: record}`` already read from the store
            (BO-3500d-1-i). When given, no store read happens here, so a caller
            classifying the whole backlog reads it once; ``None`` keeps the
            index-and-load behaviour.

    Returns:
        Dict with keys:

        ``producible`` (bool)
            True iff no member of *ac_ids* is unproducible.

        ``unproducible`` (list[dict])
            One entry per unproducible member, each
            ``{"ac_id", "declared_producer", "declared_proof", "reason",
            "reason_code", "remedy", "roster"}``,
            in *ac_ids* order. Empty when ``producible`` is True.
    """
    id_to_path = _build_ac_id_to_path_index(ac_root) if records is None else {}
    run_crafts = frozenset(_roster_ids(roster if roster is not None else load_roster()))
    unproducible: list[dict] = []
    # Read lazily: a set with no off-roster agent never touches the registry.
    registered: frozenset[str] = frozenset()

    for ac_id in ac_ids:
        record = _record_for(ac_id, records, id_to_path)
        if record is None:
            # Unknown AC — resolution/existence is the resolver's concern,
            # not this guard's; nothing to declare, so treat as producible.
            continue

        malformed = _malformed_declarations(record)
        if malformed:
            unproducible.append(_unclassifiable_entry(ac_id, malformed, run_crafts))
            continue

        test_required_false = record.get("test_required") is False
        assigned_agent = record.get("assigned_agent")
        agent_outside_roster = bool(assigned_agent) and assigned_agent not in run_crafts

        if not (test_required_false or agent_outside_roster):
            continue

        # Both declarations are surfaced whenever present (a record can
        # simultaneously declare test_required: false AND an out-of-roster
        # assigned_agent) — declared_producer/declared_proof are never
        # dropped just because the OTHER declaration happened to be checked
        # first.
        if agent_outside_roster and not registered:
            registered = _registered_agent_ids(registry_path)
        unresolvable = agent_outside_roster and assigned_agent not in registered
        reasons: list[str] = []
        if unresolvable:
            reasons.append(
                f"requirement declares craft {assigned_agent!r} but no craft of that "
                "name exists here (fix the record, not wait for a capability)"
            )
        if test_required_false:
            reasons.append(
                "no phase in this run's roster produces a passing covering "
                "test for a test_required: false criterion"
            )
        if agent_outside_roster and not unresolvable:
            reasons.append(
                f"no phase in this run's roster produces work assigned to "
                f"{assigned_agent!r} (roster: {sorted(run_crafts)})"
            )

        unproducible.append(
            {
                "ac_id": ac_id,
                "declared_producer": assigned_agent if agent_outside_roster else None,
                "declared_proof": "test_required: false" if test_required_false else None,
                "reason": "; ".join(reasons),
                "reason_code": "unresolvable_craft" if unresolvable else "capability_gap",
                "remedy": "fix-record" if unresolvable else "add-capability",
                "roster": sorted(run_crafts),
            }
        )

    return {"producible": not unproducible, "unproducible": unproducible}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [python-coder]: BO-3500a-3 — removed the literal
#   _ROSTER_BUILD_AGENTS frozenset; availability is now roster membership
#   (run-scoped ``roster`` argument, default load_roster()), so adding a craft
#   to a run flips capability_gap with no code edit. Entries carry ``roster``.
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-08-25 [python-coder]: Added compute_producibility_verdict() and the
#   check_producibility CLI subcommand (BO-2400f-12/-i/-ii). Positive-
#   declaration-only: an AC is unproducible when it declares
#   test_required: false (the roster proves work with a passing covering
#   test only) or an assigned_agent outside _ROSTER_BUILD_AGENTS
#   (python-coder, test-writer); an unannotated record
#   defaults to producible and readiness/priority/req_status/status are
#   never read, so this guard cannot become a second approval gate
#   (BO-2400f-12-ii). Read-only — no AC YAML write path — so a refusing run
#   built on top of it never mutates the store (BO-2400f-12-i). Consumed by
#   fast-lane-ship.js between the Resolve phase and the claim-connected
#   dispatch: an unproducible or unreadable verdict ends the run in a
#   distinct "refused" terminal outcome before any claim or build-agent
#   dispatch. (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-08-25 [python-coder]: Corrected _ROSTER_BUILD_AGENTS from
#   {python-coder, sql-coder, frontend-coder} to {python-coder, test-writer}
#   after pr-reviewer blocked the BO-2400f-12 run on the mismatch. The lane
#   dispatches sql-coder and frontend-coder from no phase — only
#   build-feature.js / build-ticket.js do — so listing them made the guard
#   judge 29 not-done frontend-coder records producible and pass them to a
#   Coder phase that hardcodes python-coder, reproducing the late failure the
#   guard exists to pre-empt. test-writer is in the set because the Test
#   Writer phase really does dispatch it. Covered by
#   test_ac12_roster_excludes_agents_this_lane_never_dispatches, which asserts
#   both directions against real on-disk records — in-process and again
#   through the check_producibility CLI in a fresh process — rather than
#   reading this constant back.
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-09-14 [python-coder/refactor-fast-lane-size]: Extracted verbatim
#   from fast_lane.py (NO behaviour change) as part of the file-size split —
#   see fast_lane.py's own DECISION HISTORY for the full record.
#   (#TICKETLESS reason=fast-lane-file-size-split)
# ====================================================================
