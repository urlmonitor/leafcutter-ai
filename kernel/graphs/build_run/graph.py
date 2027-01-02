"""
MODULE: kernel.graphs.build_run.graph
GOAL: The build route graph: its nodes and the edges between them.
BUSINESS CONTEXT: DK-900b-1 / DK-900b-1-ii. Every edge reads typed state only; no edge calls
    a model.
ARCHITECTURE: One node per recorded step, so a checkpoint follows each of them.
    BO-3500e-3: a page run takes the same nodes without those of the tests; its green gate is the
    page check.
    DK-900b-1-xviii: serious findings of the review go back over the edges that exist
    (review_return.turn), so the shape of the route stays and a stopped run can be continued.
"""

# criterion: DK-900b-1-iii
# criterion: BO-3500e-3
# criterion: DK-900b-1-xviii
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph

from kernel.graphs.build_run import (
    author_steps,
    delivery_steps,
    finish_steps,
    gate_steps,
)
from kernel.graphs.build_run.merge_question import merge, question
from kernel.graphs.build_run.pages import gate as page_gate
from kernel.graphs.build_run.review_return import turn
from kernel.graphs.build_run.state import GREEN_GATE, REVIEW, BuildState, RunEnv
from kernel.graphs.run_list.tracking import tracked
from kernel.standalone_agent.families import profiles

_Step = Callable[[RunEnv, BuildState], dict[str, Any]]

#: The steps from the green gate to the merge watch, in order.
_LINE: tuple[_Step, ...] = (
    author_steps.implement, gate_steps.green_gate, author_steps.review,
    finish_steps.changelog_entry, finish_steps.stage_knowledge,
    author_steps.prepare_wrong_versions, finish_steps.wrong_version_check,
    finish_steps.mark_done, delivery_steps.commit, delivery_steps.catch_up_with_main,
    delivery_steps.push, delivery_steps.watch_merge,
)
_REDRAFTS_WITHOUT_ASKING = 1
#: Each gate that can send the code back, with the step that follows it when it passes.
_CODE_GATES = {"green_gate": "review", "wrong_version_check": "mark_done"}
#: The nodes that run another function when the requirement is a page.
_FOR_PAGES: dict[str, _Step] = {
    "green_gate": page_gate.green_gate, "open_code_gate": page_gate.open_code_gate}


class _Node(Protocol):
    """A graph node: LangGraph reads the parameter name `state`."""

    def __call__(self, state: BuildState) -> dict[str, Any]: ...


def _bound(env: RunEnv, step: _Step) -> _Node:
    """Return the node that runs a step for this drive."""
    def node(state: BuildState) -> dict[str, Any]:
        name = step.__name__
        if turn.passes(name, state):
            return turn.passed(name, state)
        page = profiles.is_page(state.get("requirement") or {})
        chosen = turn.instead(name, state) or (_FOR_PAGES.get(name, step) if page else step)
        return tracked(env.store, env.run_id, name, state, lambda: chosen(env, state))

    return node


def _after_context(state: BuildState) -> str:
    """Tests first, or the page at once: a page has none."""
    return "implement" if profiles.is_page(state["requirement"]) else "write_failing_tests"


def _after_knowledge(state: BuildState) -> str:
    """Wrong versions for the tests, or the done mark at once: a page has no tests to try."""
    page = profiles.is_page(state["requirement"]) and not turn.under_way(state)
    return "mark_done" if page else "prepare_wrong_versions"


def _after_red(state: BuildState) -> str:
    """Go on, redraft once on its own, or ask."""
    if state["red_passed"]:
        return "implement"
    return "write_failing_tests" if state["test_attempt"] <= _REDRAFTS_WITHOUT_ASKING \
        else "open_red_gate"


def _after_decision(state: BuildState) -> str:
    """The node the person's choice names."""
    return {"retry": "red_gate", "redraft": "write_failing_tests"}.get(
        str(state["decision"]), "cancel_run")


def _after_code_gate(state: BuildState) -> str:
    """Go on, give the tests back once, give the coder its one redraft, or ask."""
    if state["gate_passed"]:
        return _CODE_GATES[state["gate_stage"]]
    if state.get("tests_back"):
        return "write_failing_tests"
    return "implement" if state["gate_redraft"] else "open_code_gate"


def _after_code_decision(state: BuildState) -> str:
    """The node the person's choice names; a review again starts at the green gate."""
    stage = GREEN_GATE if state["gate_stage"] == REVIEW else state["gate_stage"]
    return {"retry": stage, "redraft": "implement"}.get(
        str(state["decision"]), "cancel_run")


def _after_watch(state: BuildState) -> str:
    """End on a confirmed merge, ask once the checks have finished, else keep watching."""
    if state["merged"]:
        return END
    return "open_merge" if state.get("merge_facts") else "watch_merge"


def _after_merge(state: BuildState) -> str:
    """Ask again, end with an outcome, else wait for the checks that run again."""
    if state.get("merge_again"):
        return "open_merge"
    return END if state.get("merge_outcome") else "watch_merge"


def build_graph(env: RunEnv) -> StateGraph:
    """Return the build graph of one drive, not yet compiled."""
    graph = StateGraph(BuildState)
    for step in (finish_steps.assemble_context, author_steps.write_failing_tests,
                 gate_steps.red_gate, gate_steps.open_red_gate, gate_steps.red_decision,
                 gate_steps.open_code_gate, gate_steps.code_decision, gate_steps.cancel_run,
                 question.open_merge, merge.merge_decision, merge.merge_pull_request, *_LINE):
        graph.add_node(step.__name__, _bound(env, step))
    graph.add_edge(START, "assemble_context")
    graph.add_conditional_edges(
        "assemble_context", _after_context, ["write_failing_tests", "implement"])
    graph.add_edge("write_failing_tests", "red_gate")
    graph.add_conditional_edges(
        "red_gate", _after_red, ["implement", "write_failing_tests", "open_red_gate"])
    graph.add_edge("open_red_gate", "red_decision")
    graph.add_conditional_edges(
        "red_decision", _after_decision, ["red_gate", "write_failing_tests", "cancel_run"])
    graph.add_edge("cancel_run", END)
    for first, second in zip(_LINE, _LINE[1:], strict=False):
        if first.__name__ not in (*_CODE_GATES, "stage_knowledge"):
            graph.add_edge(first.__name__, second.__name__)
    graph.add_conditional_edges(
        "stage_knowledge", _after_knowledge, ["prepare_wrong_versions", "mark_done"])
    for gate, following in _CODE_GATES.items():
        tests = ["write_failing_tests"] if gate == "green_gate" else []
        graph.add_conditional_edges(
            gate, _after_code_gate, [following, "implement", *tests, "open_code_gate"])
    graph.add_edge("open_code_gate", "code_decision")
    graph.add_conditional_edges(
        "code_decision", _after_code_decision, [*_CODE_GATES, "implement", "cancel_run"])
    graph.add_conditional_edges("watch_merge", _after_watch, ["watch_merge", "open_merge", END])
    graph.add_edge("open_merge", "merge_decision")
    graph.add_edge("merge_decision", "merge_pull_request")
    graph.add_conditional_edges(
        "merge_pull_request", _after_merge, ["open_merge", "watch_merge", END])
    return graph


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: The build graph. (#DK-900b-1) (#DK-900b-1-ii)
# - 2026-12-25 18:00 [python-coder]: Edges back to the coder from the green gate and the
#   wrong-version check. (#DK-900b-1)
# - 2026-12-25 [python-coder]: Every node records its step. (#BO-4600f-1)
# - 2026-12-28 [python-coder]: The merge question after the watch. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: Back to the watch while checks run again. (#BO-4600i-1-vii)
# - 2026-12-29 [python-coder]: The green gate can give the tests back once. (#DK-900b-1-iii)
# - 2026-12-30 [python-coder]: A page run leaves out the tests and the wrong versions. A run
#   stopped before is refused, because the edges changed. (#BO-3500e-3)
# - 2027-01-01 [python-coder]: Serious findings of the review go back to their author without a
#   new edge. (#DK-900b-1-xviii)
# ====================================================================
