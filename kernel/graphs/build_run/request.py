"""
MODULE: kernel.graphs.build_run.request
GOAL: What goes into and comes out of a build run, and the exceptions that stop one.
BUSINESS CONTEXT: DK-900b-1. A run builds exactly one requirement and every stop names its
    real reason.
ARCHITECTURE: Data only; importable without LangGraph.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from kernel.graphs.workspace_steps.env import StageStop

__all__ = ["BuildOutcome", "BuildRefused", "BuildRequest", "DecisionRefused", "PendingGate",
           "StageStop"]


class BuildRefused(ValueError):
    """The run cannot be started or continued; nothing was changed."""


class DecisionRefused(ValueError):
    """A decision does not answer what the run waits for; nothing was changed."""


class BuildRequest:
    """One approved requirement to build."""

    def __init__(self, *subject_ids: str, **fields: object) -> None:
        """Take exactly one requirement id.

        Raises:
            ValueError: For none, more than one or an empty id.
            TypeError: For any further field.
        """
        if fields:
            message = f"a build request has no field {', '.join(sorted(fields))}"
            raise TypeError(message)
        if len(subject_ids) != 1 or not str(subject_ids[0]).strip():
            message = "a build run takes exactly one requirement id"
            raise ValueError(message)
        self.ac_id = str(subject_ids[0]).strip()


@dataclass(frozen=True)
class PendingGate:
    """A question the run waits at."""

    gate_id: str
    stage: str
    choices: tuple[str, ...]
    interaction_id: str


@dataclass(frozen=True)
class BuildOutcome:
    """How a run stands when a call returns."""

    run_id: str
    status: str
    gate: PendingGate | None
    usage_total: Mapping[str, int]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Request, outcome and stop types of the build run. (#DK-900b-1)
# - 2027-01-02 [python-coder]: StageStop moved to workspace_steps.env. (#DK-1300a-1)
# ====================================================================
