"""
MODULE: kernel.graphs.build_run.merge_question.merge
GOAL: Wait for the answer to the merge question and carry it out.
BUSINESS CONTEXT: BO-4600i-1-vii. A merge cannot be undone. It needs a person's recorded answer,
    an open pull request at the commit and target branch that person saw and every required
    check passed, all read right before. In any doubt nothing is merged and the run asks again,
    saying why. While checks run again it waits for them instead. Once a merge was called and
    not confirmed, neither a text nor a record says that nothing was merged.
ARCHITECTURE: Waiting and acting are two nodes, so a process that died while acting repeats
    only the acting. The one merge is the shared step scripts/merge_pr.py, which finds a pull
    request already merged and never merges it twice. The file work/merge-called of the run is
    written before the step is called, so a process killed during the call still knows of it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from langgraph.types import interrupt

from kernel.graphs import runtime
from kernel.graphs.build_run import scripts
from kernel.graphs.build_run.merge_question import question
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import MERGE_STAGE, BuildState, RunEnv
from kernel.graphs.pr_watch import pull_request
from kernel.graphs.workspace_steps.tree import write_bytes
from kernel.interaction.core import ANSWER_CHANNELS

logger = logging.getLogger(__name__)

_NODE = "merge_pull_request"
_REASON_CHARS = 500
_CALLED = "merge-called"


def person_answer(env: RunEnv, interaction_id: str) -> Mapping[str, Any] | None:
    """The response a person gave to this question, themselves or passed on, or None."""
    entry = env.store.get_submission(env.run_id, interaction_id)
    if entry is None or entry.channel not in ANSWER_CHANNELS:
        return None
    return entry.submission.model_dump(mode="json")["response"]


def merge_decision(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: wait for the answer."""
    decision = interrupt({"gate_id": f"gate_{MERGE_STAGE}"})
    runtime.record_step(env.store, env.run_id, f"gate_{MERGE_STAGE}", "gate",
                        attempt=state["merge_round"])
    return {"merge_answer": decision["action"]}


def _record(env: RunEnv, state: BuildState, said: str) -> None:
    runtime.record_step(env.store, env.run_id, _NODE, "code", attempt=state["merge_round"],
                        output={"answer": state["merge_answer"], "result": said})


def _ended(env: RunEnv, state: BuildState, said: str, *, merged: bool) -> dict[str, Any]:
    """The run is over; `said` is what its record reads."""
    text = f"pull request {state['pr_number']} {said}"
    _record(env, state, text)
    return {"merge_outcome": text, "merged": merged}


def _noted(env: RunEnv, state: BuildState, why: str) -> dict[str, Any]:
    """Record why the run did not end, and whether a merge may have happened all the same."""
    why, unknown = why[:_REASON_CHARS], env.work(_CALLED).exists()
    logger.warning("run %s did not end (merge outcome %s): %s", env.run_id,
                   "unknown" if unknown else "none", why)
    _record(env, state, why)
    return {"merge_note": why, "merge_unknown": unknown}


def _again(env: RunEnv, state: BuildState, why: str,
           facts: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Ask a new question that says why."""
    return {**_noted(env, state, why), "merge_again": True,
            "merge_facts": dict(facts or state["merge_facts"])}


def _finished_elsewhere(env: RunEnv, state: BuildState,
                        found: pull_request.PullRequest) -> dict[str, Any]:
    """A pull request found merged counts as merged; a closed one is left to the person."""
    if found.state == "merged":
        return _ended(env, state, "was already merged", merged=True)
    env.work(_CALLED).unlink(missing_ok=True)  # GitHub says closed without a merge
    return _again(env, state, "the pull request was closed without a merge")


def _unreadable(env: RunEnv, state: BuildState, exc: pull_request.PullRequestUnreadable,
                said: str = "") -> dict[str, Any]:
    logger.warning("run %s: GitHub cannot be read: %s", env.run_id, exc)
    facts = state["merge_facts"]
    return _again(env, state, f"{said}GitHub cannot be read ({exc})",
                  {"head": facts["head"], "base": facts["base"], "checks": "cannot be read"})


def _stopped(env: RunEnv, state: BuildState, found: pull_request.PullRequest,
             results: Mapping[str, str | None], why: str) -> dict[str, Any]:
    """The pull request is open and was not merged: ask again, or wait for its running checks."""
    try:
        running = question.still_running(env, state["pr_url"], found)
    except pull_request.PullRequestUnreadable as exc:
        return _unreadable(env, state, exc, f"{why}; ")
    if running:  # the watching reports them; the question comes when they have finished
        return {**_noted(env, state, why), "merge_again": False, "merge_facts": {}}
    return _again(env, state, why, question.facts_of(found, results))


def _leave_open(env: RunEnv, state: BuildState) -> dict[str, Any]:
    called = env.work(_CALLED).exists()
    try:
        found, _ = question.look(env, state["pr_url"])
    except pull_request.PullRequestUnreadable as exc:
        logger.warning("run %s: GitHub cannot be read: %s", env.run_id, exc)
        if called:  # the run may not end without knowing whether it merged
            return _unreadable(env, state, exc)
        return _ended(env, state, "is left open as answered; GitHub could not be read, and "
                                  "nothing was merged", merged=False)
    if found.state == "merged":
        return _finished_elsewhere(env, state, found)
    if found.state != "open":
        return _ended(env, state, "was closed without a merge", merged=False)
    said = "GitHub does not show it as merged" if called else "nothing was merged"
    return _ended(env, state, f"is left open; {said}", merged=False)


def _call_step(env: RunEnv, state: BuildState) -> str | None:
    """Call the shared merge step once; None when it confirms the merge, else why not.

    Unless the step says it did not call the merge, the call counts as made.
    """
    project, facts = env.install_root.parent, state["merge_facts"]
    marker = env.work(_CALLED)
    earlier = marker.exists()
    write_bytes(marker, facts["head"].encode("utf-8"))
    try:
        done = scripts.call(env, _NODE, scripts.MERGE, [
            "--project", str(project), "--pr-url", state["pr_url"], "--head", facts["head"],
            "--base", facts["base"]], cwd=project)
    except StageStop as stop:  # it may have called the merge before it was ended
        logger.warning("run %s: %s", env.run_id, stop)
        return "the merge was called but not confirmed: the merge step did not end"
    answer = done.answer if isinstance(done.answer, dict) else {}
    if done.exit_code == 0 and answer.get("status") == "merged":
        return None
    reason = answer.get("reason") or "the merge step gave no answer"
    if answer.get("merge_called") is False:
        if not earlier:
            marker.unlink(missing_ok=True)
        return f"the merge was not started: {reason}"
    return f"the merge was called but not confirmed: {reason}"


def _merge(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Look once more, merge only if nothing stands in the way, and believe only GitHub."""
    seen = state["merge_facts"]
    try:
        found, results = question.look(env, state["pr_url"])
    except pull_request.PullRequestUnreadable as exc:
        return _unreadable(env, state, exc)
    if found.state != "open":
        return _finished_elsewhere(env, state, found)
    stops = question.blockers(found, results, seen)
    if stops:
        return _stopped(env, state, found, results, "; ".join(stops))
    failed = _call_step(env, state)
    if failed is None:
        return _ended(env, state, "is merged", merged=True)
    try:
        found, results = question.look(env, state["pr_url"])
    except pull_request.PullRequestUnreadable as exc:
        return _unreadable(env, state, exc, f"{failed}; ")
    if found.state != "open":
        return _finished_elsewhere(env, state, found)
    new = question.blockers(found, results, seen)
    return _stopped(env, state, found, results, "; ".join([failed, *new]))


def merge_pull_request(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: carry out the person's answer; the ledger is asked right before."""
    response = person_answer(env, str(state["interaction_id"]))
    if response is None or response.get("choice_id") != state["merge_answer"]:
        return _again(env, state, "the recorded answer does not come from a person")
    if state["merge_answer"] == "merge":
        return _merge(env, state)
    if state["merge_answer"] == "leave_open":
        return _leave_open(env, state)
    return _again(env, state, f"this install cannot carry out {state['merge_answer']}")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: The answer to the merge question. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: An unconfirmed call was recorded as nothing merged, and a
#   question was asked while checks ran again. (#BO-4600i-1-vii)
# - 2026-12-30 [python-coder]: An answer a session passed on counts as the person's.
#   (#DK-900f-1-v)
# ====================================================================
