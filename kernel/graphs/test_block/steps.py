"""
MODULE: kernel.graphs.test_block.steps
GOAL: The steps of the test block: write the failing tests, check that they are red, ask a person
    and wait for the answer.
BUSINESS CONTEXT: DK-900b-1-ii / DK-1300a-1. Refused tests are redrafted once with the gate's own
    answer; after that a person chooses retry, redraft or cancel. The build run runs these very
    functions.
ARCHITECTURE: Each function takes (env, state) and returns a state update. Asking and waiting are
    two steps, because the waiting one runs again when the run is continued. after_refusal() and
    AFTER_ANSWER are the block's rules of the way; a graph only adds where it goes on afterwards.
"""

# criterion: DK-900b-1-iv
# criterion: DK-900b-1-ix
# criterion: DK-900b-1-xviii
# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Mapping
import logging
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from kernel.graphs import runtime
from kernel.graphs.test_block.state import RED_GATE, BlockState
from kernel.graphs.workspace_steps import drafts, gates, models
from kernel.graphs.workspace_steps.env import CHOICES, RunEnv
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes

logger = logging.getLogger(__name__)

GATE_ID = gates.gate_id(RED_GATE)
#: The step a person's choice names; a cancel ends the block.
AFTER_ANSWER = {"retry": "red_gate", "redraft": "write_failing_tests"}
_REDRAFTS_WITHOUT_ASKING = 1
_CONSEQUENCES = {
    "retry": "The same test files are checked again; no model is called.",
    "redraft": "The test writer drafts the tests again with the gate's answer.",
    "cancel": "The run ends, its own files are removed and the claim is released.",
}
_REPAIR_ASK = ("Repair what the answer above shows is faulty, leave the rest as it is "
               "and give every file again, each in full.")


def _previous_tests(env: RunEnv, state: BlockState, node: str, attempt: int) -> str:
    """One text: the request, then each file of the latest draft as '### <path>' and its text.

    The drafts are read from the run's own folder; a file no longer there is left out.
    """
    parts = [_REPAIR_ASK]
    for name in state.get("test_files", []):
        data = read_bytes(models.draft_of(env, node, attempt - 1, name))
        if data is not None:
            parts.append(f"### {name}\n{data.decode('utf-8', errors='replace')}")
    return "\n".join(parts)


def _told(state: BlockState) -> tuple[str, ...]:
    """The keys that say why the tests are drafted again."""
    if not state.get("tests_back"):
        answer: tuple[str, ...] = ("red_gate_answer",)
    else:
        answer = () if state.get("code_gate_answer") is None else ("code_gate_answer",)
    return (*answer, *(("open_review_findings",) if state.get("open_review_findings") else ()))


def write_failing_tests(env: RunEnv, state: BlockState) -> dict[str, Any]:
    """Model step: the test writer proposes the tests; a redraft also gets the gate's answer.

    Tests the surrounding flow gives back are told its answer, any other redraft the red gate's;
    the kept code draft is taken back with the old tests. A redraft is also given the text of the
    previous draft's files.
    """
    node = "write_failing_tests"
    attempt = state.get("test_attempt", 0) + 1
    ledger = Ledger(env.run_dir, Path(state["workspace"]))
    if runtime.completed_step(env.store, env.run_id, node, attempt) is None:
        ledger.verify(node)
        if attempt > 1:
            drafts.take_back(ledger, node, [*state["test_files"], *state.get("kept_files", [])])
    keys: tuple[str, ...] = ("requirement",)
    seen: Mapping[str, Any] = state
    if attempt > 1:
        keys = ("requirement", *_told(state), "previous_tests")
        seen = {**state, "previous_tests": _previous_tests(env, state, node, attempt)}
    payload = models.run(env, seen, node, "test-writer", keys,
                         {**drafts.assignment(state), "targets": state["declared"]},
                         attempt=attempt)
    names = drafts.apply(env, state, node, attempt, list(payload["tests"]))
    return {"test_attempt": attempt, "test_files": names, "tests_back": False}


def red_gate(env: RunEnv, state: BlockState) -> dict[str, Any]:
    """Code step: the new tests must be red on the unchanged code."""
    Ledger(env.run_dir, Path(state["workspace"])).verify(RED_GATE)
    number = state.get("red_runs", 0) + 1
    findings = gates.lint(env, state, RED_GATE, state["test_files"])
    answer = gates.gate(env, state, RED_GATE, "verify_red_baseline")
    gate_passed = answer.get("gate_passed") is True
    passed = gate_passed and not findings
    recorded = gates.with_lint(answer, findings)
    runtime.record_step(env.store, env.run_id, RED_GATE, "code", attempt=number,
                        outcome="completed" if passed else "failed", output=recorded)
    if gate_passed and findings:
        # The errors of rightly red tests would be repaired otherwise.
        recorded = {"gate_passed": False, "reason": "lint_findings", "lint": findings}
    return {"red_runs": number, "red_passed": passed, "red_gate_answer": recorded}


def after_refusal(state: Mapping[str, Any]) -> str:
    """The step after a refused red check: the one redraft of the run, or the question."""
    return "write_failing_tests" if state["test_attempt"] <= _REDRAFTS_WITHOUT_ASKING \
        else "open_red_gate"


def open_red_gate(env: RunEnv, state: BlockState) -> dict[str, Any]:
    """Gate step: ask after the redrafted tests were not red either."""
    answer = state["red_gate_answer"] or {}
    reason = str(answer.get("reason") or "red_gate_failed")
    shown = gates.lint_reason(answer) or reason
    told = f"{answer['refusal']}. " if answer.get("refusal") else ""
    return gates.ask(
        env, state, stage=RED_GATE, node="red-gate", code=reason, number=state["red_runs"],
        answer=answer, consequences=_CONSEQUENCES,
        question=(f"The red gate failed again for {state['ac_id']}: {shown}. {told}Test files of the "
                  f"run: {', '.join(state['test_files'])}. Retry the gate, redraft the tests or "
                  "cancel?"))


def decided(env: RunEnv, state: BlockState, answer: object) -> dict[str, Any]:
    """The decision an answer {"action", "interaction_id"} makes at the question of the red check.

    Nothing is decided (None) by an action the question does not offer, by an answer that is none,
    nor by the answer to another question: after a stop LangGraph hands a block the answer it took
    before once more. An error here would be replayed in front of every later answer.
    """
    asked = state["interaction_id"]
    given: Mapping[str, Any] = answer if isinstance(answer, Mapping) else {}
    action = given.get("action")
    if action not in CHOICES or given.get("interaction_id") != asked:
        logger.warning("run %s: %s offers %s; %r decides nothing", env.run_id, asked,
                       ", ".join(CHOICES), answer)
        return {"decision": None}
    runtime.record_step(env.store, env.run_id, GATE_ID, "gate", attempt=state["red_runs"])
    return {"decision": action}


def red_decision(env: RunEnv, state: BlockState) -> dict[str, Any]:
    """Gate step: wait for the decision {"action", "interaction_id"}."""
    # A second interrupt here would hide the waiting step from who reads the checkpoint.
    return decided(env, state, interrupt(
        {"gate_id": GATE_ID, "interaction_id": state["interaction_id"]}))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Steps of the test block. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The first version took the test writer and the red check as plain
#   functions and never passed the check's answer on; the build run's own steps moved here.
#   (#DK-1300a-1)
# - 2027-01-02 [python-coder]: An answer the question does not offer cancelled; the block waits on.
#   (#DK-1300a-1)
# - 2027-01-02 [python-coder]: A process that died while asking again used the old answer for the new
#   question; an answer names its question. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: An answer that cannot be read raised, and its replay then refused
#   every later answer. (#DK-1300a-1)
# ====================================================================
