"""
MODULE: kernel.graphs.build_run.author_steps
GOAL: The four model steps of the build: write the failing tests, implement, review and
    prepare the wrong versions.
BUSINESS CONTEXT: DK-900b-1 / DK-900b-1-ii. Only these steps cost anything. A role proposes;
    this code checks the workspace again and writes exactly the proposed files.
ARCHITECTURE: Each function takes (env, state) and returns a state update. A redraft first
    takes back the previous draft's files: the test writer may not replace an existing file.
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
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.build_run import models, scripts
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.review_return import findings
from kernel.graphs.build_run.state import AC_ROOT, BuildState, RunEnv
from kernel.graphs.build_run.tree import Ledger, read_bytes
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.build_paths import is_permitted

_FINDINGS = ("high_findings", "medium_findings")
#: One record per preparer reply that could not be used; only these call for a new reply.
REJECTED = "wrong_version_reply_rejected"
#: One record per check that cleared a stored wrong version; it also calls for a new reply.
RE_PREPARATION = "wrong_version_re_preparation"
_REPAIR_ASK = ("Repair what the answer above shows is faulty, leave the rest as it is "
               "and give every file again, each in full.")


def _ledger(env: RunEnv, state: BuildState) -> Ledger:
    return Ledger(env.run_dir, Path(state["workspace"]))


def _assignment(state: BuildState) -> dict[str, Any]:
    """What both build specialists are given about the requirement."""
    requirement = state["requirement"]
    return {"ac": state["ac_id"], "component": requirement["component"],
            "criteria": requirement["criteria"]}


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


def _apply(env: RunEnv, state: BuildState, node: str, attempt: int,
           names: list[str]) -> list[str]:
    """Write the proposed files into the workspace, after checking it again."""
    ledger = _ledger(env, state)
    ledger.verify(node)
    for name in names:
        data = read_bytes(models.draft_of(env, node, attempt, name))
        if data is None:
            raise StageStop(node, kind="output_rejected", code="proposal_missing",
                            remedy=f"the proposal names {name} but holds no such file")
        if not is_permitted(Path(state["workspace"]), name):
            raise StageStop(node, kind="output_rejected", code="proposal_not_permitted",
                            remedy=f"no role may propose {name}")
        ledger.write(node, name, data)
    return sorted(names)


def _take_back(ledger: Ledger, node: str, paths: list[str]) -> None:
    """Remove the previous draft before the next one, unless someone else changed it."""
    left = ledger.take_back(node, paths)
    if left:
        raise StageStop(node, kind="workspace", code="run_files_changed", remedy=(
            f"the earlier draft was changed by someone else: {', '.join(left)}"))


def _previous_tests(env: RunEnv, state: BuildState, node: str, attempt: int) -> str:
    """One text: the request, then each file of the latest draft as '### <path>' and its text.

    The drafts are read from the run's own folder; a file no longer there is left out.
    """
    parts = [_REPAIR_ASK]
    for name in state.get("test_files", []):
        data = read_bytes(models.draft_of(env, node, attempt - 1, name))
        if data is not None:
            parts.append(f"### {name}\n{data.decode('utf-8', errors='replace')}")
    return "\n".join(parts)


def write_failing_tests(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the test writer proposes the tests; a redraft also gets the gate's answer.

    Tests given back by the green gate are told that gate's answer, any other redraft the red
    gate's; the kept code draft is taken back with the old tests. A redraft is also given the
    text of the previous draft's files.
    """
    node = "write_failing_tests"
    attempt = state.get("test_attempt", 0) + 1
    ledger = _ledger(env, state)
    if runtime.completed_step(env.store, env.run_id, node, attempt) is None:
        ledger.verify(node)
        if attempt > 1:
            _take_back(ledger, node, [*state["test_files"], *state.get("kept_files", [])])
    told = findings.gate_answer(state) if state.get("tests_back") else ("red_gate_answer",)
    keys: tuple[str, ...] = ("requirement",)
    seen: Mapping[str, Any] = state
    if attempt > 1:
        reviewed = findings.for_the_test_writer(state)
        keys = ("requirement", *told, *reviewed, "previous_tests")
        seen = {**state, **reviewed,
                "previous_tests": _previous_tests(env, state, node, attempt)}
    payload = models.run(env, seen, node, "test-writer", keys,
                         {**_assignment(state), "targets": state["declared"]}, attempt=attempt)
    names = _apply(env, state, node, attempt, list(payload["tests"]))
    return {"test_attempt": attempt, "test_files": names, "tests_back": False}


def _put_back(env: RunEnv, state: BuildState, node: str) -> dict[str, Any]:
    """Write the kept draft of the same attempt again; no model is called."""
    attempt = state["code_attempt"]
    names = _apply(env, state, node, attempt, list(state["kept_files"]))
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
            _take_back(ledger, node, [name for name in state["changed_files"]
                                      if name not in tests])
    page = profiles.is_page(state["requirement"])
    reviewed = findings.for_the_coder(env, state)
    keys = ("requirement", *(() if page else ("test_files",)),
            *(findings.gate_answer(state) if attempt > 1 else ()), *reviewed)
    payload = models.run(env, {**state, **reviewed}, node, _author_role(state), keys, {
        **_assignment(state), "targets": state["sources"],
        **({} if page else {"supplied_tests": tests})}, attempt=attempt)
    names = _apply(env, state, node, attempt, list(payload["files"]))
    return {"code_attempt": attempt, "kept_files": [],
            "changed_files": sorted({*tests, *names})}


def review(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Model step: the reviewer judges the whole change; no verdict halts the run.

    Serious findings go back to their author, or to a person after two such returns.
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
    if high:
        return {"review_attempt": attempt, **findings.after_review(env, state, high)}
    return {"review_attempt": attempt, "findings": medium, "review_findings": {}}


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
# ====================================================================
