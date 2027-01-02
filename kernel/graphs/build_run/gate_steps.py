"""
MODULE: kernel.graphs.build_run.gate_steps
GOAL: The red and green gates, the questions after a second failed gate and cancelling.
BUSINESS CONTEXT: DK-900b-1-ii. A failed red gate holds back every later step, redrafts the
    tests once with the gate's own answer and then asks a person: retry, redraft or cancel.
    A failed green gate does the same with the coder (ADR-084 amendment 1, rules 9.1 and 9.3).
    DK-900b-1-iii and DK-900b-1-v: a green gate that fails as the check before gives the tests
    back. DK-900b-1-vii: so does a wrong version no test catches. DK-900b-1-viii: so does new
    code that fixes some tests and leaves the rest failing as before, once the coder has used
    its own redraft. A run gives its tests back at most three times for all reasons together;
    after that a surviving wrong version asks. DK-900b-1-ix: a lint finding in a drafted
    Python file fails the gate that judges it, as the commit's lint check would. DK-900b-1-xx: so
    does a finding of the pull request's type check at the green gate (type_check). The red gate and
    its question are the steps of kernel.graphs.test_block.
ARCHITECTURE: The gates are the fast lane's own commands and their answers are recorded
    unchanged. Asking and waiting are two nodes, because the waiting node runs again when the
    run is continued. A library call proves nothing about who decided. Survivors reach the test
    writer through implement and green_gate: a new edge would refuse every stopped run.
"""

# criterion: DK-900b-1-v
# criterion: DK-900b-1-vii
# criterion: DK-900b-1-viii
# criterion: DK-900b-1-ix
# criterion: DK-900b-1-xvi
# criterion: DK-900b-1-xx
from __future__ import annotations

import ast
from collections.abc import Mapping
import json
import logging
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from kernel.contracts import ActorKind, HumanQuestion, schema_ids
from kernel.graphs import runtime
from kernel.graphs.build_run import existing_test_runs, re_preparation, type_check
from kernel.graphs.build_run.author_steps import for_the_test_block
from kernel.graphs.build_run.request import DecisionRefused
from kernel.graphs.build_run.state import (
    GREEN_GATE,
    MERGE_STAGE,
    RED_CHOICES,
    RED_GATE,
    WRONG_CHECK,
    BuildState,
    RunEnv,
    drafted_files,
)
from kernel.graphs.test_block import steps
from kernel.graphs.workspace_steps import gates
from kernel.graphs.workspace_steps.gates import ask, gate_id
from kernel.graphs.workspace_steps.tree import Ledger, git_result, read_bytes
from kernel.interaction.core import RunFacts, WaitingPoint, admit, check_answer

logger = logging.getLogger(__name__)

RED_ASKING, CODE_ASKING = "red_decision", "code_decision"
#: The nodes that write a question; a run that died in one has not asked it to its end.
ASKING_NODES = ("open_red_gate", "open_code_gate", "open_merge")
#: How many times a run may give its tests back to the test writer.
MAX_RETURNS = 3
_SENDER = "library-caller"
_CODE_CONSEQUENCES = {
    "retry": "The gate runs again on the same files.",
    "redraft": "The coder drafts the code again with the gate's answer.",
    "cancel": "The run ends, its own files are removed and the claim is released.",
}
_CODE_GATES = {
    GREEN_GATE: ("green_gate", "green_gate_failed", "the tests are not green"),
    WRONG_CHECK: ("wrong_version_check", "wrong_version_gate_failed",
                  "no test catches a wrong version"),
}


def red_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: the test block's red check, on this run's state."""
    return steps.red_gate(env, for_the_test_block(state))


def gate_result(
    state: BuildState, stage: str, passed: bool, answer: Mapping[str, Any],
) -> dict[str, Any]:
    """The state update of a gate that sends the code, or for a survivor the tests, back."""
    redrafted = state.get("redrafted", [])
    if stage == WRONG_CHECK and not passed:
        # Not when a person ran the check again on the same files. implement puts the kept
        # draft back, then green_gate gives the tests back.
        back = _returns(state) < MAX_RETURNS and not _wrong_check_failed(state)
        return {"gate_stage": stage, "gate_passed": False, "gate_redraft": back,
                "tests_back": False, "code_gate_answer": dict(answer),
                **({"kept_files": drafted_files(state)} if back else {})}
    redraft = not passed and stage not in redrafted
    return {"gate_stage": stage, "gate_passed": passed, "gate_redraft": redraft,
            "redrafted": [*redrafted, stage] if redraft else redrafted,
            "tests_back": False,
            "code_gate_answer": None if passed else dict(answer)}


def _failed_names(answer: Mapping[str, Any]) -> list[str]:
    """The tests that failed at a green check, or at a red one, old tests among them."""
    if "failing_tests" in answer:
        return list(answer["failing_tests"] or [])
    others = [*(answer.get("preexisting") or []), *(answer.get("inconclusive") or [])]
    return [entry["nodeid"] for entry in answer.get("red") or []] + [
        entry["nodeid"] for entry in others if entry.get("outcome") in ("FAILED", "ERROR")]


def _failures(answer: Mapping[str, Any] | None) -> list[tuple[str, str]] | None:
    """Each failed test with its signature; None when there is none or one has no signature.

    A test is told by its name without its file: the two checks may start pytest in different
    folders and then spell the file differently. The signature names the file in one spelling.
    """
    if not answer:
        return None
    signed = {error["nodeid"]: error["signature"] for error in answer.get("errors") or []}
    names = set(_failed_names(answer))
    if not names or not names <= signed.keys():
        return None
    return sorted((name.partition("::")[2], signed[name]) for name in names)


def _tree(path: str, text: str) -> str:
    """The syntax tree of a Python source as text; any other or unreadable source is its text."""
    if not path.endswith(".py"):
        return text
    try:
        return ast.dump(ast.parse(text))
    except (SyntaxError, ValueError):
        return text


def _more_than_comments(state: BuildState) -> bool:
    """Whether a drafted file is new or its syntax tree differs from the committed one."""
    root = Path(state["workspace"])
    for path in drafted_files(state):
        done = git_result(root, "show", f"HEAD:{path}")
        data = read_bytes(root / path)
        if done.returncode != 0 or data is None:
            return True
        if _tree(path, data.decode("utf-8", errors="replace")) != _tree(path, done.stdout):
            return True
    return False


def _last_check(state: BuildState) -> Mapping[str, Any] | None:
    """The answer of the check before; None after a green check that passed."""
    if not state.get("green_runs"):
        return state.get("red_gate_answer")
    return state.get("code_gate_answer") if state.get("gate_stage") == GREEN_GATE else None


def _returns(state: BuildState) -> int:
    """The returns made so far; a checkpoint of before counts one when it redrafted tests."""
    return int(state.get("test_returns", 1 if state.get("tests_redrafted") else 0))


def _tests_go_back(state: BuildState, answer: Mapping[str, Any], progress: bool = False) -> bool:
    """Whether new code, more than comments, failed as the check before.

    Exactly as before; with progress also when some tests now pass and the rest fail as before.
    """
    drafted = state.get("code_attempt", 0)
    # A checkpoint of before this rule does not say what its green check judged: no new code.
    judged = state.get("checked_attempt", drafted if state.get("green_runs") else 0)
    if drafted <= judged:
        return False
    now, before = _failures(answer), _failures(_last_check(state))
    if now is None or before is None:
        return False
    same = set(now) <= set(before) if progress else now == before
    return same and _more_than_comments(state)


def _new_tests_fail(state: BuildState, answer: Mapping[str, Any], redraft_left: bool) -> bool:
    """Whether the first check since a return fails a test and the coder has no redraft."""
    return bool(state.get("tests_unchecked")) and not redraft_left and bool(
        _failed_names(answer))


def _give_back(state: BuildState, answer: Mapping[str, Any], redraft_left: bool) -> bool:
    """Whether the failed green check gives the tests back: fewer than three returns so far.

    Without a redraft left of the coder, progress on the failing tests gives them back too.
    """
    if _returns(state) >= MAX_RETURNS:
        return False
    return (_tests_go_back(state, answer, progress=not redraft_left)
            or _new_tests_fail(state, answer, redraft_left))


def _return_of_tests(state: BuildState) -> dict[str, Any]:
    """The state update that gives the tests back and keeps the coder's draft."""
    return {"tests_back": True, "tests_redrafted": True, "tests_unchecked": True,
            "test_returns": _returns(state) + 1, "kept_files": drafted_files(state)}


def _wrong_check_failed(state: BuildState) -> bool:
    """Whether the last gate that ran is a wrong-version check that failed."""
    return state.get("gate_stage") == WRONG_CHECK and state.get("gate_passed") is False


def _survivors_wait(state: BuildState) -> bool:
    """Whether the kept draft was put back only to reach the test writer."""
    # The failed check stays in the state until a green check ran: without tests_unchecked
    # the new tests would go back unchecked again and again.
    return (_wrong_check_failed(state) and not state.get("tests_unchecked")
            and state.get("checked_attempt") == state.get("code_attempt"))


def green_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: every covering test passes, or survivors give the tests back unchecked."""
    Ledger(env.run_dir, Path(state["workspace"])).verify(GREEN_GATE)
    if _survivors_wait(state):
        return _return_of_tests(state)
    number = state.get("green_runs", 0) + 1
    findings = gates.lint(env, state, GREEN_GATE, drafted_files(state))
    types = type_check.judge(env, state)
    answer = {**gates.with_lint(
        gates.gate(env, state, GREEN_GATE, "verify_green_and_coverage"), findings), **types}
    passed = (answer.get("green") is True and answer.get("coverage_ok") is True
              and not findings and not types.get("types"))
    if passed:
        answer["existing_tests"] = existing_test_runs.observe(
            env, Path(state["workspace"]), drafted_files(state))
    runtime.record_step(env.store, env.run_id, GREEN_GATE, "code", attempt=number,
                        outcome="completed" if passed else "failed", output=answer)
    update = {"green_runs": number, "checked_attempt": state.get("code_attempt", 0),
              **gate_result(state, GREEN_GATE, passed, answer), "tests_unchecked": False}
    only_tests = type_check.only_the_tests(state, answer)
    back = not passed and (_returns(state) < MAX_RETURNS if only_tests
                           else _give_back(state, answer, update["gate_redraft"]))
    if back or only_tests:
        # At most three times per run, and the coder keeps its own redraft.
        update.update({**(_return_of_tests(state) if back else {}), "gate_redraft": False,
                       "redrafted": state.get("redrafted", [])})
    return update


def pending_stage(values: Mapping[str, Any], waiting: tuple[str, ...]) -> str | None:
    """The gate whose question the run waits at, or None."""
    if waiting == (RED_ASKING,):
        return RED_GATE
    if waiting == ("merge_decision",):
        return MERGE_STAGE
    return str(values["gate_stage"]) if waiting == (CODE_ASKING,) else None


# criterion: BO-2400a-4-vi
def _first_reason(answer: Mapping[str, Any]) -> str:
    """The first failing test and its error text, ahead of the cut answer; "" without one."""
    for error in answer.get("errors") or []:
        return f"First failing test {error['nodeid']}: {error['error']}\nGate answer: "
    return ""


def open_code_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: ask when the run may not send the code or the tests back once more."""
    stage = state["gate_stage"]
    node, code, what = _CODE_GATES[stage]
    given = state["code_gate_answer"] or {}
    what = gates.lint_reason(given) or gates.types_reason(given) or what
    twice = re_preparation.twice_text(state.get("re_prepared"), state["code_gate_answer"])
    return ask(
        env, state, stage=stage, node=node, code=code,
        number=state.get("green_runs", 0) + state.get("check_runs", 0),
        answer=given, consequences=_CODE_CONSEQUENCES,
        question=(f"The {node} failed again for {state['ac_id']}: {what}. "
                  f"{_first_reason(given)}"
                  f"{json.dumps(state['code_gate_answer'])[:1500]} {twice}"
                  "Retry the gate, redraft the code or cancel?"))


def open_red_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: the test block's question, on this run's state."""
    return steps.open_red_gate(env, for_the_test_block(state))


def red_decision(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: wait until the test block's question is decided; no decision never cancels.

    An answer saved before answers named their question counts for the waiting one.
    """
    block = for_the_test_block(state)
    asked = {"interaction_id": block["interaction_id"]}
    while True:
        answer = interrupt({"gate_id": steps.GATE_ID, **asked})
        if isinstance(answer, Mapping):
            answer = {**asked, **answer}
        update = steps.decided(env, block, answer)
        if update["decision"] is not None:
            return update


def code_decision(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: wait for the decision after a green gate or wrong-version failure."""
    asked = gate_id(state["gate_stage"])
    decision = interrupt({"gate_id": asked})
    runtime.record_step(env.store, env.run_id, asked, "gate",
                        attempt=state.get("green_runs", 0) + state.get("check_runs", 0))
    return type_check.decided(state, {"decision": decision["action"]})


def cancel_run(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: take the run's own files back, the claim among them.

    A file somebody changed since is left; a claim in such a record is still released.
    """
    ledger = Ledger(env.run_dir, Path(state["workspace"]))
    left = ledger.take_back("cancel_run", ledger.owned())
    record, released = state["record_path"], True
    if record in left:
        try:
            released = ledger.release_claim(record)
        except OSError as exc:
            logger.warning("run %s: the claim is not released: %s", env.run_id, exc)
            released = False
    runtime.record_step(env.store, env.run_id, "cancel_run", "code", output={
        "left": left, "gone": [path for path in left if ledger.current(path) is None],
        "claim_released": released, "record": record,
        "claim_staged": record in left and ledger.staged_claim(record)})
    return {}


def record_decision(
    env: RunEnv, asked: str, interaction_id: str, decision: Mapping[str, Any],
) -> dict[str, Any]:
    """Record the decision of the pending gate and return what the graph is resumed with.

    Raises:
        DecisionRefused: If it does not answer the pending gate, or the gate was already
            answered differently; nothing is changed then.
    """
    action = decision.get("action")
    if decision.get("gate_id") != asked or action not in RED_CHOICES:
        message = f"the run waits at {asked}, which offers {', '.join(RED_CHOICES)}"
        raise DecisionRefused(message)
    packet = env.store.load_interaction(env.run_id, interaction_id)
    if not isinstance(packet, HumanQuestion):
        message = f"the question of {asked} is not stored; nothing was recorded"
        raise DecisionRefused(message)
    waiting = WaitingPoint(
        interaction_id=interaction_id, gate_id=asked, choices=tuple(packet.choices),
        free_text_allowed=False)
    raw = {"run_id": env.run_id, "interaction_id": interaction_id,
           "expected_state_revision": 0, "actor": {"id": _SENDER, "kind": ActorKind.HUMAN.value},
           "response_schema_id": schema_ids.HUMAN_ANSWER, "response": {"choice_id": action}}
    facts = RunFacts(env.run_id, issued=frozenset({interaction_id}))
    admission = admit(env.store, env.run_id, raw, lambda: check_answer(raw, waiting, facts))
    if admission.entry is None:
        raise DecisionRefused(admission.verdict.message)
    return {"action": action, "interaction_id": interaction_id}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: A web draft is compared as text. (#BO-3500e-2)
# - 2026-12-25 12:00 [python-coder]: Gates and the red-gate failure question. (#DK-900b-1-ii)
# - 2026-12-25 18:00 [python-coder]: A failed green gate had no way out: one coder redraft,
#   then a question. (#DK-900b-1)
# - 2026-12-25 [python-coder]: The asking nodes are named for the answer entry. (#DK-900f-5)
# - 2026-12-28 [python-coder]: The merge question is a pending stage. (#BO-4600i-1-vii)
# - 2026-12-29 [python-coder]: A green gate failing as the check before gives the tests back
#   once. (#DK-900b-1-iii)
# - 2026-12-29 [python-coder]: The tests go back up to three times a run. (#DK-900b-1-v)
# - 2026-12-30 [python-coder]: The code gate's question names why the first test failed.
#   (#BO-2400a-4-vi)
# - 2026-12-30 [python-coder]: A surviving wrong version gives the tests back; the coder's
#   redraft could not make a weak test stronger. (#DK-900b-1-vii)
# - 2026-12-30 [python-coder]: Progress with the rest failing as before gives the tests back
#   once the coder's redraft is used. (#DK-900b-1-viii)
# - 2026-12-31 [python-coder]: A lint finding fails the red and green gate and goes back to
#   the author of the file. (#DK-900b-1-ix)
# - 2026-12-31 [python-coder]: The red gate's question holds the gate's refusal text.
#   (#TQ-500f-3-viii)
# - 2026-12-31 [python-coder]: A passed green gate also records the existing tests that use
#   the drafted files. (#DK-900b-1-xii)
# - 2027-01-01 [python-coder]: The code gate's question says a wrong version was prepared
#   twice and shows both alterations in full. (#DK-900b-1-xvi)
# - 2027-01-02 [python-coder]: The red gate and its question moved to the test block, what both
#   gates need to workspace_steps.gates. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: A saved answer without its question cancelled the run; it counts
#   for the waiting question, and no decision never cancels. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The green gate runs the type check of the pull request.
#   (#DK-900b-1-xx)
# ====================================================================
