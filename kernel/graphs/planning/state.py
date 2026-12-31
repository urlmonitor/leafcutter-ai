"""
MODULE: kernel.graphs.planning.state
GOAL: The checkpointed state of a planning run and what every node is handed besides it.
BUSINESS CONTEXT: DK-900d-1. A resumed run reads its state from the checkpoint; it never
    rebuilds it from git or the AC store (ADR-084 section 5.3).
ARCHITECTURE: The state holds plain JSON values only, so the checkpointer's strict serializer
    needs no further type. RunEnv is rebuilt on every drive from the install root and is not
    checkpointed. The keys request, classification, saved_artifacts, ac_index and
    product_truth_index are the ones a model step may name as its context.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

from kernel.persistence.base import RunStorePort

#: Where a run keeps its drafts, below its workspace; the folder ignores itself in git.
DRAFTS = ".planning-runs"


class PlanningState(TypedDict, total=False):
    """Everything a planning run knows about itself."""

    request: str
    component: str
    flow: str | None
    nodes: list[str]
    workspace: str
    settings_file: str | None
    branch: str
    ac_index: str
    product_truth_index: str
    route: str
    triage_parent: str | None
    existing_acs: list[str]
    classification: dict[str, Any]
    pt_outcome: str
    stages: list[str]
    stage_index: int
    #: Ids the run drafted, per stage and altogether.
    stage_ids: dict[str, list[str]]
    ac_ids: list[str]
    saved_artifacts: list[str]
    #: The current stage: what the author proposed, what the gate shows and saves (repository
    #: path to text, None for a removed file) and the digest of each file before the stage.
    proposals: dict[str, str]
    files: dict[str, str | None]
    #: Records the approval step left unapproved, as approve_acs.py reported them.
    held: list[dict[str, Any]]
    base: dict[str, str | None]
    draft_dir: str
    pre_pass: str | None
    paused_at_gate: str | None
    #: Set by the gate that was answered "edit" or "redraft": it goes back to the author, the
    #: text is what to change, and hand_backs counts the answers per stage. Absent in runs
    #: started before these choices existed.
    handed_back: bool
    feedback: str | None
    hand_backs: dict[str, int]
    #: Which attempt the stage's author is at, after a failed check (findings) or a hand-back
    #: (no findings).
    redraft: dict[str, Any] | None
    #: How often the run itself gave the drafts of a stage back to its author, per stage. Absent
    #: in runs started before it did.
    given_back: dict[str, int]
    check_findings: str
    #: What the last author, or the triage, noted besides its answer ("anomalies"), and why its
    #: drafts cannot be approved ('' when they can). Absent in runs that got no answer since.
    notes: list[str]
    unsettled: str
    interaction_id: str | None
    priority: str | None
    cancelled: bool


@dataclass(frozen=True)
class RunEnv:
    """One drive of one run."""

    run_id: str
    install_root: Path
    store: RunStorePort
    run_dir: Path

    def drafts(self, state: PlanningState) -> Path:
        """Return the run's draft folder in its workspace."""
        return Path(state["workspace"]) / DRAFTS / self.run_id


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: Notes and unsettled drafts. (#DK-900d-2-vii) (#DK-900d-1-viii)
# - 2026-12-30 [python-coder]: The run's own give-backs are counted. (#DK-900d-2-iv)
# - 2026-12-27 [python-coder]: State of a handed-back gate. (#DK-900d-3)
# - 2026-12-25 [python-coder]: State of the planning graph. (#DK-900d-1)
# ====================================================================
