"""
MODULE: kernel.graphs.build_run.type_check
GOAL: What the green gate does with the findings of the pull request's type check: whom they go
    to, and who is told which of them.
BUSINESS CONTEXT: DK-900b-1-xx. Pull requests of build runs failed the type check on GitHub,
    because no step of the run looked at types.
ARCHITECTURE: Only the green gate checks types, those of the test files too. At the red gate a
    test may rightly name code that does not exist yet: mypy would report that, and the test
    writer could only repair it by making the test worse. A finding belongs to the author of its
    file. The coder comes first: its repair can settle what the tests are charged with.
    A return to the test writer takes the edge every return of the tests takes; after a person's
    choice the nodes before that edge are passed as after a review (review_return.turn).
"""

# criterion: DK-900b-1-xx
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kernel.graphs.build_run.review_return.findings import TO_THE_TEST_WRITER
from kernel.graphs.build_run.state import GREEN_GATE, BuildState, RunEnv, drafted_files
from kernel.graphs.workspace_steps import gates


def judge(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """The type check of everything the run drafted, as keys of the green gate's answer."""
    return gates.types(env, state, GREEN_GATE, [*drafted_files(state), *state["test_files"]])


def _of_the_tests(state: BuildState, findings: list[str]) -> list[str]:
    """The findings whose file is a test file of this run."""
    return [text for text in findings if text.partition(":")[0] in state["test_files"]]


def told(state: BuildState, *, tests: bool) -> dict[str, Any] | None:
    """The code gate's answer for one author: of the type findings only those on its own files."""
    answer = state.get("code_gate_answer")
    if not answer or not answer.get("types"):
        return answer
    mine = [text for text in answer["types"]
            if (text in _of_the_tests(state, answer["types"])) is tests]
    rest = {name: value for name, value in answer.items() if name != "types"}
    return {**rest, "types": mine} if mine else rest


def only_the_tests(state: BuildState, answer: Mapping[str, Any] | None) -> bool:
    """Whether type findings on test files are all a green check refused."""
    found = (answer or {}).get("types") or []
    return bool(found) and len(_of_the_tests(state, found)) == len(found) and (
        answer or {}).get("green") is True and (answer or {}).get("coverage_ok") is True and not (
        answer or {}).get("lint")


def decided(state: BuildState, update: dict[str, Any]) -> dict[str, Any]:
    """A person's choice; a redraft for types of tests alone goes to the test writer."""
    if (update["decision"] != "redraft" or state["gate_stage"] != GREEN_GATE
            or not only_the_tests(state, state.get("code_gate_answer"))):
        return update
    return {**update, "kept_files": drafted_files(state), "tests_unchecked": True,
            "review_way": TO_THE_TEST_WRITER}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: New module. (#DK-900b-1-xx)
# ====================================================================
