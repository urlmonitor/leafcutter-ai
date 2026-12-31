"""
MODULE: kernel.graphs.planning.gate_steps
GOAL: The approval gates: ask in the run folder, wait at a LangGraph interrupt, check and
    record a decision once, apply it.
BUSINESS CONTEXT: DK-900d-1. A gate really stops the run. A library call proves nothing about
    who decided: the ledger entry names no verified channel; DK-900d-2 adds the verified answer.
ARCHITECTURE: Asking and waiting are two nodes, because the waiting node runs again when the run
    is continued. The question is a HumanQuestion packet, which `status` shows as pending. Its
    ids follow from the run, the gate and how often the draft was handed back, so asking again
    writes the same packet. "edit" and "redraft" hand the stage back to its author (graph.py).
    A draft that is still "unsettled" gets a question with the reason and without "approve".
"""

# criterion: DK-900d-1-viii
# criterion: DK-900d-2-vii
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from kernel.contracts import ActorKind, Choice, HumanQuestion, schema_ids
from kernel.contracts.base import sha256_hex
from kernel.graphs import runtime
from kernel.graphs.model_step_settings import load_edit_limit
from kernel.graphs.planning import routing
from kernel.graphs.planning.request import DecisionRefused
from kernel.graphs.planning.state import PlanningState, RunEnv
from kernel.interaction.core import RunFacts, WaitingPoint, admit, check_answer

_CONSEQUENCES = {
    "approve": "The listed files are saved and committed on the authoring branch.",
    "edit": "Answer 'edit -- <what to change>': the author drafts this stage again.",
    "redraft": ("Answer 'redraft -- <what to change>': the author drafts this stage again; "
                "the limit on 'edit' is reached."),
    "force": "The request is planned although triage found it covered.",
    "cancel": "The run ends; earlier saved stages stay.",
}


#: The most characters of one note of a drafting role, and of all of them, in a question.
_NOTE_CHARS, _NOTES_CHARS = 500, 3000


def _effect(state: PlanningState, path: str) -> str:
    """Whether approving a listed file adds it or touches a stored record."""
    return "new" if state["base"][path] is None else "changes a stored record"


def _notes(state: PlanningState, role: str) -> list[str]:
    """The notes of the role that drafted, one line each; none when it had none."""
    notes = [text for text in (" ".join(str(note).split()) for note in state.get("notes") or [])
             if text]
    if not notes:
        return []
    lines: list[str] = []
    for number, text in enumerate(notes):
        cut = text if len(text) <= _NOTE_CHARS else f"{text[:_NOTE_CHARS]} [shortened]"
        if sum(map(len, lines)) + len(cut) > _NOTES_CHARS:
            lines.append(f"({len(notes) - number} more notes are left out; the record of the "
                         "step in the run folder holds them all)")
            break
        lines.append(f"- {cut}")
    return [f"Notes of the {role}:", *lines]


def _files(state: PlanningState) -> list[str]:
    """Where the drafts lie and every file they are about."""
    return [f"Drafts: {state['draft_dir']}", "Files:",
            *(f"- {path} ({_effect(state, path)})" for path in sorted(state["files"]))]


def _unsettled(state: PlanningState, stage: str) -> str:
    """What the person is asked about drafts that lack what only a person can supply."""
    label = routing.STAGES[stage].label
    action = next(name for name in _offered(state, stage) if name in routing.HAND_BACK)
    return "\n".join([
        f"The {label} stage cannot be approved yet, for: {state['request']}",
        "The author was asked twice and the drafts still have this fault:", state["unsettled"],
        f"Answer '{action} -- <the files each requirement changes>' and the author drafts again "
        "with them, or 'cancel'.",
        *_files(state), *_notes(state, label)])


def _question(state: PlanningState, stage: str) -> str:
    """What the person is asked, naming every file it is about."""
    if stage == routing.COVERED:
        return "\n".join([
            "Triage found the request covered by "
            f"{', '.join(state.get('existing_acs', [])) or 'existing requirements'}. "
            "Plan it anyway ('force'), or 'cancel'?", *_notes(state, "triage")])
    if state.get("unsettled"):
        return _unsettled(state, stage)
    label = routing.STAGES[stage].label
    lines = [f"Approve the {label} stage of: {state['request']}", *_files(state)]
    if stage == routing.FINAL_STAGE:
        lines.append(f"Approving sets readiness 'approved' and the priority you give "
                     f"({', '.join(routing.PRIORITIES)}) on: {', '.join(state['ac_ids'])}")
        lines.append("To approve, answer 'approve -- priority: high' (or another level).")
    return "\n".join([*lines, *_notes(state, label)])


def _rounds(state: PlanningState, stage: str) -> int:
    """How often the person has handed this stage back."""
    return (state.get("hand_backs") or {}).get(stage, 0)


def _offered(state: PlanningState, stage: str) -> tuple[str, ...]:
    """What the gate of this stage offers now."""
    settings = state.get("settings_file")
    limit = load_edit_limit(Path(settings) if settings else None)
    found = routing.choices(stage, edits_used_up=_rounds(state, stage) >= limit)
    if stage != routing.COVERED and state.get("unsettled"):
        return tuple(name for name in found if name != "approve")
    return found


def open_gate(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Gate step: write the question the run is about to wait at."""
    gate = routing.gate_id(stage)
    rounds = _rounds(state, stage)
    # An answered question cannot be answered again: each round asks under its own id.
    asked = f"{env.run_id}:{gate}:{rounds}" if rounds else f"{env.run_id}:{gate}"
    key = sha256_hex(asked)[:16]
    packet = HumanQuestion(
        id=f"int-{key}", work_item_id=f"work-{key}", question=_question(state, stage),
        choices=[Choice(id=name, label=name, consequences=_CONSEQUENCES[name])
                 for name in _offered(state, stage)],
        free_text_allowed=stage != routing.COVERED, state_revision=0)
    env.store.save_interaction(env.run_id, packet)
    runtime.record_step(env.store, env.run_id, f"open_{gate}", "gate", attempt=rounds + 1)
    return {"paused_at_gate": gate, "interaction_id": packet.id}


def _handed_back(state: PlanningState, stage: str, feedback: str) -> dict[str, Any]:
    """What the author's next attempt starts from."""
    before = state.get("redraft") or {}
    attempt = before["attempt"] if before.get("stage") == stage else 1
    return {"handed_back": True, "feedback": feedback,
            "hand_backs": {**(state.get("hand_backs") or {}), stage: _rounds(state, stage) + 1},
            "redraft": {"stage": stage, "attempt": attempt + 1, "findings": ""}}


def gate(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Gate step: wait for the decision and apply it."""
    name = routing.gate_id(stage)
    decision = interrupt({"gate_id": name})
    runtime.record_step(env.store, env.run_id, name, "gate",
                        attempt=_rounds(state, stage) + 1)
    update: dict[str, Any] = {"paused_at_gate": None, "handed_back": False, "feedback": None,
                              "cancelled": decision["action"] == "cancel"}
    if decision["action"] in routing.HAND_BACK:
        return {**update, **_handed_back(state, stage, decision["feedback"])}
    if decision["action"] == "force":
        update["route"] = "strategic"
    if stage == routing.FINAL_STAGE:
        update["priority"] = decision.get("priority")
    return update


_SENDER = "library-caller"


def _feedback(action: str, decision: Mapping[str, Any]) -> str:
    """The text of an answer that hands the draft back; it may not be empty."""
    text = str(decision.get("feedback") or "").strip()
    if not text:
        message = (f"'{action}' needs a text saying what to change: answer "
                   f"'{action} -- <what to change>'")
        raise DecisionRefused(message)
    return text


def offered_choices(env: RunEnv, interaction_id: str) -> tuple[str, ...]:
    """Return the choices of the stored question a run waits at; none when it is not stored."""
    packet = env.store.load_interaction(env.run_id, interaction_id)
    offered = packet.choices if isinstance(packet, HumanQuestion) else ()
    return tuple(choice.id for choice in offered)


def checked(
    decision: Mapping[str, Any], gate: str, offered: tuple[str, ...],
) -> dict[str, str | None]:
    """Return the decision of a gate: the action, the priority and the feedback.

    Args:
        decision: {"gate_id", "action"} and what the action takes.
        gate: The gate the run waits at.
        offered: The choices of the gate's stored question.

    Raises:
        DecisionRefused: If the decision is not one the gate can take.
    """
    if not isinstance(decision, Mapping) or decision.get("gate_id") != gate:
        message = f"the run waits at {gate}; the decision must name that gate"
        raise DecisionRefused(message)
    stage = gate.removeprefix("gate_")
    action = decision.get("action")
    if action not in offered:
        message = f"{gate} offers {', '.join(offered)}; got {action!r}"
        raise DecisionRefused(message)
    found: dict[str, str | None] = {"action": str(action), "priority": None, "feedback": None}
    if action in routing.HAND_BACK:
        return {**found, "feedback": _feedback(str(action), decision)}
    priority = decision.get("priority")
    if stage != routing.FINAL_STAGE or action != "approve":
        return found
    if priority not in routing.PRIORITIES:
        message = (f"approving {gate} needs a priority: {', '.join(routing.PRIORITIES)}; "
                   "answer 'approve -- priority: high' or with another level")
        raise DecisionRefused(message)
    return {**found, "priority": str(priority)}


def record_decision(
    env: RunEnv, gate: str, interaction_id: str, decision: Mapping[str, Any],
) -> dict[str, Any]:
    """Record the decision of the pending gate and return what the graph is resumed with.

    Raises:
        DecisionRefused: If it does not answer the pending gate, or the gate was already
            answered differently; nothing is changed then.
    """
    packet = env.store.load_interaction(env.run_id, interaction_id)
    offered = offered_choices(env, interaction_id)
    if not isinstance(packet, HumanQuestion):
        message = f"the question of {gate} is not stored; nothing was recorded"
        raise DecisionRefused(message)
    found = checked(decision, gate, offered)
    waiting = WaitingPoint(
        interaction_id=interaction_id, gate_id=gate, choices=tuple(packet.choices),
        free_text_allowed=packet.free_text_allowed)
    answer = {"choice_id": found["action"]}
    if found["priority"]:
        answer["free_text"] = f"priority: {found['priority']}"
    if found["feedback"]:
        answer["free_text"] = found["feedback"]
    raw = {"run_id": env.run_id, "interaction_id": interaction_id,
           "expected_state_revision": 0, "actor": {"id": _SENDER, "kind": ActorKind.HUMAN.value},
           "response_schema_id": schema_ids.HUMAN_ANSWER, "response": answer}
    facts = RunFacts(env.run_id, issued=frozenset({interaction_id}))
    admission = admit(env.store, env.run_id, raw, lambda: check_answer(raw, waiting, facts))
    if admission.entry is None:
        raise DecisionRefused(admission.verdict.message)
    return found


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: A question shows the drafting role's notes. (#DK-900d-2-vii)
# - 2026-12-31 [python-coder]: Drafts without files are asked about, not approved. (#DK-900d-1-viii)
# - 2026-12-27 [python-coder]: A refused choice is answered with the stored question's choices. (#DK-900d-3)
# - 2026-12-27 [python-coder]: A gate hands its stage back with feedback; one question per
#   round. (#DK-900d-3)
# - 2026-12-25 [python-coder]: Gates as question packets and interrupts. (#DK-900d-1)
# - 2026-12-25 [python-coder]: The final question says what to type. (#DK-900d-2)
# ====================================================================
