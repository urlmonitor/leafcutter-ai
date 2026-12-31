"""
MODULE: kernel.graphs.run_list.priority
GOAL: Give every run of the list its priority and its place, and put the list in display order.
BUSINESS CONTEXT: BO-4600f-2. A run without criteria has the priority none; one whose criteria
    cannot be read is unknown, with the reason. Both come after every run with a priority.
ARCHITECTURE: `ordered` is the one order function for unfinished runs. git is asked only for
    runs that name criteria, with one reading process for all of them.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.graphs.run_list.criteria import (
    CriteriaReader,
    CriteriaUnreadable,
    Reading,
    Source,
)
from kernel.persistence.base import RunRecord

logger = logging.getLogger(__name__)

LEVELS = ("critical", "high", "medium", "low")

_REASONS = {
    "unreadable": "The run's records cannot be read.",
    "not_recorded": "The run did not record which criteria it has.",
    "criteria_not_found": "The run's criteria were not found on its branch or on the main line.",
    "criteria_unreadable": "The run's criteria could not be read from the repository.",
    "no_priority": "None of the run's criteria carries a priority.",
    "some_not_found": "{missing} of the run's {total} criteria were not found; the priority is "
                      "that of the others.",
}


@dataclass(frozen=True)
class Listed:
    """A list entry with what was read for it; record is None for an unreadable run."""

    entry: dict[str, Any]
    record: RunRecord | None = None
    is_decision: bool = False

    @property
    def ac_ids(self) -> list[str]:
        """Return the recorded criteria ids; empty when there are none to read."""
        return (self.record.ac_ids if self.record else None) or []

    @property
    def folders(self) -> list[str]:
        """Return the run's own workspace folders for its branch, whatever the maker says."""
        own = self.record.work_folder if self.record else None
        return ([own] if own else []) + [
            w["path"] for w in self.entry["workspaces"] if w["branch"] == self.entry["branch"]]


def _fields(status: str, *, priority: str | None = None, reason: str | None = None,
            basis: dict[str, Any] | None = None, **counts: int) -> dict[str, Any]:
    """Return the priority fields of one entry."""
    why = {"code": reason, "text": _REASONS[reason].format(**counts)} if reason else None
    return {"priority": priority, "priority_status": status, "priority_basis": basis,
            "priority_reason": why}


def _from_reading(ac_ids: Sequence[str], reading: Reading, place: str) -> dict[str, Any]:
    """Return the priority of a run from what one place says about its criteria."""
    if reading.unreadable.intersection(ac_ids):
        return _fields("unknown", reason="criteria_unreadable")
    present = [ac_id for ac_id in ac_ids if ac_id in reading.found]
    if not present:
        return _fields("unknown", reason="criteria_not_found")
    counted = Counter(reading.found[ac_id] for ac_id in present)
    counts = {level: counted[level] for level in LEVELS if counted[level]}
    if not counts:
        return _fields("unknown", reason="no_priority")
    basis = {"ac_count": len(ac_ids), "counts": counts, "read_from": place}
    missing = len(ac_ids) - len(present)
    return _fields("set", priority=next(iter(counts)), basis=basis,
                   reason="some_not_found" if missing else None,
                   missing=missing, total=len(ac_ids))


def _without_reading(listed: Listed) -> dict[str, Any] | None:
    """Return the priority fields of a run whose criteria need not be read, else None."""
    if listed.record is None:
        return _fields("unknown", reason="unreadable")
    if listed.record.ac_ids:
        return None
    if listed.record.ac_ids is None and not listed.is_decision:
        return _fields("unknown", reason="not_recorded")
    return _fields("none")


def _priorities(project: Path, runs: Sequence[Listed]) -> dict[str, dict[str, Any]]:
    """Return {run_id: priority fields} for every run."""
    reader = CriteriaReader(project)
    answers: dict[str, dict[str, Any]] = {}
    sources: dict[str, Source] = {}
    wanted: dict[Source, set[str]] = {}
    for listed in runs:
        run_id = listed.entry["run_id"]
        fields = _without_reading(listed)
        if fields is None:
            try:
                source = reader.source(listed.entry["branch"], listed.folders)
            except CriteriaUnreadable as exc:
                logger.warning("run %s: its criteria cannot be read: %s", run_id, exc)
                fields = _fields("unknown", reason="criteria_unreadable")
            else:
                if source is None:
                    fields = _fields("unknown", reason="criteria_not_found")
                else:
                    sources[run_id] = source
                    wanted.setdefault(source, set()).update(listed.ac_ids)
        if fields is not None:
            answers[run_id] = fields
    readings = reader.read(wanted)
    for listed in runs:
        found = sources.get(listed.entry["run_id"])
        if found is not None:
            answers[listed.entry["run_id"]] = _from_reading(
                listed.ac_ids, readings[found], found.place)
    return answers


def _section(listed: Listed) -> str:
    """Return queue, finished or unreadable: a failed run that can be continued is queued."""
    if listed.record is None:
        return "unreadable"
    status = listed.entry["status"]
    failure = listed.record.failure
    restartable = failure is not None and failure.restartable
    ended = status in ("completed", "cancelled") or (status == "failed" and not restartable)
    ended = ended or "signed_off" in listed.entry
    return "finished" if ended else "queue"


def ordered(entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return unfinished runs in order: highest priority first, then the earlier start.

    Args:
        entries: Entries with run_id, priority and started_at.

    Returns:
        list: The same entries; one without a priority comes after every one with a priority.
    """
    def key(entry: dict[str, Any]) -> tuple[int, datetime, str]:
        priority = entry["priority"]
        rank = LEVELS.index(priority) if priority else len(LEVELS)
        return rank, datetime.fromisoformat(entry["started_at"]), entry["run_id"]

    return sorted(entries, key=key)


def arranged(project: Path, runs: Sequence[Listed]) -> list[dict[str, Any]]:
    """Return the list entries with priority and place, in display order.

    Args:
        project: The project's main checkout.
        runs: Every run of the list.

    Returns:
        list: The queued runs in order, then the finished ones, then the unreadable ones.
    """
    answers = _priorities(project, runs)
    sections: dict[str, list[dict[str, Any]]] = {"queue": [], "finished": [], "unreadable": []}
    for listed in runs:
        section = _section(listed)
        sections[section].append({
            **listed.entry, **answers[listed.entry["run_id"]], "queue_position": None,
            "list_section": section})
    queue = [{**entry, "queue_position": place}
             for place, entry in enumerate(ordered(sections["queue"]), start=1)]
    return [*queue, *sections["finished"], *sections["unreadable"]]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A run signed off by hand is finished. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: The run's own workspace folder is read; a partial find says so.
#   (#BO-4600f-2)
# - 2026-12-25 [python-coder]: Priority, place and the one order function. (#BO-4600f-2)
# ====================================================================
