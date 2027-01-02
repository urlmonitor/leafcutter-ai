"""
MODULE: kernel.graphs.test_block.graph
GOAL: The graph of the test block, its public entry.
BUSINESS CONTEXT: DK-1300a-1. Any flow can hold the block.
ARCHITECTURE: build(env).compile() is a node of the surrounding graph. Compiled without a
    checkpointer of its own it uses the one of that graph, so a pause inside the block is a pause of
    the run and a finished step is not run again. The steps are tracked here, with the names the
    runs page knows; hand_back leaves no record, like the edge it stands for.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph

from kernel.graphs.run_list.tracking import tracked
from kernel.graphs.test_block import steps
from kernel.graphs.test_block.state import BlockInput, BlockOutput, BlockState
from kernel.graphs.workspace_steps.env import RunEnv


class _Node(Protocol):
    """A graph node: LangGraph reads the parameter name `state`."""

    def __call__(self, state: BlockState) -> dict[str, Any]: ...


def _bound(env: RunEnv, step: Callable[[RunEnv, BlockState], dict[str, Any]]) -> _Node:
    """Return the node that runs a step for this drive."""
    def node(state: BlockState) -> dict[str, Any]:
        return tracked(env.store, env.run_id, step.__name__, state, lambda: step(env, state))

    return node


def hand_back(state: BlockState) -> dict[str, Any]:
    """The written output: the accepted tests stay, a cancel hands back none."""
    return {"cancelled": False} if state["red_passed"] else {"cancelled": True, "test_files": []}


def _after_red(state: BlockState) -> str:
    """Hand back, redraft once on its own, or ask."""
    return "hand_back" if state["red_passed"] else steps.after_refusal(state)


def _after_decision(state: BlockState) -> str:
    """The node the person's choice names; a cancel hands back, no choice waits on."""
    if state["decision"] is None:
        return "red_decision"
    return steps.AFTER_ANSWER.get(state["decision"], "hand_back")


def build(env: RunEnv) -> StateGraph:
    """Return the block's graph for one drive, not yet compiled."""
    graph = StateGraph(BlockState, input_schema=BlockInput, output_schema=BlockOutput)
    for step in (steps.write_failing_tests, steps.red_gate, steps.open_red_gate,
                 steps.red_decision):
        graph.add_node(step.__name__, _bound(env, step))
    graph.add_node("hand_back", hand_back)
    graph.add_edge(START, "write_failing_tests")
    graph.add_edge("write_failing_tests", "red_gate")
    graph.add_conditional_edges(
        "red_gate", _after_red, ["hand_back", "write_failing_tests", "open_red_gate"])
    graph.add_edge("open_red_gate", "red_decision")
    graph.add_conditional_edges(
        "red_decision", _after_decision,
        ["red_gate", "write_failing_tests", "red_decision", "hand_back"])
    graph.add_edge("hand_back", END)
    return graph


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Public entry of the test block. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The graph holds the build run's own steps and is handed a drive
#   instead of two functions. (#DK-1300a-1)
# ====================================================================
