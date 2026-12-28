"""
MODULE: kernel.graphs.build_run.merge_question.question
GOAL: Say when the required checks of the run's pull request have finished, what they say, what
    stands in the way of a merge, and write the question the run then waits at.
BUSINESS CONTEXT: BO-4600i-1-vii. The person decides on what GitHub says at that moment, never
    on the counts of a notification, and agrees to one commit going into one target branch.
    After a merge was called and not confirmed, no text says that nothing was merged.
ARCHITECTURE: Reads through pr_watch.pull_request only. The question is a saved HumanQuestion
    with one id per round, built from the checkpointed state alone, so a process that died while
    asking writes the same question again.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from kernel.contracts import Choice, HumanQuestion
from kernel.contracts.base import sha256_hex
from kernel.graphs import runtime
from kernel.graphs.build_run.request import DecisionRefused
from kernel.graphs.build_run.state import MERGE_CHOICES, BuildState, RunEnv
from kernel.graphs.pr_watch import pull_request, reported, settings

logger = logging.getLogger(__name__)

#: The results GitHub itself counts as passed; anything else stops a merge.
_PASSED = ("success", "neutral", "skipped")
_CONSEQUENCES = {
    "merge": ("The pull request is merged, only at the commit named here and only if every "
              "required check has passed."),
    "request_changes": "Your feedback goes back into the run (not possible in this install yet).",
    "leave_open": "Nothing is merged; the pull request stays open and the run ends.",
}
#: Once a merge was called, only GitHub knows whether it happened.
_UNKNOWN_LEAVE_OPEN = ("This run merges nothing more. It reads GitHub first and ends as merged or "
                       "as left open; while GitHub cannot be read it asks again.")

#: The open pull request and the result of each required check; no results once it is finished.
Look = tuple[pull_request.PullRequest, dict[str, str | None]]


def look(env: RunEnv, url: object) -> Look:
    """Read how the pull request and its required checks stand now.

    Raises:
        PullRequestUnreadable: If GitHub or the delivery settings cannot be read.
    """
    reader = pull_request.Reader(account=settings.delivery_account(env.install_root))
    ref = pull_request.ref_of(url)
    found = reader.pull_request(ref)
    return found, reader.required_results(ref, found) if found.state == "open" else {}


def _not_passed(results: Mapping[str, str | None]) -> tuple[list[str], list[str]]:
    """The names of the required checks that failed and of those without a result."""
    failed = [name for name, result in results.items() if result not in (None, *_PASSED)]
    return failed, [name for name, result in results.items() if result is None]


def facts_of(found: pull_request.PullRequest, results: Mapping[str, str | None]) -> dict[str, str]:
    """What a question is asked about: the commit, the target branch and the required checks."""
    failed, unfinished = _not_passed(results)
    said = [f"{what}: {', '.join(names)}" for what, names in (
        ("failed", failed), ("not finished", unfinished)) if names]
    if not results:
        said = ["there is no required check"]
    return {"head": found.head_sha, "base": found.base_branch,
            "checks": "; ".join(said) or f"all {len(results)} passed"}


def blockers(found: pull_request.PullRequest, results: Mapping[str, str | None],
             seen: Mapping[str, str]) -> list[str]:
    """Why the open pull request may not be merged now; empty when nothing stands in the way."""
    failed, unfinished = _not_passed(results)
    stops = []
    if found.head_sha != seen["head"]:
        stops.append(f"there is a new commit {found.head_sha[:12]} on the branch")
    if found.base_branch != seen["base"]:
        stops.append(f"the target branch changed from {seen['base']} to {found.base_branch}")
    if failed or unfinished:
        stops.append(f"required checks have not passed: {', '.join(failed + unfinished)}")
    if found.mergeable is False:
        stops.append("the branch conflicts with the main line")
    return stops


def still_running(env: RunEnv, url: object, found: pull_request.PullRequest) -> bool:
    """Whether required checks of the newest commit have not finished, as the watching counts.

    Raises:
        PullRequestUnreadable: If GitHub or the delivery settings cannot be read.
    """
    reader = pull_request.Reader(account=settings.delivery_account(env.install_root))
    done, total = reported.count(reader, pull_request.ref_of(url), found)
    return done < total


def with_question(env: RunEnv, url: object, event: Mapping[str, Any]) -> dict[str, Any]:
    """Add what the question asks about to a notification that says the checks have finished.

    Read before the run takes the notification up, so one the question cannot be asked for is
    refused: the run stays as it is and the watching tries again at its next look. A claim of
    a merge or a close, or a pull request no longer open, is left to the merge watch.

    Raises:
        DecisionRefused: If GitHub cannot be read or does not show the checks as finished.
    """
    if event["merged"] or event.get("closed") is True \
            or event["checks_done"] < event["checks_total"]:
        return dict(event)
    try:
        reader = pull_request.Reader(account=settings.delivery_account(env.install_root))
        ref = pull_request.ref_of(url)
        found = reader.pull_request(ref)
        if found.state != "open":
            return dict(event)
        done, total = reported.count(reader, ref, found)
        results = reader.required_results(ref, found)
    except pull_request.PullRequestUnreadable as exc:
        logger.warning("run %s keeps waiting, GitHub cannot be read: %s", env.run_id, exc)
        message = f"the merge question cannot be asked yet, GitHub cannot be read: {exc}"
        raise DecisionRefused(message) from exc
    if done < total:
        message = (f"the merge question cannot be asked yet, GitHub shows {done} of {total} "
                   "required checks finished")
        raise DecisionRefused(message)
    return {**event, "merge_facts": facts_of(found, results)}


def _text(state: BuildState) -> str:
    """The question, from the checkpointed state alone."""
    facts, note = state["merge_facts"], state.get("merge_note")
    head, pushed = facts["head"], state.get("pr_head")
    parts = [f"Merge pull request {state['pr_number']}?"]
    if state.get("merge_unknown"):
        parts.append("The outcome of your last answer is unknown; GitHub has not confirmed a "
                     f"merge: {note}.")
    elif note:
        parts.append(f"Nothing was merged after your last answer: {note}.")
    parts.append(f"Branch {state['branch']} into target branch {facts['base']}, "
                 f"{state['pr_url']}, commit {head[:12]}.")
    if pushed and pushed != head:
        parts.append(f"That is not the commit this run pushed ({pushed[:12]}).")
    parts.append(f"Required checks when this was asked: {facts['checks']}.")
    return " ".join(parts)


def open_merge(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: write the question of the next round."""
    number = state.get("merge_round", 0) + 1
    key = sha256_hex(f"{env.run_id}:merge:{number}")[:16]
    says = dict(_CONSEQUENCES)
    if state.get("merge_unknown"):
        says["leave_open"] = _UNKNOWN_LEAVE_OPEN
    env.store.save_interaction(env.run_id, HumanQuestion(
        id=f"int-{key}", work_item_id=f"work-{key}", question=_text(state), state_revision=0,
        choices=[Choice(id=name, label=name.replace("_", " "), consequences=says[name])
                 for name in MERGE_CHOICES], free_text_allowed=False))
    runtime.record_step(env.store, env.run_id, "open_gate_merge", "gate", attempt=number)
    return {"interaction_id": f"int-{key}", "merge_round": number, "merge_again": False}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: The merge question. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: GitHub failing just after the watching read it left the run
#   waiting without a question; the reading moved before the take-up. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: The target branch is part of what is asked; an unconfirmed merge
#   call is named as unknown. (#BO-4600i-1-vii)
# ====================================================================
