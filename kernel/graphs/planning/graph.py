"""
MODULE: kernel.graphs.planning.graph
GOAL: The planning route graph: its nodes and the edges between them.
BUSINESS CONTEXT: DK-900d-1 / ADR-084 section 1.4. Every edge reads typed state only; no edge
    calls a model.
ARCHITECTURE: One node per recorded step, so the checkpoint is taken after each of them. Every
    stage of the table gets its nodes; the run's `stages` decide which are walked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from kernel.graphs.planning import (
    author_steps,
    gate_steps,
    routing,
    save_steps,
    start_steps,
)
from kernel.graphs.planning.checks import step as check_step
from kernel.graphs.planning.state import PlanningState, RunEnv
from kernel.graphs.run_list.tracking import tracked

_STAGE_STEPS: tuple[tuple[str, Callable[..., dict[str, Any]]], ...] = (
    ("author", author_steps.author), ("check", check_step.check),
    ("open_gate", gate_steps.open_gate), ("gate", gate_steps.gate), ("save", save_steps.save),
)


class _Node(Protocol):
    """A graph node: LangGraph reads the parameter name `state`."""

    def __call__(self, state: PlanningState) -> dict[str, Any] | Command[Any]: ...


def _bound(env: RunEnv, step: Callable[..., dict[str, Any]], *stage: str) -> _Node:
    """Return the node that runs a step for this drive."""
    def node(state: PlanningState) -> dict[str, Any] | Command[Any]:
        update = tracked(env.store, env.run_id, step.__name__, state,
                         lambda: step(env, state, *stage), *stage)
        # A gate that hands its stage back goes to the author. Not an edge of the graph: the
        # route fingerprint stays, so runs already started can still be resumed.
        if update.get("handed_back") and step is gate_steps.gate:
            return Command(goto=f"author_{stage[0]}", update=update)
        return update

    return node


def _next_stage(state: PlanningState) -> str:
    """The first node of the stage the run is at, or the end."""
    name = routing.entry_node(state)
    return END if name == "end" else name


def _add_stage(graph: StateGraph, env: RunEnv, stage: str, targets: list[str]) -> None:
    """Add one stage: author, check, gate, save."""
    for prefix, step in _STAGE_STEPS:
        graph.add_node(f"{prefix}_{stage}", _bound(env, step, stage))
    graph.add_edge(f"author_{stage}", f"check_{stage}")
    graph.add_edge(f"check_{stage}", f"open_gate_{stage}")
    graph.add_edge(f"open_gate_{stage}", f"gate_{stage}")
    approved = f"save_{stage}"
    if stage == routing.FINAL_STAGE:
        graph.add_node("design_prepass", _bound(env, author_steps.design_prepass, stage))
        graph.add_edge("design_prepass", f"author_{stage}")
        graph.add_node("approve_acs", _bound(env, save_steps.approve, stage))
        graph.add_edge("approve_acs", approved)
        approved = "approve_acs"
    graph.add_conditional_edges(
        f"gate_{stage}",
        lambda state: END if state["cancelled"] or state.get("handed_back") else approved,
        [approved, END])
    graph.add_conditional_edges(f"save_{stage}", _next_stage, targets)


def build_planning_graph(env: RunEnv) -> StateGraph:
    """Return the planning graph of one drive, not yet compiled."""
    graph = StateGraph(PlanningState)
    for name, step in (("start_run", start_steps.start_run), ("triage", start_steps.triage),
                       ("route", start_steps.route), ("classify", start_steps.classify),
                       ("choose_stages", start_steps.choose_stages)):
        graph.add_node(name, _bound(env, step))
    covered = routing.COVERED
    graph.add_node("open_gate_covered", _bound(env, gate_steps.open_gate, covered))
    graph.add_node("gate_covered", _bound(env, gate_steps.gate, covered))
    graph.add_edge(START, "start_run")
    graph.add_edge("start_run", "triage")
    graph.add_edge("triage", "route")
    graph.add_conditional_edges(
        "route", lambda state: "open_gate_covered" if state["route"] == covered else "classify",
        ["open_gate_covered", "classify"])
    graph.add_edge("open_gate_covered", "gate_covered")
    graph.add_conditional_edges(
        "gate_covered", lambda state: END if state["cancelled"] else "classify",
        ["classify", END])
    graph.add_edge("classify", "choose_stages")
    targets = [*(f"author_{name}" for name in routing.STAGES if name != routing.FINAL_STAGE),
               "design_prepass", END]
    graph.add_conditional_edges("choose_stages", _next_stage, targets)
    for stage in routing.STAGES:
        _add_stage(graph, env, stage, targets)
    return graph


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: A handed-back gate goes to the author by Command. (#DK-900d-3)
# - 2026-12-25 [python-coder]: The planning graph. (#DK-900d-1)
# - 2026-12-25 [python-coder]: Every node records its step. (#BO-4600f-1)
# ====================================================================
