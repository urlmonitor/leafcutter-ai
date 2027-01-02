"""
MODULE: kernel.graphs.test_block.state
GOAL: The written input and output of the test block, and the values its steps keep for themselves.
BUSINESS CONTEXT: DK-1300a-1. The block reads no value of a surrounding flow other than its
    written input.
ARCHITECTURE: graph.build() gives LangGraph the three classes, so a value of the surrounding flow
    that is not in BlockInput never reaches a step, whatever its name. Plain JSON values only, so
    the state can be checkpointed.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from typing import Any, TypedDict

RED_GATE = "red_gate"


class BlockInput(TypedDict, total=False):
    """The written input. A first entry needs the first four keys; the rest is for a return."""

    ac_id: str
    #: The stored record's fields the test writer works from: component and criteria.
    requirement: dict[str, Any]
    workspace: str
    #: Every declared file of the requirement.
    declared: list[str]
    settings_file: str | None
    #: The earlier tests: their files. Their text is read from the run's own folder.
    test_files: list[str]
    #: The drafts and red checks this run has made so far. They number the records, and the one
    #: redraft without asking is one per run, not one per entry.
    test_attempt: int
    red_runs: int
    #: The surrounding flow gives the tests back.
    tests_back: bool
    #: The answer of the check that gave them back; left out when it was no check but the review.
    code_gate_answer: dict[str, Any] | None
    #: The findings of the review on the tests that no review has judged a repair of, as one text.
    #: Every draft is told them.
    open_review_findings: str | None
    #: The coder's draft the surrounding flow keeps and puts back itself. It is taken out of the
    #: workspace before the next draft: new tests are judged on the unchanged code.
    kept_files: list[str]


class BlockOutput(TypedDict, total=False):
    """The written output: accepted tests, or that the person cancelled."""

    #: The accepted tests; empty after a cancel. The files of a cancelled run stay in the
    #: workspace: the surrounding flow takes back what the run wrote.
    test_files: list[str]
    cancelled: bool
    test_attempt: int
    red_runs: int
    #: The last answer of the red check; the green check compares its failures with it.
    red_gate_answer: dict[str, Any] | None
    tests_back: bool


class BlockState(BlockInput, BlockOutput, total=False):
    """Everything the steps know: input, output and their own values."""

    red_passed: bool
    interaction_id: str | None
    decision: str | None


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: State of the test block. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The input holds everything a return of the tests carries today.
#   (#DK-1300a-1)
# ====================================================================
