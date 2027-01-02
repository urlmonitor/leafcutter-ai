"""
MODULE: kernel.graphs.build_run.state
GOAL: The checkpointed state of a build run and what every node is handed besides it.
BUSINESS CONTEXT: DK-900b-1. A continued run reads its state from the checkpoint.
ARCHITECTURE: The state holds plain JSON values only. requirement, red_gate_answer,
    code_gate_answer,
    test_files, changed_files and wrong_versions are the keys a model step may name as its
    context. RunEnv is rebuilt on every drive from the install root and is not checkpointed.
    What the run wrote into the workspace is not state: it is the ledger (tree.Ledger), which
    must be on disk before the write it describes.
"""

# criterion: DK-900b-1-v
# criterion: DK-900b-1-xvi
# criterion: DK-900b-1-xviii
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

from kernel.persistence.base import RunStorePort

AC_ROOT = "docs/acceptance-criteria"
#: Where an author may publish, below the workspace; the folder ignores itself in git and is
#: emptied right after each model step, so no gate or hook ever scans a draft.
DRAFTS = ".build-runs"
RED_GATE = "red_gate"
GREEN_GATE = "green_gate"
WRONG_CHECK = "wrong_version_check"
#: The stage of a review with serious findings (DK-900b-1-xviii); no gate node has this name.
REVIEW = "review"
RED_CHOICES = ("retry", "redraft", "cancel")
MERGE_STAGE = "merge"
MERGE_CHOICES = ("merge", "request_changes", "leave_open")


class BuildState(TypedDict, total=False):
    """Everything a build run knows about itself."""

    ac_id: str
    workspace: str
    settings_file: str | None
    branch: str
    record_path: str
    #: The stored record's fields the authors work from.
    requirement: dict[str, Any]
    #: Declared files of the requirement: all of them, and the ones that are not tests.
    declared: list[str]
    #: For a page (BO-3500e-3) both hold its one page; such a run has no test_files.
    sources: list[str]
    test_files: list[str]
    test_attempt: int
    red_runs: int
    red_passed: bool
    red_gate_answer: dict[str, Any] | None
    interaction_id: str | None
    decision: str | None
    changed_files: list[str]
    #: What the done mark could not do, in words for a person (ACD-600c-3).
    shortfalls: str
    #: The coder's drafts, the gates that can send the code back and their last answer.
    code_attempt: int
    green_runs: int
    check_runs: int
    gate_stage: str
    gate_passed: bool
    gate_redraft: bool
    redrafted: list[str]
    code_gate_answer: dict[str, Any] | None
    #: DK-900b-1-iii: the code_attempt the last green check judged, whether the green gate
    #: gave the tests back, whether it did so already in this run, and the drafted files to
    #: put back without a model call. A checkpoint of before holds none of them.
    checked_attempt: int
    tests_back: bool
    tests_redrafted: bool
    kept_files: list[str]
    #: DK-900b-1-v: the returns made (a checkpoint without it counts 1 when tests_redrafted
    #: is set, else 0) and whether no green check ran since the last return, so a check a
    #: person runs again is not taken for one.
    test_returns: int
    tests_unchecked: bool
    findings: list[str]
    review_attempt: int
    #: DK-900b-1-xviii: the serious findings of the last verdict per author ("code", "tests";
    #: empty after a verdict without any), the returns they made in this run and the stretch of
    #: the graph that is only passed on such a return.
    review_findings: dict[str, list[str]]
    review_returns: int
    review_way: str
    wrong_version_reply: dict[str, Any] | None
    wrong_version_attempt: int
    #: DK-900b-1-xvi, per folded wrong-version name: the alteration that went unnoticed with
    #: the test drafts it did so under, and of one prepared again both alterations.
    unnoticed: dict[str, dict[str, Any]]
    re_prepared: dict[str, Any]
    #: The opened pull request (merge watch); pr_head is the run's commit in it, for the merge
    #: question (BO-4600i-1-vii).
    pr_number: int
    pr_url: str
    pr_head: str
    watches: int
    merged: bool
    #: The merge question (BO-4600i-1-vii): the commit, target branch and checks asked about,
    #: the round, why the last answer did not end the run, whether a merge was called and not
    #: confirmed, the answer and how the run ended.
    merge_facts: dict[str, str]
    merge_round: int
    merge_note: str
    merge_unknown: bool
    merge_again: bool
    merge_answer: str
    merge_outcome: str


def drafted_files(state: BuildState) -> list[str]:
    """The files the coder drafted: the changed ones that are not tests."""
    tests = state.get("test_files", [])
    return [name for name in state.get("changed_files", []) if name not in tests]


@dataclass(frozen=True)
class RunEnv:
    """One drive of one run."""

    run_id: str
    install_root: Path
    store: RunStorePort
    run_dir: Path

    def work(self, name: str) -> Path:
        """Return a file of the run's own working folder, outside every workspace."""
        return self.run_dir / "work" / name


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: State of the build graph. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: State of the coder redraft after a failed gate. (#DK-900b-1)
# - 2026-12-26 [python-coder]: The pull request the merge watch reads. (#DK-900b-1-i)
# - 2026-12-28 [python-coder]: State of the merge question. (#BO-4600i-1-vii)
# - 2026-12-29 [python-coder]: State of the test redraft. (#DK-900b-1-iii)
# - 2026-12-29 [python-coder]: Count of the returns of the tests. (#DK-900b-1-v)
# - 2026-12-30 [python-coder]: What a page run leaves out. (#BO-3500e-3)
# - 2027-01-01 [python-coder]: State of the re-preparation of a wrong version. (#DK-900b-1-xvi)
# - 2027-01-01 [python-coder]: State of a return of serious review findings. (#DK-900b-1-xviii)
# ====================================================================
