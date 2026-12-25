"""
MODULE: kernel.graphs.planning.gate_steps
GOAL: The approval gates: ask in the run folder, wait at a LangGraph interrupt, check and
    record a decision once, apply it.
BUSINESS CONTEXT: DK-900d-1. A gate really stops the run. A library call proves nothing about
    who decided: the ledger entry names no verified channel; DK-900d-2 adds the verified answer.
ARCHITECTURE: Asking and waiting are two nodes, because the waiting node runs again when the run
    is continued. The question is a HumanQuestion packet, which `status` shows as pending. Its
    ids follow from the run and the gate, so asking again writes the same packet.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from langgraph.types import interrupt

from kernel.contracts import ActorKind, Choice, HumanQuestion, schema_ids
from kernel.contracts.base import sha256_hex
from kernel.graphs import runtime
from kernel.graphs.planning import routing
from kernel.graphs.planning.request import DecisionRefused
from kernel.graphs.planning.state import PlanningState, RunEnv
from kernel.interaction.core import RunFacts, WaitingPoint, admit, check_answer

_CONSEQUENCES = {
    "approve": "The listed files are saved and committed on the authoring branch.",
    "force": "The request is planned although triage found it covered.",
    "cancel": "The run ends; earlier saved stages stay.",
}


def _effect(state: PlanningState, path: str) -> str:
    """Whether approving a listed file adds it or touches a stored record."""
    return "new" if state["base"][path] is None else "changes a stored record"


def _question(state: PlanningState, stage: str) -> str:
    """What the person is asked, naming every file it is about."""
    if stage == routing.COVERED:
        return ("Triage found the request covered by "
                f"{', '.join(state.get('existing_acs', [])) or 'existing requirements'}. "
                "Plan it anyway ('force'), or 'cancel'?")
    files = state["files"]
    lines = [f"Approve the {routing.STAGES[stage].label} stage of: {state['request']}",
             f"Drafts: {state['draft_dir']}", "Files:",
             *(f"- {path} ({_effect(state, path)})" for path in sorted(files))]
    if stage == routing.FINAL_STAGE:
        lines.append(f"Approving sets readiness 'approved' and the priority you give "
                     f"({', '.join(routing.PRIORITIES)}) on: {', '.join(state['ac_ids'])}")
        lines.append("To approve, answer 'approve -- priority: high' (or another level).")
    return "\n".join(lines)


def open_gate(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Gate step: write the question the run is about to wait at."""
    gate = routing.gate_id(stage)
    key = sha256_hex(f"{env.run_id}:{gate}")[:16]
    packet = HumanQuestion(
        id=f"int-{key}", work_item_id=f"work-{key}", question=_question(state, stage),
        choices=[Choice(id=name, label=name, consequences=_CONSEQUENCES[name])
                 for name in routing.choices(stage)],
        free_text_allowed=stage == routing.FINAL_STAGE, state_revision=0)
    env.store.save_interaction(env.run_id, packet)
    runtime.record_step(env.store, env.run_id, f"open_{gate}", "gate")
    return {"paused_at_gate": gate, "interaction_id": packet.id}


def gate(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Gate step: wait for the decision and apply it."""
    name = routing.gate_id(stage)
    decision = interrupt({"gate_id": name})
    runtime.record_step(env.store, env.run_id, name, "gate")
    update: dict[str, Any] = {"paused_at_gate": None,
                              "cancelled": decision["action"] == "cancel"}
    if decision["action"] == "force":
        update["route"] = "strategic"
    if stage == routing.FINAL_STAGE:
        update["priority"] = decision.get("priority")
    return update


_SENDER = "library-caller"


def checked(decision: Mapping[str, Any], gate: str) -> tuple[str, str | None]:
    """Return the offered action and, at the final gate, the priority.

    Raises:
        DecisionRefused: If the decision is not one the gate can take.
    """
    if not isinstance(decision, Mapping) or decision.get("gate_id") != gate:
        message = f"the run waits at {gate}; the decision must name that gate"
        raise DecisionRefused(message)
    stage = gate.removeprefix("gate_")
    action = decision.get("action")
    if action not in routing.choices(stage):
        message = f"{gate} offers {', '.join(routing.choices(stage))}; got {action!r}"
        raise DecisionRefused(message)
    priority = decision.get("priority")
    if stage != routing.FINAL_STAGE or action != "approve":
        return str(action), None
    if priority not in routing.PRIORITIES:
        message = (f"approving {gate} needs a priority: {', '.join(routing.PRIORITIES)}; "
                   "answer 'approve -- priority: high' or with another level")
        raise DecisionRefused(message)
    return str(action), str(priority)


def record_decision(
    env: RunEnv, gate: str, interaction_id: str, decision: Mapping[str, Any],
) -> dict[str, Any]:
    """Record the decision of the pending gate and return what the graph is resumed with.

    Raises:
        DecisionRefused: If it does not answer the pending gate, or the gate was already
            answered differently; nothing is changed then.
    """
    action, priority = checked(decision, gate)
    packet = env.store.load_interaction(env.run_id, interaction_id)
    if not isinstance(packet, HumanQuestion):
        message = f"the question of {gate} is not stored; nothing was recorded"
        raise DecisionRefused(message)
    waiting = WaitingPoint(
        interaction_id=interaction_id, gate_id=gate, choices=tuple(packet.choices),
        free_text_allowed=packet.free_text_allowed)
    answer = {"choice_id": action}
    if priority:
        answer["free_text"] = f"priority: {priority}"
    raw = {"run_id": env.run_id, "interaction_id": interaction_id,
           "expected_state_revision": 0, "actor": {"id": _SENDER, "kind": ActorKind.HUMAN.value},
           "response_schema_id": schema_ids.HUMAN_ANSWER, "response": answer}
    facts = RunFacts(env.run_id, issued=frozenset({interaction_id}))
    admission = admit(env.store, env.run_id, raw, lambda: check_answer(raw, waiting, facts))
    if admission.entry is None:
        raise DecisionRefused(admission.verdict.message)
    return {"action": action, "priority": priority}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Gates as question packets and interrupts. (#DK-900d-1)
# - 2026-12-25 [python-coder]: The final question says what to type. (#DK-900d-2)
# ====================================================================
