"""
MODULE: kernel.graphs.build_run.review_return.turn
GOAL: The way of a return through the build graph, and the question after the last one.
BUSINESS CONTEXT: DK-900b-1-xviii. A stopped run is continued only on the route it started on, so
    the return has no node or edge of its own.
ARCHITECTURE: The review's only edge leads to the changelog entry. A review with serious findings
    marks its way in "review_way"; the steps up to the wrong-version check then do nothing, write
    no record and call nothing, and from there the edges lead to the coder or to the question. The
    edge to the test writer starts at the green gate, so for findings on tests the coder's step and
    that gate are passed the same way.
"""

# criterion: DK-900b-1-xviii
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from kernel.graphs.build_run import gate_steps
from kernel.graphs.build_run.review_return.findings import (
    TESTS,
    TO_THE_TEST_WRITER,
    TO_THE_TURN,
    going_back,
)
from kernel.graphs.build_run.state import GREEN_GATE, REVIEW, WRONG_CHECK, BuildState, RunEnv

_Step = Callable[[RunEnv, BuildState], dict[str, Any]]

_PASSED = {
    TO_THE_TURN: ("changelog_entry", "stage_knowledge", "prepare_wrong_versions", WRONG_CHECK),
    TO_THE_TEST_WRITER: ("implement", GREEN_GATE),
}
_CONSEQUENCES = {
    "retry": "The green check and the review run again on the same files; the reviewer is called.",
    "redraft": "The findings go back once more to the coder, or to the test writer for the tests.",
    "cancel": "The run ends, its own files are removed and the claim is released.",
}


def passes(node: str, state: BuildState) -> bool:
    """Whether this node is only passed on the way back from the review."""
    return node in _PASSED.get(state.get("review_way") or "", ())


def passed(node: str, state: BuildState) -> dict[str, Any]:
    """The update of a passed node: nothing, or at the end of a stretch where to go from here."""
    if node == WRONG_CHECK:
        to_tests = state["gate_redraft"] and state["review_findings"][TESTS]
        return {"review_way": TO_THE_TEST_WRITER if to_tests else ""}
    if node == GREEN_GATE:
        return {"review_way": "", "tests_back": True}
    return {}


def under_way(state: BuildState) -> bool:
    """Whether the run is on its way back from the review; a page then takes the steps it leaves out otherwise."""
    return state.get("review_way") == TO_THE_TURN


def open_review_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: ask with every serious finding in full."""
    high = (state["code_gate_answer"] or {})["high_findings"]
    made = state.get("review_returns", 0)
    return gate_steps.ask(
        env, state, stage=REVIEW, node=REVIEW, code="review_findings",
        number=state.get("green_runs", 0), answer={"high_findings": high},
        consequences=_CONSEQUENCES,
        question=(f"The code review still has serious findings for {state['ac_id']} after its "
                  f"findings went back {made} times:\n\n" + "\n\n".join(high)
                  + "\n\nReview again, redraft with these findings or cancel?"))


def review_decision(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: wait for the decision; a redraft takes the same way as a return of the run."""
    update = gate_steps.code_decision(env, state)
    if update["decision"] != "redraft":
        return update
    found = state["review_findings"]
    return {**update, **going_back(state, found),
            "review_way": TO_THE_TEST_WRITER if found[TESTS] else ""}


_AT_THE_QUESTION: dict[str, _Step] = {
    "open_code_gate": open_review_gate, "code_decision": review_decision}


def instead(node: str, state: BuildState) -> _Step | None:
    """The function that runs in place of this node's own while the review asks."""
    return _AT_THE_QUESTION.get(node) if state.get("gate_stage") == REVIEW else None


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: New module. A conditional edge from the review would have changed
#   the route, and every run stopped before could no longer be continued. (#DK-900b-1-xviii)
# ====================================================================
