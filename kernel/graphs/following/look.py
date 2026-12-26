"""
MODULE: kernel.graphs.following.look
GOAL: One look at one run: its state, what it still waits for and whether an answer to it is on
    its way.
BUSINESS CONTEXT: DK-900e-3. A run is judged by the state it is in, never by how often its
    record changed, and both commands must judge it alike.
ARCHITECTURE: Read only, over kernel.graphs.run_facts. A decision run is judged by
    run_facts.standing (its stored status keeps saying "waiting" while the kernel works with an
    answer) and a failed one carries the reason `status` shows. Any other run is judged by its
    stored status.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from kernel.graphs import run_facts
from kernel.graphs.record_fields import Packet, tables
from kernel.graphs.run_control import Refusal
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

WAITING = ("waiting_human", "waiting_host")
UNREADABLE_ERRORS = (OSError, ValueError, LookupError)
_CLOSING_EVENT = "interaction.repair_exhausted"


@dataclass(frozen=True)
class Look:
    """How a run stands at one moment."""

    facts: run_facts.RunFacts
    state: str
    pending: list[Packet]
    answer_on_its_way: bool
    """The record still says waiting although what it waited for was answered since."""
    reason: dict[str, Any] | None = None
    """Why a failed decision run ended, as `status` words it."""


def _open_packets(facts: run_facts.RunFacts) -> list[Packet]:
    """Return the interactions of a route run that are neither answered nor closed."""
    closed = {event.refs.get("interaction_id") for event in facts.events
              if event.kind == _CLOSING_EVENT}
    return [packet for key, packet in facts.packets.items()
            if key not in facts.accepted and key not in closed]


def look(store: FileRunStore, run_id: str) -> Look:
    """Read one run.

    Raises:
        OSError, ValueError, LookupError: As run_facts.load raises them.
    """
    facts = run_facts.load(store, run_id)
    if facts.is_decision:
        stand = run_facts.standing(facts)
        reason = run_facts.failed_reason(store, facts) if stand.status == "failed" else None
        return Look(facts, stand.status, [stand.awaited] if stand.awaited else [], False, reason)
    state = tables()["run_status"][facts.record.status.value]
    if state not in WAITING:
        return Look(facts, state, [], False)
    pending = _open_packets(facts)
    answered = max(facts.accepted.values(), default=None)
    moving = not pending and answered is not None and answered > facts.record.updated_at
    return Look(facts, state, pending, moving)


def unreadable(run_id: str, exc: Exception) -> Refusal:
    """Return the refusal of a run whose records cannot be read.

    Only the error's type is logged: a parse error repeats the text of the file.
    """
    logger.warning("cannot read run %s: %s", run_id, type(exc).__name__)
    text = f"The records of run {run_id} cannot be read."
    return Refusal("run_unreadable", text)


def addressee(item: Packet, *, decision: bool) -> str:
    """Return who an interaction is addressed to, in the words status uses for this run."""
    party = run_facts.party_of(item)
    return party if party == "person" or decision else "host"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: A failed decision run's reason and its agent_session wording,
#   both as status gives them. (#DK-900e-3) (#DK-900e-5)
# - 2026-12-25 [python-coder]: One judgement of a run for wait and result. (#DK-900e-3)
# ====================================================================
