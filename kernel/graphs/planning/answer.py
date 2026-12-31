"""
MODULE: kernel.graphs.planning.answer
GOAL: How an answered planning run goes on: the route's check before an answer is recorded, and
    the continuation of the graph with the recorded answer.
BUSINESS CONTEXT: DK-900d-2 / DK-900f-1. A person answers a gate and the same run goes on by
    itself; an answer the run could not take is refused before it takes the answer slot.
ARCHITECTURE: The answer entry of the `plan-feature` route (kernel.graphs.answering
    .continuation). check() is read-only. resume() and apply() never write the ledger.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from langgraph.types import Command

from kernel.graphs.answering.continuation import RunHeld, driving
from kernel.graphs.planning import routing
from kernel.graphs.planning.drive import drive, run_env, snapshot
from kernel.graphs.planning.gate_steps import checked, offered_choices
from kernel.graphs.planning.request import DecisionRefused, PlanningOutcome
from kernel.graphs.planning.save_steps import require_unchanged
from kernel.graphs.planning.state import RunEnv

logger = logging.getLogger(__name__)

_PRIORITY = re.compile(r"\s*priority:\s*(\S+)\s*")


def waiting_gate(waiting: tuple[str, ...]) -> str | None:
    """Return the gate among a checkpoint's next nodes, or None if it waits at none."""
    return waiting[0] if waiting and waiting[0].startswith("gate_") else None


def _decision(
    gate: str, response: Mapping[str, Any], offered: tuple[str, ...],
) -> dict[str, Any]:
    """Read an answer object as the gate's decision.

    Raises:
        DecisionRefused: Without a choice the gate offers, without the priority the final
            approval needs, without the text of an edit, or with a text the gate would drop.
    """
    text = response.get("free_text") or ""
    found = _PRIORITY.fullmatch(text)
    decision = checked({"gate_id": gate, "action": response.get("choice_id"),
                        "priority": found.group(1) if found else None, "feedback": text},
                       gate, offered)
    stage = gate.removeprefix("gate_")
    if text and decision["action"] == "approve" and stage != routing.FINAL_STAGE:
        message = ("'approve' takes no text; answer 'approve', or "
                   "'edit -- <what to change>' to have the draft changed")
        raise DecisionRefused(message)
    return decision


def check(run_id: str, response: Mapping[str, Any], *, install_root: Path) -> None:
    """Refuse an answer the run could not be continued with; change nothing.

    Args:
        run_id: The waiting run.
        response: The answer object: choice_id and, where the choice takes one, free_text.
        install_root: The deployed .leafcutter install root.

    Raises:
        DecisionRefused: A ValueError; the run does not wait at a gate, the gate cannot take
            the answer, or the workspace cannot take the approval.
    """
    env = run_env(install_root, run_id)
    values, waiting = snapshot(env)
    gate = waiting_gate(waiting)
    if gate is None:
        message = f"run {run_id} does not wait at a planning gate"
        raise DecisionRefused(message)
    offered = offered_choices(env, values["interaction_id"])
    if _decision(gate, response, offered)["action"] == "approve":
        require_unchanged(env, values, gate)


def apply(env: RunEnv, gate: str, answer: Mapping[str, Any]) -> PlanningOutcome:
    """Continue the graph of a run this process holds with the answer recorded for its gate."""
    offered = offered_choices(env, answer["interaction_id"])
    return drive(env, Command(resume=_decision(gate, answer["response"], offered)))


def resume(run_id: str, answer: Mapping[str, Any], *, install_root: Path) -> None:
    """Continue an answered run that is already `running`.

    Args:
        run_id: The answered run.
        answer: The recorded submission.
        install_root: The deployed .leafcutter install root.

    Raises:
        RunHeld: Another process drives the run.
        DecisionRefused: Its checkpoint does not wait at the answered question.
    """
    env = run_env(install_root, run_id)
    with driving(env, RunHeld):
        values, waiting = snapshot(env)
        gate = waiting_gate(waiting)
        if gate is None or answer["interaction_id"] != values["interaction_id"]:
            message = (f"run {run_id} does not wait at the answered question "
                       f"{answer['interaction_id']}")
            raise DecisionRefused(message)
        apply(env, gate, answer)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: Edit and redraft take a text; approve takes none. (#DK-900d-3)
# - 2026-12-25 [python-coder]: Answer entry of the planning route. (#DK-900d-2) (#DK-900f-1)
# - 2026-12-25 [python-coder]: Uses the shared run lock. (#DK-900f-1)
# ====================================================================
