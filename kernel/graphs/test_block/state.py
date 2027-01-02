"""
MODULE: kernel.graphs.test_block.state
GOAL: The written input and output of the test block, and its private working keys.
BUSINESS CONTEXT: DK-1300a-1. The block reads no value of a surrounding flow other than
    its written input.
ARCHITECTURE: Input keys: requirement, workspace, findings, earlier_tests. Output keys:
    tests and cancelled. redrafted and decision are the block's own working keys. Plain
    JSON values only, so the state can be checkpointed.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from typing import Any, TypedDict

CHOICES = ("retry", "redraft", "cancel")


class TestBlockState(TypedDict, total=False):
    """Everything the test block knows."""

    __test__ = False  # not a pytest class

    requirement: Any
    workspace: str
    findings: list[str] | None
    earlier_tests: list[str] | None
    tests: list[str]
    cancelled: bool
    redrafted: bool
    decision: str | None


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: State of the test block. (#DK-1300a-1)
# ====================================================================
