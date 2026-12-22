"""
MODULE: scripts/build_orchestration/_fl_backlog_report.py
GOAL: Produce the on-demand buildability report: how much of the not-yet-done
    backlog the fast lane can build and how much it cannot, as counts and
    shares, stamped with when it was produced and how big a backlog it counted.
BUSINESS CONTEXT: BO-3500d-1 / BO-3500d-1-i — the promise "point at a
    requirement and get a pull request" had no coverage figure; a hand count
    (660 unbuildable records, 2026-08-31) went stale the day it was taken. The
    report is a view, never a gate, and costs exactly one read of the store.
ARCHITECTURE: A framework-neutral step exposed through the existing
    ``fast_lane.py buildability-report`` subcommand (ADR-086 §4.1, §7.1). The
    store is walked and parsed once (``_walk_ac_yamls`` + ``_load_ac``); every
    record is then classified from memory by the ONE producibility verdict
    (``compute_producibility_verdict``, handed the records already in hand), so
    the standing view and an individual refusal cannot disagree. "Not yet done"
    is defined once, in :func:`is_not_yet_done`. The report writes nothing.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from _fl_common import _load_ac, _walk_ac_yamls
from _fl_producibility import compute_producibility_verdict
from _fl_starting_points import compute_starting_points


def is_not_yet_done(record: dict) -> bool:
    """The single definition of "not yet done" for the buildability report."""
    return record.get("work_status") != "done"


def _read_store_once(ac_root: Path) -> dict[str, dict]:
    """Parse every record under *ac_root* exactly once, keyed by AC id."""
    records: dict[str, dict] = {}
    if not ac_root.exists():
        return records
    for yaml_path in _walk_ac_yamls(ac_root):
        record = _load_ac(yaml_path)
        if record is not None and record.get("id"):
            records[str(record["id"])] = record
    return records


def _figure(count: int, total: int) -> dict:
    """A count and its share (a fraction in [0, 1]) of the counted backlog."""
    return {"count": count, "share": (count / total) if total else 0.0}


_UNCLASSIFIABLE_SUBJECT = "malformed_declaration"


def _subject_of(entry: dict) -> str:
    """The specific craft or kind a verdict entry is waiting on (never the category)."""
    if entry.get("declared_producer"):
        return str(entry["declared_producer"])
    if entry.get("declared_proof"):
        return str(entry["declared_proof"])
    if entry.get("malformed_fields"):
        return _UNCLASSIFIABLE_SUBJECT
    return str(entry["reason_code"])


def group_unbuildable(unproducible: list[dict]) -> list[dict]:
    """Group verdict entries by (reason_code, subject), largest first.

    The verdict yields one entry per record, so each record lands in exactly
    one group. Ties break on reason_code then subject, so the order never
    depends on where records sit on disk.
    """
    members: dict[tuple[str, str], list[str]] = {}
    for entry in unproducible:
        key = (str(entry["reason_code"]), _subject_of(entry))
        members.setdefault(key, []).append(str(entry["ac_id"]))
    groups = [
        {"reason_code": code, "subject": subject, "count": len(ids), "ac_ids": sorted(ids)}
        for (code, subject), ids in members.items()
    ]
    groups.sort(key=lambda g: (-g["count"], g["reason_code"], g["subject"]))
    return groups


def build_buildability_report(
    ac_root: Path,
    *,
    roster: dict | None = None,
    registry_path: Path | None = None,
) -> dict:
    """Return the buildability report over the backlog as it stands now.

    Args:
        ac_root: Root directory of the AC YAML store (read once, never written).
        roster: Run-scoped roster; ``None`` reads the default roster file.
        registry_path: Agent registry JSON; ``None`` uses the default.

    Returns:
        ``{produced_at, backlog_counted, buildable: {count, share},
        unbuildable: {count, share}, duration_seconds, groups}``. ``groups``
        is ``[{reason_code, subject, count, ac_ids}]``, largest first (BO-3500d-2).
    """
    started = time.monotonic()
    produced_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    records = _read_store_once(Path(ac_root))
    backlog = {ac_id: rec for ac_id, rec in records.items() if is_not_yet_done(rec)}
    verdict = compute_producibility_verdict(
        list(backlog),
        ac_root=Path(ac_root),
        registry_path=registry_path,
        roster=roster,
        records=backlog,
    )
    total = len(backlog)
    unbuildable = len(verdict["unproducible"])
    groups = group_unbuildable(verdict["unproducible"])
    points = compute_starting_points(
        records, list(backlog), {str(e["ac_id"]) for e in verdict["unproducible"]}
    )
    return {
        "produced_at": produced_at,
        "backlog_counted": total,
        "buildable": _figure(total - unbuildable, total),
        "unbuildable": _figure(unbuildable, total),
        "buildable_records": _figure(total - unbuildable, total),
        "startable": _figure(points["startable"], total),
        "operator_facing_figure": "startable",
        "blockers": points["blockers"],
        "duration_seconds": time.monotonic() - started,
        "groups": groups,
    }


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [python-coder]: Created for BO-3500d-1 / BO-3500d-1-i. One
#   store read; verdict reused via compute_producibility_verdict(records=...).
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-12-22 [python-coder]: BO-3500d-2 / d-2-i: groups by (reason_code,
#   subject) read from the verdict; malformed declarations are classified
#   `unclassifiable` in the verdict itself.
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# - 2026-12-22 [python-coder]: BO-3500d-3: adds startable / buildable_records /
#   operator_facing_figure / blockers, computed in _fl_starting_points from the
#   same single store reading (no extra read).
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# ====================================================================
