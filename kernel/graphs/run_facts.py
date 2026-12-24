"""
MODULE: kernel.graphs.run_facts
GOAL: Read the files of one run and tell how it stands: state, what it waits for, times, reason.
BUSINESS CONTEXT: DK-900e-2-iv. The stored status keeps saying "waiting" while the kernel works
    with an answer, and the record's last write is not the last change of the run.
ARCHITECTURE: Read only, over FileRunStore. A file that cannot be read raises, so the caller
    reports the run as unreadable. A stored record is never corrected.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from kernel.contracts.interaction import HostWorkRequest, HumanQuestion
from kernel.contracts.run import RunEvent
from kernel.graphs.record_fields import DECISION, end_reason, tables
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore

Packet = HostWorkRequest | HumanQuestion
_WAITING = ("waiting_human", "waiting_host")


@dataclass(frozen=True)
class RunFacts:
    """Everything recorded about one run that the list and the status read."""

    record: RunRecord
    events: list[RunEvent]
    packets: dict[str, Packet]
    accepted: dict[str, datetime]

    @property
    def is_decision(self) -> bool:
        """Return True for a decision run, also for one recorded before run kinds.

        Such a run is known by the mark of a kernel run in its first event, never by its id.
        """
        if self.record.run_kind is not None:
            return self.record.run_kind == DECISION
        if not self.events:
            return False
        first = self.events[0]
        return (first.kind == "run.started" and "work_item_id" in first.refs
                and first.refs.get("task_id") == self.record.root_task_id)


@dataclass(frozen=True)
class Standing:
    """The state a run is in, the interaction it waits on and when that last changed."""

    status: str
    awaited: Packet | None
    changed_at: datetime


def load(store: FileRunStore, run_id: str) -> RunFacts:
    """Read the record, events, interactions and accepted answers of one run.

    Raises:
        RunNotFound: If the run has no run.json.
        ValueError: If a file cannot be parsed (RunStoreCorrupt names it).
        OSError: If a file cannot be read.
    """
    record = store.get_run(run_id)
    packets, accepted = {}, {}
    for packet, answered in store.list_interactions(run_id):
        packets[packet.id] = packet
        entry = store.get_submission(run_id, packet.id) if answered else None
        if entry is not None:
            accepted[packet.id] = entry.accepted_at
    return RunFacts(record, store.read_events_strict(run_id), packets, accepted)


def iso(moment: datetime) -> str:
    """Return an instant as UTC ISO-8601."""
    return moment.astimezone(UTC).isoformat()


def party_of(packet: Packet) -> str:
    """Return who an interaction is addressed to."""
    return "person" if isinstance(packet, HumanQuestion) else "agent_session"


def work_words(operation: str) -> dict[str, str]:
    """Return the words for work asked of the agent session: in a line and as a heading."""
    words = tables()["work"].get(operation)
    if words is not None:
        return words
    text = operation.replace("_", " ")
    return {"text": text, "title": text[:1].upper() + text[1:]}


def _head(facts: RunFacts, party: str, closed: dict[str, datetime]) -> Packet | None:
    """Return the oldest open interaction of a party, by its interaction.opened event."""
    opened = {e.refs.get("interaction_id"): e.seq
              for e in reversed(facts.events) if e.kind == "interaction.opened"}
    candidates = [p for key, p in facts.packets.items()
                  if key not in facts.accepted and key not in closed and party_of(p) == party]
    return min(candidates, default=None, key=lambda p: (
        opened.get(p.id, float("inf")), p.created_at, p.id))


def _ended_at(facts: RunFacts, status: str) -> datetime:
    """Return when an ended run ended."""
    if status == "cancelled" and facts.record.cancel is not None:
        return facts.record.cancel.at
    finished = [e.at for e in facts.events if e.kind == "run.finished"]
    return finished[-1] if finished else facts.record.updated_at


def standing(facts: RunFacts) -> Standing:
    """Return how a decision run stands.

    The kernel waits on the head of its queue, and the stored status tells the party there. It
    runs again when an answer is newer than the last write of run.json, or when that party has
    no open interaction left.
    """
    record = facts.record
    status = tables()["run_status"][record.status.value]
    closed = {e.refs.get("interaction_id", ""): e.at
              for e in facts.events if e.kind == "interaction.repair_exhausted"}
    latest = max(facts.accepted.values(), default=None)
    if status in _WAITING:
        party = "person" if status == "waiting_human" else "agent_session"
        head = _head(facts, party, closed)
        if head is not None and (latest is None or latest <= record.updated_at):
            return Standing(status, head, head.created_at)
        status = "running"
    if status == "running":
        moments = [*closed.values(), *([latest] if latest else [])]
        return Standing(status, None, max(moments, default=record.created_at))
    return Standing(status, None, _ended_at(facts, status))


def waiting_on(packet: Packet) -> dict[str, Any]:
    """Return whom and what a run waits for, in parts."""
    party = party_of(packet)
    block: dict[str, Any] = {
        "party": party, "party_text": tables()["parties"][party], "interaction_id": packet.id,
        "work": None, "work_text": None, "question_line": None}
    if isinstance(packet, HumanQuestion):
        block["question_line"] = next(
            (line.strip() for line in packet.question.splitlines() if line.strip()), "")
    else:
        block.update(work=packet.operation, work_text=work_words(packet.operation)["text"])
    return block


def waiting_line(block: dict[str, Any]) -> str:
    """Return the one line to show for a waiting_on block."""
    what = block["question_line"] if block["party"] == "person" else block["work_text"]
    return f"{block['party_text']}: {what}"


def pending_item(packet: Packet) -> dict[str, Any]:
    """Return the pending interaction of a decision run as status shows it."""
    item = waiting_on(packet)
    del item["question_line"]
    item["question"] = packet.question if isinstance(packet, HumanQuestion) else None
    item["asked_at"] = iso(packet.created_at)
    return item


def failed_reason(store: FileRunStore, facts: RunFacts) -> dict[str, Any]:
    """Return the recorded reason of a failed decision run, derived for an older record."""
    record = facts.record
    reason = record.end_reason or end_reason(
        record.status, store.read_report(record.run_id), [], facts.events)
    if reason is None:  # not a failing status: there is nothing to derive from
        return {"code": None, "text": tables()["end_reasons"]["none_recorded"]}
    return {"code": reason.code, "text": reason.text}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: State, waiting party, times and reason of a decision run, read
#   from the run's files. (#DK-900e-2-iv)
# ====================================================================
