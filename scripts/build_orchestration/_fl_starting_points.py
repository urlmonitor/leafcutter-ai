"""
MODULE: scripts/build_orchestration/_fl_starting_points.py
GOAL: Work out, from records already in memory, how many backlog requirements
    an operator could point at and get a build from (starting points), and which
    unbuildable record costs the most of them.
BUSINESS CONTEXT: BO-3500d-3 — a buildable record that sits in a connected group
    with an unbuildable one is refused when pointed at, so the record count
    overstates what an operator experiences. The gap between the two figures is
    attributed to the records that cause it.
ARCHITECTURE: Pure in-memory graph work over the single store reading made by
    ``_fl_backlog_report``; it reads nothing. The graph uses the resolver's
    relations (``fast_lane.resolve_connected_build_set``): ``covered_by``
    subtree containment down to L2/L3 leaves, plus the unmet ``depends_on``
    closure of those leaves. Reachability is computed once for the whole
    backlog (reverse search from the unbuildable leaves), never per starting
    point.
"""

from __future__ import annotations

from _fl_common import _is_leaf


def _emits(record: dict) -> bool:
    """A record the resolver emits as a build-set member: a not-done, live leaf."""
    status = str(record.get("status", ""))
    return (
        _is_leaf(record)
        and record.get("work_status", "") != "done"
        and not status.startswith("superseded")
    )


def _leaves_under(root: str, records: dict[str, dict]) -> set[str]:
    """Emitted leaves in the ``covered_by`` subtree of *root* (cycle-safe)."""
    found: set[str] = set()
    seen: set[str] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        rec = records.get(node)
        if node in seen or rec is None:
            continue
        seen.add(node)
        if _emits(rec):
            found.add(node)
        stack.extend(str(c) for c in rec.get("covered_by") or [])
    return found


def _dep_members(leaf: dict, records: dict[str, dict]) -> set[str]:
    """Build-set members a leaf's unmet ``depends_on`` entries pull in."""
    members: set[str] = set()
    for dep in leaf.get("depends_on") or []:
        dep_rec = records.get(str(dep))
        if dep_rec is None or dep_rec.get("work_status", "") == "done":
            continue
        if _is_leaf(dep_rec):
            members.add(str(dep))
        else:
            members |= _leaves_under(str(dep), records)
    return members


def _reverse_graph(records: dict[str, dict], backlog: list[str]) -> dict[str, set[str]]:
    """Map each leaf to the leaves whose build set pulls it in (dependents)."""
    dependents: dict[str, set[str]] = {}
    for ac_id in backlog:
        rec = records[ac_id]
        if not _emits(rec):
            continue
        for member in _dep_members(rec, records):
            dependents.setdefault(member, set()).add(ac_id)
    return dependents


def _reach_back(seeds: set[str], dependents: dict[str, set[str]]) -> set[str]:
    """Every leaf whose build set contains one of *seeds* (seeds included)."""
    reached = set(seeds)
    stack = list(seeds)
    while stack:
        for parent in dependents.get(stack.pop(), ()):
            if parent not in reached:
                reached.add(parent)
                stack.append(parent)
    return reached


def compute_starting_points(
    records: dict[str, dict],
    backlog: list[str],
    unbuildable: set[str],
) -> dict:
    """Return the starting-point figures for the backlog.

    Args:
        records: Every record in the store, keyed by id (already read).
        backlog: Ids of the not-yet-done records counted by the report.
        unbuildable: Ids of backlog records the producibility verdict refused.

    Returns:
        ``{startable: int, blockers: [{ac_id, starting_points_blocked}]}``.
        A buildable record is startable when no leaf of its connected build set
        is unbuildable. ``starting_points_blocked`` counts the buildable,
        non-startable records whose build set contains that unbuildable leaf.
    """
    dependents = _reverse_graph(records, backlog)
    bad_leaves = {i for i in unbuildable if i in records and _emits(records[i])}
    tainted = _reach_back(bad_leaves, dependents)
    startable = 0
    blocked_starts: list[set[str]] = []
    for ac_id in backlog:
        if ac_id in unbuildable:
            continue
        starts = _leaves_under(ac_id, records)
        if starts and not (starts & tainted):
            startable += 1
        elif starts:
            blocked_starts.append(starts)
    counts: list[tuple[str, int]] = []
    for leaf in sorted(bad_leaves):
        reach = _reach_back({leaf}, dependents)
        count = sum(1 for starts in blocked_starts if starts & reach)
        if count:
            counts.append((leaf, count))
    counts.sort(key=lambda lc: (-lc[1], lc[0]))
    blockers = [{"ac_id": leaf, "starting_points_blocked": count} for leaf, count in counts]
    return {"startable": startable, "blockers": blockers}
