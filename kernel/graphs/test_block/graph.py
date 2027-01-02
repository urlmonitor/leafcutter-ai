"""
MODULE: kernel.graphs.test_block.graph
GOAL: The compiled graph of the test block, its public entry.
BUSINESS CONTEXT: DK-1300a-1. Any flow can hold the block; the build run and a small flow
    get the same results from it.
ARCHITECTURE: draft -> check; a first refusal goes to redraft -> check; a second goes to
    ask -> wait; retry goes to check, redraft to redraft, cancel to cancel. Pause and
    continue use the checkpointer the caller passes.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from kernel.graphs.test_block.state import TestBlockState
from kernel.graphs.test_block.steps import after_check, after_wait, make_steps


def build(*, writer: Callable[..., list[str]], red_check: Callable[[list[str]], bool],
          checkpointer: Any = None) -> Any:
    """Compile the test block.

    Args:
        writer: (requirement, workspace, findings, earlier_tests) -> test files.
        red_check: Files -> True when the red check accepts them.
        checkpointer: The checkpointer that lets a paused run continue.

    Returns:
        The compiled graph.
    """
    graph = StateGraph(TestBlockState)
    for name, step in make_steps(writer, red_check).items():
        graph.add_node(name, step)
    graph.add_edge(START, "draft")
    graph.add_edge("draft", "check")
    graph.add_edge("redraft", "check")
    graph.add_edge("ask", "wait")
    graph.add_edge("cancel", END)
    graph.add_conditional_edges("check", after_check,
                                {"end": END, "redraft": "redraft", "ask": "ask"})
    graph.add_conditional_edges("wait", after_wait,
                                {"check": "check", "redraft": "redraft", "cancel": "cancel"})
    return graph.compile(checkpointer=checkpointer)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Public entry of the test block. (#DK-1300a-1)
# ====================================================================
