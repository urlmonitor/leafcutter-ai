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
        is left empty here; BO-3500d-2 fills it.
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
    return {
        "produced_at": produced_at,
        "backlog_counted": total,
        "buildable": _figure(total - unbuildable, total),
        "unbuildable": _figure(unbuildable, total),
        "duration_seconds": time.monotonic() - started,
        "groups": [],
    }


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [python-coder]: Created for BO-3500d-1 / BO-3500d-1-i. One
#   store read; verdict reused via compute_producibility_verdict(records=...).
#   (#TICKETLESS reason=fast-lane-ac-driven-build-no-ticket)
# ====================================================================
