"""
MODULE: kernel.persistence.run_view_fields
GOAL: The fields of a run record that the run list shows: subject, step list and criteria ids.
BUSINESS CONTEXT: BO-4600f-1 / BO-4600f-2. The runner records what the run is about and how far
    it is, so reading the list never derives it from the current route code.
ARCHITECTURE: RunRecord (kernel.persistence.base) inherits these; all optional, so a run
    recorded before them still loads.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from kernel.contracts.base import KernelModel

StepStatus = Literal[
    "done", "running", "waiting_human", "waiting_host", "pending", "skipped", "failed"]
ActorWord = Literal["human", "llm", "jev", "deterministic"]


class RunStep(BaseModel):
    """One step of a route run as a person follows it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: str
    actor_kind: ActorWord
    status: StepStatus = "pending"


class RunViewFields(KernelModel):
    """What the runner records for the run list."""

    subject: str | None = None
    steps: list[RunStep] | None = None
    """The steps on the path the run is on, in run order."""
    ac_ids: list[str] | None = None
    """[] means the run has no criteria; None means they were not recorded."""
    work_folder: str | None = None
    """The workspace folder the route works in, also one the workspace maker does not know."""
    route_fingerprint: str | None = None
    """The shape of the route graph the run started on (ADR-084 section 9.5)."""


VIEW_FIELDS = tuple(RunViewFields.model_fields)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: route_fingerprint, here for the same reason. (#DK-900f-2)
# - 2026-12-25 [python-coder]: Own module: base.py is at its size limit. (#BO-4600f-1)
#   (#BO-4600f-2)
# ====================================================================
