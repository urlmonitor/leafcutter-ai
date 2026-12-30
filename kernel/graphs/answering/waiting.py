"""
MODULE: kernel.graphs.answering.waiting
GOAL: Read which questions wait for a person, across the runs of the project.
BUSINESS CONTEXT: DK-900f-1. A question missing from this list cannot be answered while Atlas
    is down; the text shown is the text the run recorded.
ARCHITECTURE: Read only, over the run store. A run whose files cannot be read is skipped with a
    warning, so it never hides the others. Decision runs are listed but not answerable here
    until DK-1000c brings them to this command.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.contracts.interaction import HumanQuestion
from kernel.graphs import run_facts
from kernel.graphs.answering.continuation import RouteCannotContinue, answer_entry
from kernel.graphs.routes import Route
from kernel.graphs.run_list import sign_off
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_CLOSING_EVENT = "interaction.repair_exhausted"


def open_questions(facts: run_facts.RunFacts) -> list[HumanQuestion]:
    """Return the unanswered questions of a run that waits for a person, oldest first."""
    if facts.record.status is not RunStatus.WAITING_HUMAN or facts.record.cancel is not None:
        return []
    closed = {event.refs.get("interaction_id") for event in facts.events
              if event.kind == _CLOSING_EVENT}
    found = [packet for key, packet in facts.packets.items()
             if isinstance(packet, HumanQuestion)
             and key not in facts.accepted and key not in closed]
    return sorted(found, key=lambda packet: (packet.created_at, packet.id))


def newest_question(facts: run_facts.RunFacts) -> str | None:
    """Return the id of the question a run asked last, answered or not."""
    asked = [packet for packet in facts.packets.values() if isinstance(packet, HumanQuestion)]
    last = max(asked, key=lambda packet: (packet.created_at, packet.id), default=None)
    return last.id if last else None


def _can_continue(facts: run_facts.RunFacts, registry: Mapping[str, Route]) -> bool:
    """Return whether an answer given here could continue the run."""
    if facts.is_decision:
        return False
    try:
        answer_entry(registry, facts.record.route)
    except RouteCannotContinue as exc:
        logger.debug("%s", exc)
        return False
    return True


def _listed(facts: run_facts.RunFacts, packet: HumanQuestion, answerable: bool
            ) -> dict[str, Any]:
    """Return one question as the command prints it."""
    return {
        "run_id": facts.record.run_id,
        "run_kind": run_facts.DECISION if facts.is_decision else facts.record.run_kind,
        "interaction_id": packet.id, "question": packet.question,
        "choices": [choice.model_dump(mode="json") for choice in packet.choices],
        "state_revision": packet.state_revision, "answerable": answerable}


def waiting_questions(store: FileRunStore, registry: Mapping[str, Route]) -> list[dict[str, Any]]:
    """Return every question that waits for a person."""
    questions: list[dict[str, Any]] = []
    for run_id in store.list_run_dirs():
        try:
            facts = run_facts.load(store, run_id)
        except (OSError, ValueError, LookupError) as exc:
            logger.warning("run %s cannot be read and is not listed: %s", run_id,
                           type(exc).__name__)
            continue
        found = open_questions(facts)
        if not found or sign_off.of(store, facts.record):
            continue
        answerable = _can_continue(facts, registry)
        questions += [_listed(facts, packet, answerable) for packet in found]
    return questions


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A signed-off run asks nothing. (#BO-4600f-5)
# - 2026-12-25 [python-coder]: The waiting questions of all runs. (#DK-900f-1)
# - 2026-12-25 [python-coder]: The newest question of a run. (#DK-900d-2)
# ====================================================================
