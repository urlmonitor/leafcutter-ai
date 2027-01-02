"""
MODULE: kernel.graphs.build_run.review_return.findings
GOAL: Who gets which serious finding of a review, the state of such a return, and the text the
    test writer or the coder is given.
BUSINESS CONTEXT: DK-900b-1-xviii. Findings are handed over word for word, never shortened.
ARCHITECTURE: The reviewer's contract says that a finding starts with <path>:<line>; that path
    alone decides. A finding on any test file belongs to the test writer, because the coder may
    write none, every other one to the coder: also one that names no file. A page has no test
    writer, so its author gets them all. The
    coder's latest draft is taken back before it is asked again, so it is shown as a diff, whose
    line numbers are the ones the findings name. "gate_stage" is REVIEW from the review until the
    next green check, so no other return takes the findings for a gate's answer.
    A finding is open until the next review has given its verdict. Until then it is in every
    request of its author, next to the answer of whichever gate sent the work back.
"""

# criterion: DK-900b-1-xviii
from __future__ import annotations

from collections.abc import Iterable, Mapping
import difflib
import logging
from pathlib import Path
from typing import Any

from kernel.graphs.build_run.state import GREEN_GATE, REVIEW, BuildState, RunEnv, drafted_files
from kernel.graphs.workspace_steps import models
from kernel.graphs.workspace_steps.tree import git_result, read_bytes
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.build_paths import is_test_path
from kernel.standalone_agent.families.review.finding import leading_path, spot

logger = logging.getLogger(__name__)

#: How many times a run sends findings back without asking; apart from the returns of the gates.
MAX_REVIEW_RETURNS = 2
CODE, TESTS = "code", "tests"
#: The way of a return through nodes that do nothing on it (turn.py).
TO_THE_TURN, TO_THE_TEST_WRITER = "to_the_turn", "to_the_test_writer"
#: The key of an author's request that holds its open findings.
OPEN = "open_review_findings"
_ASK = ("The code review has serious findings on {files}, and no review has judged a repair yet. "
        "Your new draft must repair each of them: keep what is right and give every file again, "
        "each in full. The findings, word for word:")
_DRAFT = ("This is what your latest draft changed. It is taken back, so your target files do not "
          "hold it. The line numbers of the findings are those of the new side of the draft the "
          "review saw; that is this one, unless you drafted again since.")


def _by_author(high: Iterable[str], state: BuildState) -> dict[str, list[str]]:
    """The findings for the coder and the ones for the test writer, each in the review's order."""
    names = _of_the_test_writer(state)
    page = profiles.is_page(state["requirement"])
    parts: dict[str, list[str]] = {CODE: [], TESTS: []}
    for finding in high:
        on_a_test = spot(finding, names) or is_test_path(leading_path(finding))
        parts[TESTS if on_a_test and not page else CODE].append(finding)
    return parts


def _of_the_test_writer(state: BuildState) -> list[str]:
    """The run's test files and the declared ones: the coder may write neither."""
    return [*state.get("test_files", []),
            *(path for path in state.get("declared", []) if path not in state["sources"])]


def _open(state: BuildState, author: str) -> list[str]:
    """The findings of this author that no review has judged a repair of."""
    return (state.get("review_findings") or {}).get(author, [])


def coder_is_asked(state: BuildState) -> bool:
    """Whether the kept draft is the one the coder's open findings are about.

    After the next green check it is a repair: tests that go back then keep it.
    """
    return state.get("gate_stage") == REVIEW and bool(_open(state, CODE))


def gate_answer(state: BuildState) -> tuple[str, ...]:
    """The key with the last answer of a code gate; none when the review sent the work back."""
    return () if state.get("gate_stage") == REVIEW else ("code_gate_answer",)


def going_back(state: BuildState, found: Mapping[str, list[str]]) -> dict[str, Any]:
    """The state every return needs, made by the run or chosen by a person.

    The coder gets its own redraft at the green check again: new tests may rightly fail.
    """
    return {"kept_files": drafted_files(state) if found[TESTS] else [],
            "redrafted": [gate for gate in state.get("redrafted", []) if gate != GREEN_GATE]}


def after_review(env: RunEnv, state: BuildState, high: list[str]) -> dict[str, Any]:
    """The state after a review with serious findings: a return, or a question when two are made."""
    found = _by_author(high, state)
    made = state.get("review_returns", 0)
    again = made < MAX_REVIEW_RETURNS
    logger.info("run %s: %d serious findings of the review for the coder, %d for the test writer; %s",
                env.run_id, len(found[CODE]), len(found[TESTS]),
                f"return {made + 1} of {MAX_REVIEW_RETURNS}" if again else "a person is asked")
    return {"gate_stage": REVIEW, "gate_passed": False, "gate_redraft": again, "tests_back": False,
            "review_findings": found, "review_way": TO_THE_TURN,
            "code_gate_answer": {"high_findings": list(high)},
            **({"review_returns": made + 1, **going_back(state, found)} if again else {})}


def _told(found: list[str], files: str) -> str:
    """The request and the findings, unchanged, as one text."""
    return "\n\n".join([_ASK.format(files=files), *found])


def _latest_change(env: RunEnv, state: BuildState) -> str:
    """The coder's latest draft as a diff against the committed files."""
    root = Path(state["workspace"])
    parts = [_DRAFT]
    for name in drafted_files(state):
        data = read_bytes(models.draft_of(env, "implement", state["code_attempt"], name))
        if data is None:
            continue  # no draft of the coder, for example the index a page brings along
        before = git_result(root, "show", f"HEAD:{name}")
        old = before.stdout.splitlines() if before.returncode == 0 else []
        new = data.decode("utf-8", errors="replace").splitlines()
        parts += difflib.unified_diff(old, new, f"a/{name}", f"b/{name}", lineterm="")
    return "\n".join(parts)


def for_the_test_writer(state: BuildState) -> dict[str, Any]:
    """The open findings on the tests, for every request until the next verdict."""
    found = _open(state, TESTS)
    return {OPEN: _told(found, "your test files")} if found else {}


def for_the_coder(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """The open findings on the code and the latest draft, for every request until the next verdict."""
    found = _open(state, CODE)
    if not found:
        return {}
    return {OPEN: _told(found, "your change"), "previous_code": _latest_change(env, state)}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: New module. (#DK-900b-1-xviii)
# - 2027-01-02 [python-coder]: A declared test file that was left alone is the test writer's too.
#   (#DK-900b-1-xix)
# - 2027-01-02 [python-coder]: So is every other test file, except on a page. (#DK-900b-1-xix)
# ====================================================================
