"""
MODULE: kernel.graphs.planning.routing
GOAL: The route table, the classification-outcome-to-stages mapping and the per-stage data of the
    planning route: which role authors it, what it is called and what its records are checked as.
BUSINESS CONTEXT: DK-900d-1 / ADR-084 section 1.4. Choosing the next step is code and calls no
    model.
ARCHITECTURE: Data and pure functions only; no I/O and no LangGraph. The stage order and the
    commit labels follow templates/workflows-js/plan-feature.js.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Stage:
    """One authoring stage."""

    role: str
    label: str
    """The stage's name in the commit subject."""
    truth_need: str = ""
    """The classification flag that calls for a product-truth stage ('' for an AC stage)."""
    rule_stage: str = ""
    """The --stage of requirement_rule_check.py for an AC stage."""


#: In the fixed order of a full run.
STAGES: dict[str, Stage] = {
    "mockdata": Stage("mock-data-author", "MOCK-DATA", truth_need="needs_mock_data"),
    "mockup": Stage("mockup-author", "MOCKUP", truth_need="needs_mockup"),
    "flow": Stage("flow-author", "FLOW", truth_need="needs_flow"),
    "po": Stage("product-owner", "PO", rule_stage="po"),
    "ba": Stage("business-analyst", "BA", rule_stage="ba"),
    "itpo": Stage("it-po", "IT-PO", rule_stage="itpo"),
    "test_design": Stage("test-designer", "TEST-DESIGN", rule_stage="test-design"),
}
#: The AC stages of each triage route.
ROUTES: dict[str, tuple[str, ...]] = {
    "strategic": ("po", "ba", "itpo", "test_design"),
    "behavioral": ("ba", "itpo", "test_design"),
    "technical": ("itpo", "test_design"),
}
FINAL_STAGE = "test_design"
COVERED = "covered"
PRIORITIES = ("critical", "high", "medium", "low")
#: The answers that hand a stage back to its author, with a feedback text.
EDIT, REDRAFT = "edit", "redraft"
HAND_BACK = (EDIT, REDRAFT)


class UnroutableRequest(ValueError):
    """The triage result names no route that has stages."""

    def __init__(self, route: str) -> None:
        """Build the message from the route."""
        super().__init__(f"the route {route!r} has no planning stages")


def planning_stages(route: str, classification: Mapping[str, Any]) -> tuple[str, ...]:
    """Return the authoring stages of a run, in order.

    Args:
        route: The triage route ('strategic', 'behavioral' or 'technical').
        classification: The classifier's answer; its `expected` flags choose the product-truth
            stages.

    Returns:
        tuple[str, ...]: Product-truth stages first, then the route's AC stages. A technical
            request with a new flow also gets the business analyst.

    Raises:
        UnroutableRequest: A ValueError, for a route without stages (also 'covered').
    """
    if route not in ROUTES:
        raise UnroutableRequest(route)
    expected = classification["expected"]
    truth = tuple(name for name, stage in STAGES.items()
                  if stage.truth_need and expected.get(stage.truth_need))
    criteria = ROUTES[route]
    if route == "technical" and "flow" in truth:
        criteria = ("ba", *criteria)
    return truth + criteria


def gate_id(stage: str) -> str:
    """Return the id of a stage's approval gate."""
    return f"gate_{stage}"


def choices(stage: str, *, edits_used_up: bool = False) -> tuple[str, ...]:
    """Return what a gate offers.

    Args:
        stage: The stage of the gate, or 'covered'.
        edits_used_up: The gate's limit on "edit" is reached: "redraft" takes its place, so
            the person can always hand the draft back.
    """
    if stage == COVERED:
        return ("force", "cancel")
    return ("approve", REDRAFT if edits_used_up else EDIT, "cancel")


def entry_node(state: Mapping[str, Any]) -> str:
    """Return the first node of the stage the run is at, or 'end' after the last one."""
    index = state["stage_index"]
    if index >= len(state["stages"]):
        return "end"
    stage = state["stages"][index]
    return "design_prepass" if stage == FINAL_STAGE else f"author_{stage}"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: Gates offer edit, or redraft once used up. (#DK-900d-3)
# - 2026-12-25 [python-coder]: Route and stage tables of the planning graph. (#DK-900d-1)
# ====================================================================
