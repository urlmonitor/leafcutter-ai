"""
MODULE: kernel.graphs.run_history
GOAL: The history of a decision run as a person can follow it.
BUSINESS CONTEXT: DK-900e-2-iv. The kernel's internal bookkeeping would bury the few things that
    happened to the person: asked, received, answered, ended.
ARCHITECTURE: Pure over RunFacts. Which event kind counts is data in run_states.json; an unlisted
    kind is shown as "other" so it is never lost.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from kernel.contracts.interaction import HostWorkRequest
from kernel.contracts.run import RunEvent
from kernel.graphs.record_fields import tables, work_words
from kernel.graphs.run_facts import RunFacts, Standing, iso

_OPENED = "interaction.opened"
_ANSWERED = "interaction.answered"
_ENDS = ("completed", "failed", "cancelled")
_Row = tuple[datetime, float, dict[str, Any]]


def _entry(at: datetime, kind: str, text: str, interaction_id: str | None = None,
           work: str | None = None) -> dict[str, Any]:
    """Build one history entry."""
    return {"at": iso(at), "kind": kind, "text": text, "interaction_id": interaction_id,
            "work": work}


def _exchange(facts: RunFacts, at: datetime, interaction_id: str, party: str,
              *, answered: bool) -> dict[str, Any]:
    """Build the entry of something asked or received."""
    packet = facts.packets.get(interaction_id)
    work = packet.operation if isinstance(packet, HostWorkRequest) else None
    person = party == "human" if packet is None else work is None
    if person:
        kind = "question_answered" if answered else "question_asked"
    else:
        kind = "work_received" if answered else "work_asked"
    title = work_words(work)["title"] if work else "Work"
    text = tables()["history_texts"][kind].format(title=title)
    return _entry(at, kind, text, interaction_id, work)


def _event_entry(facts: RunFacts, event: RunEvent) -> dict[str, Any] | None:
    """Return the entry of one event, or None for one that is none."""
    listed = tables()["event_kinds"].get(event.kind)
    interaction_id = event.refs.get("interaction_id")
    if listed is None:
        return _entry(event.at, "other", event.detail or event.kind, interaction_id)
    if event.kind not in (_OPENED, _ANSWERED) or interaction_id is None:
        return None
    return _exchange(facts, event.at, interaction_id, event.detail,
                     answered=event.kind == _ANSWERED)


def history(facts: RunFacts, stand: Standing) -> list[dict[str, Any]]:
    """Return "Started", what happened in order, and "Ended" for a run whose stored status is one.

    Args:
        facts: The recorded facts of the run.
        stand: How the run stands.

    Returns:
        list: Entries {at, kind, text, interaction_id, work}; never empty.
    """
    rows: list[_Row] = []
    for event in facts.events:
        entry = _event_entry(facts, event)
        if entry is not None:
            rows.append((event.at, event.seq, entry))
    flushed = {e.refs.get("interaction_id") for e in facts.events if e.kind == _ANSWERED}
    for interaction_id, at in facts.accepted.items():
        if interaction_id not in flushed:
            entry = _exchange(facts, at, interaction_id, "", answered=True)
            rows.append((at, float("inf"), entry))
    rows.sort(key=lambda row: (row[0], row[1]))
    started = _entry(facts.record.created_at, "started", tables()["history_texts"]["started"])
    entries = [started, *(row[2] for row in rows)]
    if stand.status in _ENDS:
        entries.append(_entry(stand.changed_at, "ended", tables()["end_texts"][stand.status]))
    return entries


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: History from the event log and the answer ledger. (#DK-900e-2-iv)
# ====================================================================
