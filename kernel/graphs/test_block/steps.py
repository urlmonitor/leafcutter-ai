"""
MODULE: kernel.graphs.test_block.steps
GOAL: The steps of the test block: test writer, red check, redraft, question, cancel.
BUSINESS CONTEXT: DK-1300a-1. Refused tests are redrafted once without asking; after a
    second refusal a person chooses retry, redraft or cancel.
ARCHITECTURE: make_steps binds the writer and the red check and returns plain step
    functions. Asking and waiting are two steps: the waiting step holds only the interrupt,
    so a continue runs nothing twice. No step reads a key outside the written input.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.types import interrupt

from kernel.graphs.test_block.state import CHOICES, TestBlockState

Step = Callable[[TestBlockState], dict[str, Any]]


def make_steps(writer: Callable[..., list[str]],
               red_check: Callable[[list[str]], bool]) -> dict[str, Step]:
    """Return the block's steps by node name."""

    def draft(state: TestBlockState) -> dict[str, Any]:
        tests = writer(state["requirement"], state["workspace"],
                       state.get("findings"), state.get("earlier_tests"))
        return {"tests": list(tests), "redrafted": False, "cancelled": False}

    def redraft(state: TestBlockState) -> dict[str, Any]:
        tests = writer(state["requirement"], state["workspace"],
                       state.get("findings"), state.get("tests"))
        return {"tests": list(tests), "redrafted": True}

    def check(state: TestBlockState) -> dict[str, Any]:
        return {"decision": "accepted" if red_check(state["tests"]) else "refused"}

    def ask(state: TestBlockState) -> dict[str, Any]:
        return {"decision": None}

    def wait(state: TestBlockState) -> dict[str, Any]:
        answer = interrupt({"question": "The red check refused the redrafted tests.",
                            "choices": list(CHOICES)})
        return {"decision": answer["action"]}

    def cancel(state: TestBlockState) -> dict[str, Any]:
        return {"tests": [], "cancelled": True}

    return {"draft": draft, "redraft": redraft, "check": check, "ask": ask,
            "wait": wait, "cancel": cancel}


def after_check(state: TestBlockState) -> str:
    """Route after the red check: accepted ends, the first refusal redrafts, then ask."""
    if state["decision"] == "accepted":
        return "end"
    return "ask" if state.get("redrafted") else "redraft"


def after_wait(state: TestBlockState) -> str:
    """Route after the person's answer."""
    return {"retry": "check", "redraft": "redraft"}.get(str(state["decision"]), "cancel")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Steps of the test block. (#DK-1300a-1)
# ====================================================================
