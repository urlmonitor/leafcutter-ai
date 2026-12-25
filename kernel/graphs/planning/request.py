"""
MODULE: kernel.graphs.planning.request
GOAL: What a planning run is asked and what it answers: the request, the outcome, the pending
    gate and the typed stops.
BUSINESS CONTEXT: DK-900d-1. The `run` command builds the request from subject ids and a JSON
    file (DK-900e-1), so a list may arrive where a tuple is named.
ARCHITECTURE: Data only; no I/O and no LangGraph.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


class PlanningRefused(ValueError):
    """A planning run cannot be started; nothing was written for it."""


class DecisionRefused(ValueError):
    """A decision does not answer the pending gate; nothing was changed."""


class StageStop(Exception):
    """A step stops the run; the driver records it as the run's failure."""

    def __init__(
        self, node: str, *, kind: str, code: str, remedy: str, step_answer: str | None = None,
        model_called: bool = False,
    ) -> None:
        """Keep what the failure record needs."""
        super().__init__(f"{node}: {remedy}")
        self.node, self.kind, self.code, self.remedy = node, kind, code, remedy
        self.step_answer, self.model_called = step_answer, model_called


@dataclass(frozen=True, init=False)
class PlanningRequest:
    """The request of one planning run."""

    text: str
    component: str
    flow: str | None
    nodes: tuple[str, ...]

    def __init__(
        self, *subject_ids: str, text: str = "", component: str = "", flow: str | None = None,
        nodes: Sequence[str] = (),
    ) -> None:
        """Check and keep the request.

        Args:
            subject_ids: None are taken: planning starts from a text, not from a record id.
            text: What the person wants.
            component: The component the requirements belong to.
            flow: A stored product-truth flow the analyst decomposes.
            nodes: The flow's nodes to decompose; all of them when empty.

        Raises:
            PlanningRefused: For a subject id, a missing text or component, or a wrong type.
        """
        if subject_ids:
            message = ("plan-feature takes no subject id; give the request as 'text' in the "
                       f"request file (got: {', '.join(map(str, subject_ids))})")
            raise PlanningRefused(message)
        if not isinstance(text, str) or not text.strip():
            message = "plan-feature needs a non-empty 'text'"
            raise PlanningRefused(message)
        if not isinstance(component, str) or not component.strip():
            message = "plan-feature needs a 'component'"
            raise PlanningRefused(message)
        if isinstance(nodes, str) or not all(isinstance(node, str) for node in nodes):
            message = "'nodes' must be a list of node ids"
            raise PlanningRefused(message)
        if flow is not None and not isinstance(flow, str):
            message = "'flow' must be a flow id"
            raise PlanningRefused(message)
        for name, value in (("text", text), ("component", component), ("flow", flow),
                            ("nodes", tuple(nodes))):
            object.__setattr__(self, name, value)


@dataclass(frozen=True)
class PendingGate:
    """The gate a run waits at."""

    gate_id: str
    stage: str
    choices: tuple[str, ...]
    paths: tuple[str, ...]
    """Repository-relative files the approval is about."""
    draft_dir: str
    """Where those files can be read as they would be saved."""
    interaction_id: str


@dataclass(frozen=True)
class PlanningOutcome:
    """How a run stands after it was driven."""

    run_id: str
    status: str
    gate: PendingGate | None
    usage_total: Mapping[str, int]
    held: tuple[Mapping[str, Any], ...] = ()
    """Records the final approval left unapproved, each with why."""


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Request, outcome and stop types of the planning run. (#DK-900d-1)
# ====================================================================
