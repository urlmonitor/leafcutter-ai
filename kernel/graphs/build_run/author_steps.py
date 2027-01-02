"""
MODULE: kernel.graphs.build_run.author_steps
GOAL: The four model steps of the build: write the failing tests, implement, review and
    prepare the wrong versions.
BUSINESS CONTEXT: DK-900b-1 / DK-900b-1-ii. Only these steps cost anything. A role proposes;
    this code checks the workspace again and writes exactly the proposed files.
ARCHITECTURE: Each function takes (env, state) and returns a state update. The test writer's step
    is the one of kernel.graphs.test_block; for_the_test_block() is what it is handed.
    DK-900b-1-iii: implement puts a kept draft back without a model call.
    DK-900b-1-iv: a test writer asked again is given the text of its latest draft.
    BO-3500e-1: implement asks the author role the producer list names; no key means python-coder.
    BO-3500e-3: a page's author is the one of its folder, and it is given no tests.
    DK-900b-1-xvi: the preparer can be asked again for named versions, with the alteration
    it planted before.
    DK-900b-1-xviii: serious findings of the review go back to their author (review_return); the
    coder is then shown its latest draft as a diff.
"""

# criterion: DK-900b-1-iii
# criterion: BO-3500e-1
# criterion: BO-3500e-2
# criterion: BO-3500e-3
# criterion: DK-900b-1-xvi
# criterion: DK-900b-1-xviii
# criterion: DK-900b-1-xix
# criterion: DK-900b-1-xx
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from kernel.graphs import runtime
from kernel.graphs.build_run import scripts, type_check
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.review_return import findings
from kernel.graphs.build_run.state import AC_ROOT, BuildState, RunEnv
from kernel.graphs.test_block import steps
from kernel.graphs.test_block.state import BlockState
from kernel.graphs.workspace_steps import drafts, models
from kernel.graphs.workspace_steps.tree import Ledger
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.review import checklist

_FINDINGS = ("high_findings", "medium_findings")
#: One record per preparer reply that could not be used; only these call for a new reply.
REJECTED = "wrong_version_reply_rejected"
#: One record per check that cleared a stored wrong version; it also calls for a new reply.
RE_PREPARATION = "wrong_version_re_preparation"


def _ledger(env: RunEnv, state: BuildState) -> Ledger:
    return Ledger(env.run_dir, Path(state["workspace"]))


def _author_role(state: BuildState) -> str:
    """The author role of the requirement's producer; a state without the key is python-coder.

    Raises:
        StageStop: If the saved agent is no producer that is switched on.
    """
    agent = state["requirement"].get("assigned_agent", "python-coder")
    why = profiles.producer_refusal(agent)
    if why:
        raise StageStop("implement", kind="admission", code="requirement_not_producible",
                        remedy=f"{state['ac_id']} is {why}", restartable=False)
    if profiles.is_page(state["requirement"]):
        return str(profiles.page_author(state["sources"][0]))
    return profiles.PRODUCERS[agent]["role"]


def for_the_test_block(state: BuildState) -> BlockState:
    """The written input of the test block, and what its steps keep between two of them.

    The answer that gave the tests back is a check's; after the review the findings say it all.
    """
    given: dict[str, Any] = {name: value for name, value in state.items()
                             if name in BlockState.__annotations__ and name != "code_gate_answer"}
    if state.get("tests_back"):
        given.update({name: type_check.told(state, tests=True)
                      for name in findings.gate_answer(state)})
    return cast(BlockState, {**given, **findings.for_the_test_writer(state)})


def write_failing_tests(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the test block's, on this run's state."""
    return steps.write_failing_tests(env, for_the_test_block(state))


def _put_back(env: RunEnv, state: BuildState, node: str) -> dict[str, Any]:
    """Write the kept draft of the same attempt again; no model is called."""
    attempt = state["code_attempt"]
    names = drafts.apply(env, state, node, attempt, list(state["kept_files"]))
    return {"code_attempt": attempt, "kept_files": [],
            "changed_files": sorted({*state["test_files"], *names})}


def implement(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the producer's author proposes the change; a redraft also gets the gate's answer."""
    node = "implement"
    if state.get("kept_files") and not findings.coder_is_asked(state):
        return _put_back(env, state, node)
    attempt = state.get("code_attempt", 0) + 1
    ledger = _ledger(env, state)
    tests = state.get("test_files", [])
    if runtime.completed_step(env.store, env.run_id, node, attempt) is None:
        ledger.verify(node)
        if attempt > 1:
            drafts.take_back(ledger, node, [name for name in state["changed_files"]
                                            if name not in tests])
    page = profiles.is_page(state["requirement"])
    reviewed = findings.for_the_coder(env, state)
    keys = ("requirement", *(() if page else ("test_files",)),
            *(findings.gate_answer(state) if attempt > 1 else ()), *reviewed)
    seen = {**state, "code_gate_answer": type_check.told(state, tests=False), **reviewed}
    payload = models.run(env, seen, node, _author_role(state), keys, {
        **drafts.assignment(state), "targets": state["sources"],
        **({} if page else {"supplied_tests": tests})}, attempt=attempt)
    names = drafts.apply(env, state, node, attempt, list(payload["files"]))
    return {"code_attempt": attempt, "kept_files": [],
            "changed_files": sorted({*tests, *names})}


def review(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the reviewer judges the whole change; no verdict halts the run.

    Serious findings, and every line of the requirement that is not met, go back to their author,
    or to a person after two such returns.
    """
    node = "review"
    attempt = state.get("review_attempt", 0) + 1
    ledger = _ledger(env, state)
    ledger.verify(node)
    while _without_verdict(env, node, attempt):
        attempt += 1
    verdict = models.run(env, state, node, "pr-reviewer", ("requirement", "changed_files"),
                         {"ac": state["ac_id"], "base": "origin/main"}, attempt=attempt)
    if verdict.get("verdict_obtained") is not True:
        raise StageStop(node, kind="output_rejected", code="review_no_verdict",
                        model_called=False,
                        remedy=f"no review verdict: {verdict.get('message') or 'no reason'}")
    high, medium = (list(verdict.get(key) or []) for key in _FINDINGS)
    # A verdict recorded before the reviewer ticked off lines holds no list.
    answers = verdict.get("checklist") or []
    high += checklist.unmet(state["requirement"], answers)
    if high:
        return {"review_attempt": attempt, **findings.after_review(env, state, high)}
    return {"review_attempt": attempt, "findings": medium, "review_findings": {},
            "ticked": checklist.ticked(state["requirement"], answers)}


def _without_verdict(env: RunEnv, node: str, attempt: int) -> bool:
    """Whether that attempt already answered without a verdict, so a new one is wanted."""
    done = runtime.completed_step(env.store, env.run_id, node, attempt)
    if done is None:
        return False
    return (done.output or {}).get("payload", {}).get("verdict_obtained") is not True


def _owed(env: RunEnv, state: BuildState, node: str) -> list[Mapping[str, Any]]:
    """The wrong versions still to prepare; one already pinned to this work is replayed free."""
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.WV_WRITER, [
        "list", "--work-key", state["ac_id"], "--ac-ids", state["ac_id"],
        "--ac-root", str(root / AC_ROOT), "--test-root", str(root), "--base-ref", "HEAD"],
        cwd=root)
    listed = scripts.answer_of(node, scripts.WV_WRITER, done)
    if done.exit_code != 0 or listed.get("error") is not None:
        raise StageStop(node, kind="step_answer", code="wrong_version_list_failed",
                        remedy=f"the wrong versions cannot be listed: {listed.get('error')}",
                        step_answer=done.stdout)
    return list(listed.get("to_prepare") or [])


def prepare(
    env: RunEnv, state: BuildState, attempt: int,
    before: Mapping[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any] | None:
    """Ask the preparer for the owed wrong versions; None when nothing is owed, without a call.

    ``before`` (folded name -> alteration) gives each of those names the alteration planted
    before.
    """
    node = "prepare_wrong_versions"
    _ledger(env, state).verify(node)
    done = runtime.completed_step(env.store, env.run_id, node, attempt)
    owed: list[Mapping[str, Any]] = []
    if done is None:
        owed = _owed(env, state, node)
        if before is not None:
            owed = [{**item, "previous_alteration": before[key]}
                    if (key := item["name"].strip().casefold()) in before else item
                    for item in owed]
    if (done is None and not owed) or (done is not None and done.node_kind == "code"):
        return None
    return models.run(env, {**state, "wrong_versions": owed}, node, "test-breaker",
                      ("requirement", "wrong_versions"), {
                          "work_key": state["ac_id"], "requirement_ids": [state["ac_id"]],
                          "wrong_versions": owed}, attempt=attempt)


def preparer_attempt(env: RunEnv, state: BuildState) -> int:
    """Which reply is wanted: a new one after each new draft of the code and each unusable one."""
    again = sum(step.node_id in (REJECTED, RE_PREPARATION)
                for step in env.store.read_step_runs(env.run_id))
    return state.get("code_attempt", 1) + again


def prepare_wrong_versions(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the preparer replies the named wrong versions."""
    attempt = preparer_attempt(env, state)
    if state.get("re_prepared") and attempt == state.get("wrong_version_attempt"):
        return {}  # the checked reply holds more than the one recorded for a second preparation
    reply = prepare(env, state, attempt)
    if reply is None:
        runtime.record_step(env.store, env.run_id, "prepare_wrong_versions", "code",
                            attempt=attempt)
    return {"wrong_version_reply": reply, "wrong_version_attempt": attempt}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: The four model steps of the build route. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: A continued run reused the coder's first draft, so a
#   failed gate could never pass. (#DK-900b-1)
# - 2026-12-29 [python-coder]: Tests given back by the green gate; the coder's kept draft is
#   put back without a model call. (#DK-900b-1-iii)
# - 2026-12-29 [python-coder]: A test writer asked again is given the text of its latest
#   draft files as previous_tests. (#DK-900b-1-iv)
# - 2026-12-29 [python-coder]: implement reads the author role from the producer list; a state
#   without the agent (a run begun earlier) means python-coder. (#BO-3500e-1)
# - 2026-12-30 [python-coder]: A saved agent that is no producer is refused by name instead of
#   ending in a KeyError. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: implement asks a page's author without tests. (#BO-3500e-3)
# - 2027-01-01 [python-coder]: The preparer is asked again for a cleared wrong version.
#   (#DK-900b-1-xvi)
# - 2027-01-01 [python-coder]: Serious findings of the review ended the run for good; they go
#   back to the coder or the test writer. (#DK-900b-1-xviii)
# - 2027-01-02 [python-coder]: The test writer's step moved to the test block, what both authors
#   need to workspace_steps.drafts. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: A line of the requirement the reviewer calls not met is a serious
#   finding. (#DK-900b-1-xix)
# - 2027-01-02 [python-coder]: Each author is told the type findings on its own files only.
#   (#DK-900b-1-xx)
# ====================================================================
